"""Small fakes for the parts the booth talks to. The real ones are built elsewhere."""

import asyncio
import itertools
from dataclasses import replace
from pathlib import Path

from src.booth.brief import Draft
from src.booth.state import GameState
from src.feed.match import PollFilter, compare
from src.feed.parse import parse_play
from src.feed.recording import load_game, read_polls
from src.types import (
    AudioChunk,
    Batch,
    GameEvent,
    GameInfo,
    Line,
    LineState,
    Play,
    Player,
    Status,
    Team,
)

INVENTED = Path(__file__).parents[2] / "data" / "invented_game"
HOME = Team(1, "Harbor City", "Herons", "HCH")
AWAY = Team(2, "Mesa Ridge", "Comets", "MRC")
VELMONT = Player(11, "Dario", "Velmont", 1)
ASHGROVE = Player(12, "Tobin", "Ashgrove", 1)
MALIK = Player(13, "Malik", "Thornbury", 1)
ELIAS = Player(21, "Elias", "Thornbury", 2)
LARKSPUR = Player(22, "Kofi", "Larkspur", 2)
PLAYERS = {p.id: p for p in (VELMONT, ASHGROVE, MALIK, ELIAS, LARKSPUR)}
INFO = GameInfo(5, HOME, AWAY, PLAYERS, "live", "arrival")
WORDS_A_SECOND = 2.7
RATE = 1000


def play(text="Dario Velmont makes driving layup", type="Driving Layup Shot", **changes) -> Play:
    """A play from the first quarter. Names in the text decide the participants."""
    ids = tuple(p.id for p in PLAYERS.values() if f"{p.first} {p.last}" in text)
    values = {
        "order": 1,
        "type": type,
        "text": text,
        "period": 1,
        "clock": 300.0,
        "home_score": 0,
        "away_score": 0,
        "scoring": False,
        "points": 0,
        "team_id": 1,
        "player_ids": ids,
        "wallclock": None,
    }
    return Play(**(values | changes))


def basket(home, away, points=2, text="Dario Velmont makes driving layup", **changes) -> Play:
    return play(text, home_score=home, away_score=away, scoring=True, points=points, **changes)


def dunk(home, away, text="Dario Velmont makes running dunk", **changes) -> Play:
    return basket(home, away, text=text, type="Running Dunk Shot", **changes)


def new(key, what: Play) -> GameEvent:
    return GameEvent(key, "new", what)


def changed(key, what: Play, before: Play) -> GameEvent:
    return GameEvent(key, "changed", what, before)


def removed(key, what: Play) -> GameEvent:
    return GameEvent(key, "removed", what)


def batch(*events, at=0.0, snapshot=False, confirmed=True) -> Batch:
    """What one poll told us. `listed` adds the feed's whole list, as the real feed does."""
    return Batch(at, tuple(events), snapshot, confirmed, plays=())


def listed(state, what: Batch) -> Batch:
    """The batch with every play so far, the old ones from `state`. New ones go last."""
    plays = dict(state.plays())
    for event in what.events:
        if event.kind == "removed":
            plays.pop(event.key, None)
        else:
            plays[event.key] = event.play
    return replace(what, plays=tuple(plays.items()))


class ScriptedFeed:
    """Gives out each item at its own time. A Batch goes out at its `arrived_at`."""

    def __init__(self, clock, items, info=INFO, stay_open=0.0):
        self._clock, self._items, self._info = clock, items, info
        self._stay_open = stay_open

    async def info(self):
        return self._info

    async def batches(self):
        known = GameState(self._info)
        for item in self._items:
            at, item = item if isinstance(item, tuple) else (item.arrived_at, item)
            await self._clock.sleep(at - self._clock.now())
            if isinstance(item, Exception):
                raise item
            if isinstance(item, Batch):
                item = item if item.plays else listed(known, item)
                known.apply(item)
            yield item
        await self._clock.sleep(self._stay_open)


class FakeVoice:
    """Sends a line's sound at once, long enough for its words."""

    def __init__(self, clock, delay=0.0):
        self._clock, self._delay = clock, delay
        self.broken = False
        self.cancelled = []

    async def stream(self, line):
        await self._clock.sleep(self._delay)
        if self.broken:
            raise RuntimeError("secret-key-123 was refused")
        for _ in range(2):
            pcm = bytes(2 * int(seconds(line.text) / 2 * RATE))
            yield AudioChunk(line.id, pcm, RATE, last=False)
        yield AudioChunk(line.id, b"", RATE, last=True)

    async def cancel(self, line_id):
        self.cancelled.append(line_id)


def seconds(text: str) -> float:
    return len(text.split()) / WORDS_A_SECOND


class FakeSink:
    def __init__(self, clock):
        self._clock = clock
        self.log = []  # (time, item)
        self.positions = {}

    async def send(self, item):
        self.log.append((self._clock.now(), item))

    def position(self, line_id):
        where = self.positions.get(line_id)
        return where() if callable(where) else where

    def of(self, kind):
        return [item for _, item in self.log if isinstance(item, kind)]

    @property
    def lines(self) -> dict[int, Line]:
        return {line.id: line for line in self.of(Line)}

    def states(self, line_id) -> list[str]:
        return [s.state for s in self.of(LineState) if s.line_id == line_id]

    def aired(self) -> list[tuple[float, Line]]:
        """Each line that was started, with when it started."""
        return [
            (at, self.lines[item.line_id])
            for at, item in self.log
            if isinstance(item, LineState) and item.state == "speaking"
        ]

    def said(self) -> list[str]:
        return [line.text for _, line in self.aired()]


class NoWriter:
    """Always fails, so every line is a template."""

    async def write(self, brief):
        raise RuntimeError("no writer")

    async def pregame(self, info):
        return []


class FakeWriter:
    """Returns fixed text, or whatever a function of the brief gives."""

    def __init__(self, answer, clock=None, delay=0.0, notes=()):
        self._answer, self._clock, self._delay = answer, clock, delay
        self._notes = notes
        self.briefs = []

    async def write(self, brief):
        self.briefs.append(brief)
        if self._delay:
            await self._clock.sleep(self._delay)
        answer = self._answer(brief) if callable(self._answer) else self._answer
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, Draft):
            return answer
        texts = (answer,) if isinstance(answer, str) else tuple(answer)
        return Draft(texts, tuple(f.id for f in brief.facts))

    async def pregame(self, info):
        if isinstance(self._notes, Exception):
            raise self._notes
        return list(self._notes)


async def run(clock, booth, length):
    """Run a booth for some seconds of game time, and surface anything it raised."""
    task = asyncio.create_task(booth.run())
    await clock.run_for(length)
    if not task.done():
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    else:
        task.result()


def invented_info() -> GameInfo:
    saved = load_game(INVENTED)
    home, away = (
        Team(t["id"], t["city"], t["name"], t["abbreviation"])
        for t in (saved["game"]["home_team"], saved["game"]["visitor_team"])
    )
    players = {
        p["id"]: Player(p["id"], p["first_name"], p["last_name"], p["team"]["id"])
        for p in saved["players"]
    }
    return GameInfo(saved["game"]["id"], home, away, players, "live", "arrival")


def invented_batches() -> list[Batch | tuple[float, Status]]:
    return invented_game()[0]


def invented_game() -> tuple[list, list[tuple[float, dict[int, Play]]]]:
    """The invented game as the real feed should deliver it, and what the feed itself
    said each play was at each moment, for checking lines against."""
    items, truth, keys, before = [], [], {}, None
    ids = itertools.count(1)
    trusted = PollFilter()
    for poll in read_polls(INVENTED):
        if poll.error:
            items.append((poll.arrived_at, Status("feed", False, poll.error)))
            continue
        if not trusted.accept(len(poll.plays)):
            items.append((poll.arrived_at, Status("feed", False, "The feed sent nothing.")))
            continue
        after = [parse_play(raw) for raw in poll.plays]
        if before is None:
            keys = {id(p): next(ids) for p in after}
            events = [new(keys[id(p)], p) for p in after]
            items.append(Batch(poll.arrived_at, tuple(events), True, True, _in_order(keys, after)))
            before = after
            truth.append((poll.arrived_at, {keys[id(p)]: p for p in after}))
            continue
        diff = compare(before, after)
        kept = {id(b): keys[id(a)] for a, b in diff.matched}
        events = [removed(keys[id(p)], p) for p in diff.removed]
        events += [changed(kept[id(b)], b, a) for a, b in diff.edited + diff.rescored[:1]]
        for p in diff.new:
            kept[id(p)] = next(ids)
            events.append(new(kept[id(p)], p))
        keys, before = kept, after
        truth.append((poll.arrived_at, {keys[id(p)]: p for p in after}))
        if events:
            items.append(Batch(poll.arrived_at, tuple(events), False, True, _in_order(keys, after)))
    return items, truth


def _in_order(keys: dict[int, int], plays: list[Play]) -> tuple[tuple[int, Play], ...]:
    return tuple((keys[id(p)], p) for p in sorted(plays, key=lambda p: p.order))
