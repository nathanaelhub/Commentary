"""Decides what is worth saying, in what order of importance, and for how long.

No AI here. It never writes words, only briefs.
"""

import math
from dataclasses import replace

from src.booth.beats import play_beat, scene_beat
from src.booth.brief import Beat, Brief
from src.booth.facts import fact_beat, fact_sheet
from src.booth.plays import classify, kind_of
from src.booth.state import GameState
from src.types import Batch, GameEvent, GameInfo, Priority

EXPIRES_AFTER = {Priority.BIG: 8.0, Priority.NORMAL: 5.0, Priority.MINOR: 3.0}
SCENE_EXPIRES_AFTER = 8.0
FACT_REST_SECONDS = 300.0
MOST_BIG_PLAYS = 3  # in one line; after an outage there could be many more


class Director:
    def __init__(self, info: GameInfo):
        self.state = GameState(info)
        self._told: dict[str, float] = {}  # when each fact was last used

    def next(self, batch: Batch) -> list[Brief]:
        """Take in a batch. At most one brief for its new plays, plus one for each play
        that an edit has only now turned into a big one."""
        self.state.apply(batch)
        if batch.snapshot:
            beat = scene_beat(self.state)
            return [self._scene(beat, batch.arrived_at)] if beat else []
        briefs = []
        if brief := self._call([e for e in batch.events if e.kind == "new"], batch.arrived_at):
            briefs.append(brief)
        for event in batch.events:
            if self._became_big(event):
                briefs.append(self._call([event], batch.arrived_at))
        return [b for b in briefs if b]

    def rebrief(self, brief: Brief) -> Brief | None:
        """The same plays as the feed now has them, on the original deadline."""
        first = brief.beats[0]
        if first.key is None and first.kind in ("scene", "game_end"):
            beat = scene_beat(self.state)
            return self._scene(beat, brief.arrived_at) if beat else None
        beats = [b for key in brief.play_keys if (b := play_beat(self.state, key))]
        if not beats:
            return None
        events = [GameEvent(b.key, "new", self.state.play(b.key)) for b in beats]
        priority = max(classify(e, self.state) for e in events)
        return self._brief(beats, priority, brief.arrived_at)

    def filler(self, now: float) -> Brief | None:
        """One fact the listener hasn't just heard. The game's last word is its result."""
        if any(kind_of(play) == "game_end" for _, play in self.state.plays()):
            return None
        for fact in fact_sheet(self.state):
            if now - self._told.get(fact.id, -math.inf) >= FACT_REST_SECONDS:
                self._told[fact.id] = now
                return Brief((fact_beat(fact),), Priority.FILLER, "colour", now, None, (fact,))
        return None

    def _call(self, events: list[GameEvent], arrived_at: float) -> Brief | None:
        order = [key for key, _ in self.state.plays()]
        events = sorted(events, key=lambda e: order.index(e.key))
        ranked = [
            (classify(event, self.state), beat)
            for event in events
            if (beat := play_beat(self.state, event.key))
        ]
        if not ranked:
            return None
        top = max(priority for priority, _ in ranked)
        if top == Priority.BIG:
            beats = [b for p, b in ranked if p == Priority.BIG or b.kind == "game_end"]
            beats = beats[-MOST_BIG_PLAYS:]
        else:
            best = [b for p, b in ranked if p == top]
            final = [b for b in best if b.kind == "game_end"]
            baskets = [b for b in best if self.state.play(b.key).scoring]
            beats = (final or baskets or best)[-1:]
        return self._brief(beats, top, arrived_at)

    def _brief(self, beats: list[Beat], priority: Priority, arrived_at: float) -> Brief:
        expires_at = arrived_at + EXPIRES_AFTER[priority]
        # One score is enough for a line, so only the last play keeps it.
        beats = [_without_score(b) for b in beats[:-1]] + beats[-1:]
        if [b.kind for b in beats] == ["game_end"]:
            expires_at = None  # nothing comes after it to make it stale
        return Brief(tuple(beats), priority, "play_by_play", arrived_at, expires_at)

    def _scene(self, beat: Beat, arrived_at: float) -> Brief:
        beat = replace(beat, key=None)  # a finished game's last play is not being called
        expires_at = arrived_at + SCENE_EXPIRES_AFTER
        return Brief((beat,), Priority.NORMAL, "play_by_play", arrived_at, expires_at)

    def _became_big(self, event: GameEvent) -> bool:
        """Only if the play itself was edited. A score fix must not re-call old plays."""
        if event.kind != "changed" or event.previous is None:
            return False
        same = kind_of(event.previous) == kind_of(event.play)
        return not same and classify(event, self.state) == Priority.BIG


def _without_score(beat: Beat) -> Beat:
    return replace(beat, slots={k: v for k, v in beat.slots.items() if k != "score"})
