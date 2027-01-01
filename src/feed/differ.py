"""Turn each list of plays into events: what is new, changed or gone."""

from collections.abc import Collection
from dataclasses import replace

from src.feed.match import Pair, compare
from src.types import GameEvent, Play


class Differ:
    """Remembers the plays so far and gives each one a key that never changes."""

    def __init__(self) -> None:
        self._known: dict[int, Play] = {}
        self._missing: set[int] = set()  # keys absent from the last list
        self._last_key = 0

    def update(self, plays: list[Play], unreadable: Collection[int] = ()) -> list[GameEvent]:
        """Take one trusted list. Corrections come first, then new plays, in game order.

        `unreadable` holds the `order` of plays that were listed but made no sense, so
        that they are not taken for removed ones.
        """
        keys = {id(play): key for key, play in self._known.items()}
        present = [play for key, play in self._known.items() if key not in self._missing]
        missing = [self._known[key] for key in self._missing]

        # Two steps, because a missing play's `order` may since belong to another play.
        first = compare(_in_order(present), _in_order(plays))
        second = compare(_in_order(missing), first.new)
        matched = first.matched + second.matched
        edited = first.edited + second.edited
        rescored = first.rescored + second.rescored

        found = {keys[id(old)] for old, _ in matched}
        removed = self._note_missing(found, unreadable)

        changed = list(edited)
        if any(self._known[key].scoring for key in self._missing):
            # The scores probably moved because that basket went. Wait until it is
            # certain, so the two are told together or, if it comes back, not at all.
            held = {id(new) for _, new in rescored}
        else:
            held = set()
            changed += _first_rescored(edited, rescored)

        events = removed + [
            GameEvent(keys[id(old)], "changed", new, previous=old)
            for old, new in sorted(changed, key=lambda pair: pair[1].order)
        ]
        for old, new in matched:
            if id(new) in held:
                new = replace(new, home_score=old.home_score, away_score=old.away_score)
            self._known[keys[id(old)]] = new
        for play in second.new:
            self._last_key += 1
            self._known[self._last_key] = play
            events.append(GameEvent(self._last_key, "new", play))
        return events

    @property
    def plays(self) -> tuple[tuple[int, Play], ...]:
        """Every play by key, in the feed's order. One missing for a single poll is kept."""
        return tuple(sorted(self._known.items(), key=lambda item: item[1].order))

    def _note_missing(self, found: set[int], unreadable: Collection[int]) -> list[GameEvent]:
        """A play is only removed when a second list in a row lacks it."""
        removed = []
        still_missing = set()
        for key in self._known.keys() - found:
            play = self._known[key]
            if play.order in unreadable:
                continue
            if key in self._missing:
                removed.append(GameEvent(key, "removed", play, previous=play))
            else:
                still_missing.add(key)
        for event in removed:
            del self._known[event.key]
        self._missing = still_missing
        return sorted(removed, key=lambda event: event.play.order)


def _first_rescored(edited: list[Pair], rescored: list[Pair]) -> list[Pair]:
    """One early fix moves every later score, so only the earliest play is reported."""
    if not rescored:
        return []
    earliest = min(rescored, key=lambda pair: pair[1].order)
    for old, new in edited:
        if new.order < earliest[1].order and _score(old) != _score(new):
            return []  # that edit already tells of the new score
    return [earliest]


def _score(play: Play) -> tuple[int, int]:
    return (play.home_score, play.away_score)


def _in_order(plays: list[Play]) -> list[Play]:
    return sorted(plays, key=lambda play: play.order)
