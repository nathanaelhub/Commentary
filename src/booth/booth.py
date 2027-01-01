"""Joins the parts: feed in, checked lines out to the voice and the page."""

import asyncio
import itertools
from collections import Counter
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from src.booth.beats import matchup_beat
from src.booth.brief import Brief, CheckResult, Draft
from src.booth.check import check, out_of_date
from src.booth.director import Director
from src.booth.said import Said, correction_options
from src.booth.scheduler import Scheduler
from src.booth.templates import Phrase, Phrasebook
from src.booth.timing import within
from src.ports import Clock, Feed, Sink, Voice
from src.types import Batch, GameInfo, Line, Priority, Scoreboard, Status

WRITER_SECONDS = 1.5
PREGAME_SECONDS = 60.0


class LineWriter(Protocol):
    async def write(self, brief: Brief) -> Draft: ...

    async def pregame(self, info: GameInfo) -> list[Draft]: ...


@dataclass(slots=True)
class BoothStats:
    """For the page. A template share over 20% means the prompt or check needs work.

    Recaps and corrections are always templates, so they are not counted.
    """

    model: int = 0
    template: int = 0
    rejected: Counter[str] = field(default_factory=Counter)  # why the writer's lines failed

    @property
    def template_share(self) -> float:
        total = self.model + self.template
        return self.template / total if total else 0.0


class Booth:
    def __init__(self, feed: Feed, writer: LineWriter, voice: Voice, sink: Sink, clock: Clock):
        self.writer = writer
        self.stats = BoothStats()
        self.scheduler = Scheduler(voice, sink, clock, desk=self)
        self._feed, self._sink, self._clock = feed, sink, clock
        self._director: Director  # set once the feed says who is playing
        self._book = Phrasebook()
        self._ids = itertools.count(1)
        self._made: dict[int, tuple[Brief, Draft]] = {}
        self._said = Said()
        self._said_before = Said()  # as it was before the line now being spoken
        self._tasks: asyncio.TaskGroup
        self._writing: dict[asyncio.Task, Brief] = {}
        self._colour: asyncio.Task | None = None  # filler or pregame notes being written
        self._board: Scoreboard | None = None
        self._writer_ok = True
        self._feed_ok = True
        self._last_called: int | None = None  # the latest play called live

    async def run(self) -> None:
        """Call the game until the feed ends and the last line has been spoken."""
        try:
            info = await self._feed.info()
        except Exception:
            await self._sink.send(Status("feed", False, "The game could not be loaded."))
            return
        self._director = Director(info)
        async with asyncio.TaskGroup() as self._tasks:
            self._tasks.create_task(self.scheduler.run())
            if info.state != "live":
                self._colour = self._tasks.create_task(self._pregame(info))
            await self._listen()
            self._stop_colour()
            for task in list(self._writing):
                await asyncio.wait({task})
            self.scheduler.finish()

    # What the scheduler asks for

    def recap(self, keys: dict[int, float]) -> Line | None:
        state, now = self._director.state, self._clock.now()
        phrase = self._book.recap(list(keys), state, now, min(keys.values()))
        return self._line(phrase, "recap") if phrase else None

    def correction(self) -> Line | None:
        state, now = self._director.state, self._clock.now()
        parts = correction_options(self._said, state)
        if not parts:
            return None
        beats, options = zip(*parts, strict=True)
        brief = Brief(beats, Priority.BIG, "play_by_play", now, None)
        phrase = self._book.pick(brief, state, now, list(options))
        return self._line(phrase, "correction") if phrase else None

    def on_air(self, line: Line) -> None:
        brief, draft = self._made[line.id]
        self._said_before = self._said
        if line.source == "correction":
            self._said = self._said.corrected(self._director.state)
        else:
            self._said = self._said.after(brief, draft, self._director.state)
        if line.source in ("model", "template") and brief.play_keys:
            self._last_called = brief.play_keys[-1]

    def failed(self, line: Line) -> None:
        self._said = self._said_before
        self._review_said()

    def overtaken(self) -> list[Line]:
        """Queued lines for plays before the last one called. Scores must not run backwards."""
        return [i for i in self.scheduler.unspoken() if self._is_overtaken(self._made[i.id][0])]

    def _is_overtaken(self, brief: Brief) -> bool:
        last = self._last_called
        return last is not None and self._director.state.is_before(brief.play_keys, last)

    def on_quiet(self) -> None:
        if not self._feed_ok:  # the score may have moved on
            return
        busy = self._writing or (self._colour and not self._colour.done())
        if not busy and (brief := self._director.filler(self._clock.now())):
            self._colour = self._tasks.create_task(self._put_into_words(brief))

    # What the feed brings

    async def _listen(self) -> None:
        try:
            async for item in self._feed.batches():
                if isinstance(item, Batch):
                    # Lineups come out after tip-off, and can add names.
                    self._director.state.info = await self._feed.info()
                    await self._take_in(item)
                else:
                    self._feed_ok = item.ok
                    if not item.ok:
                        self._stop_colour()
                        await self.scheduler.withdraw(self._filler())
                    await self._sink.send(item)
        except Exception:
            await self._sink.send(Status("feed", False, "The feed has stopped."))

    async def _take_in(self, batch: Batch) -> None:
        if batch.events:
            self._stop_colour()
        briefs = self._director.next(batch)
        # Settle every spoken and unspoken claim before anything else can run.
        self._review_said()
        stale = self._stale_lines()
        await self.scheduler.withdraw(stale)
        await self._send_board()
        for line in stale:
            if brief := self._director.rebrief(self._made[line.id][0]):
                self._start(brief)
        in_hand = self._keys_in_hand()
        new = {event.key for event in batch.events if event.kind == "new"}
        for brief in briefs:
            if not in_hand & (set(brief.play_keys) - new):
                self._start(brief)

    def _review_said(self) -> None:
        state = self._director.state
        wrong = self._said.wrong_plays(state) or self._said.score_is_wrong(state)
        self.scheduler.owe_correction(bool(wrong))

    def _filler(self) -> list[Line]:
        return [i for i in self.scheduler.unspoken() if i.priority == Priority.FILLER]

    def _stale_lines(self) -> list[Line]:
        """Queued lines that must go: filler, and any the feed no longer agrees with."""
        state = self._director.state
        return [
            line
            for line in self.scheduler.unspoken()
            if line.priority == Priority.FILLER
            or out_of_date(self._made[line.id][0], state, self._made[line.id][1].texts)
        ]

    def _keys_in_hand(self) -> set[int]:
        """Plays already said, waiting to be said, or being put into words."""
        waiting = [self._made[line.id][0] for line in self.scheduler.unspoken()]
        keys = {k for brief in (*waiting, *self._writing.values()) for k in brief.play_keys}
        return keys | self._said.plays.keys() | self.scheduler.owed.keys()

    async def _send_board(self) -> None:
        state = self._director.state
        if state.latest_key is None:
            return
        play = state.play(state.latest_key)
        board = Scoreboard(*state.score, play.period, play.clock, state.confirmed)
        if board != self._board:
            self._board = board
            await self._sink.send(board)

    # Putting briefs into words

    def _start(self, brief: Brief) -> None:
        task = self._tasks.create_task(self._put_into_words(brief))
        self._writing[task] = brief
        task.add_done_callback(self._writing.pop)

    def _stop_colour(self) -> None:
        if self._colour:
            self._colour.cancel()

    async def _put_into_words(self, brief: Brief) -> None:
        state = self._director.state
        draft = await self._ask_writer(brief)
        while brief:
            if self._is_overtaken(brief):
                if brief.priority == Priority.BIG:
                    self.scheduler.owe(brief.play_keys, brief.arrived_at)
                return
            if out_of_date(brief, state):
                brief = self._director.rebrief(brief)
                continue
            line = self._judge(brief, draft)
            if line is None:
                return
            texts = self._made[line.id][1].texts
            if await self.scheduler.add(
                line,
                lambda b=brief, t=texts: not (out_of_date(b, state, t) or self._is_overtaken(b)),
            ):
                return
            draft = None  # the feed changed again, so don't risk another wait

    async def _ask_writer(self, brief: Brief) -> Draft | None:
        try:
            draft = await within(self._clock, WRITER_SECONDS, self.writer.write(brief))
        except TimeoutError:
            await self._writer_health(False, "The writer is slow, so ready-made lines are in use.")
        except Exception:
            await self._writer_health(False, "The writer failed, so ready-made lines are in use.")
        else:
            await self._writer_health(True, "The writer is working again.")
            return draft
        return None

    def _judge(self, brief: Brief, draft: Draft | None) -> Line | None:
        """The writer's words if they pass, else a template, else silence."""
        now, state = self._clock.now(), self._director.state
        rejected = ""
        if draft:
            result = self._check(draft, brief)
            if result.ok:
                self._book.remember(result.text, now)
                self.stats.model += 1
                return self._line(Phrase(result.text, result.reason, draft, brief), "model")
            self.stats.rejected[result.reason] += 1
            rejected = f" The writer's line was not used: {result.reason}"
        phrase = self._book.compose(brief, state, now)
        if phrase is None:
            return None
        self.stats.template += 1
        return self._line(phrase, "template", rejected)

    def _check(self, draft: Draft, brief: Brief) -> CheckResult:
        result = check(draft, brief, self._director.state)
        if result.ok and self._book.repeats(result.text, self._clock.now()):
            return CheckResult(False, "It repeats a recent sentence.")
        return result

    def _line(
        self,
        phrase: Phrase,
        source: Literal["model", "template", "recap", "correction"],
        note: str = "",
    ) -> Line:
        brief = phrase.brief
        line = Line(
            id=next(self._ids),
            speaker=brief.speaker,
            text=phrase.text,
            priority=brief.priority,
            play_keys=brief.play_keys,
            arrived_at=brief.arrived_at,
            expires_at=brief.expires_at,
            source=source,
            fact_ids=phrase.draft.fact_ids,
            check=phrase.reason + note,
            play_texts=tuple(
                p.text for k in brief.play_keys if (p := self._director.state.play(k))
            ),
            facts=tuple(fact.in_words() for fact in brief.facts),
        )
        self._made[line.id] = (brief, phrase.draft)
        return line

    async def _pregame(self, info: GameInfo) -> None:
        """Notes read before the first play. The game never waits for them."""
        notes = await self._quietly(within(self._clock, PREGAME_SECONDS, self.writer.pregame(info)))
        now = self._clock.now()
        brief = Brief((matchup_beat(info),), Priority.FILLER, "colour", now, None)
        for draft in notes or ():
            result = self._check(draft, brief)
            if result.ok:
                self._book.remember(result.text, now)
                line = self._line(Phrase(result.text, result.reason, draft, brief), "model")
                await self.scheduler.add(line)

    async def _quietly(self, work: Coroutine[Any, Any, list[Draft]]) -> list[Draft]:
        try:
            return await work
        except Exception:
            await self._writer_health(False, "There are no pregame notes today.")
            return []

    async def _writer_health(self, ok: bool, message: str) -> None:
        if ok != self._writer_ok:
            self._writer_ok = ok
            await self._sink.send(Status("writer", ok, message))
