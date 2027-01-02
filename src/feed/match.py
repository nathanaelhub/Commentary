"""Work out what changed between two polls.

The feed gives no lasting play id and does not mark edits. Its `order` can shift when a
play is inserted, so plays are matched on what they say first and on `order` second.
"""

from collections import defaultdict, deque
from dataclasses import dataclass, field

from src.types import Play

type Pair = tuple[Play, Play]  # before, after


@dataclass(slots=True)
class Diff:
    new: list[Play] = field(default_factory=list)
    removed: list[Play] = field(default_factory=list)
    edited: list[Pair] = field(default_factory=list)
    rescored: list[Pair] = field(default_factory=list)  # only the running score moved
    shifted: list[Pair] = field(default_factory=list)  # `order` moved; may also be edited
    matched: list[Pair] = field(default_factory=list)  # every play present in both


def compare(before: list[Play], after: list[Play]) -> Diff:
    diff = Diff()
    unmatched: dict[tuple, deque[Play]] = defaultdict(deque)
    for play in before:
        unmatched[_content(play)].append(play)

    unknown = []
    for play in after:
        same = unmatched[_content(play)]
        if same:
            diff.matched.append((same.popleft(), play))
        else:
            unknown.append(play)

    left_over = {play.order: play for group in unmatched.values() for play in group}
    for play in unknown:
        old = left_over.get(play.order)
        if old is not None and _same_moment(old, play):
            diff.matched.append((left_over.pop(play.order), play))
        else:
            diff.new.append(play)
    _pair_moved_edits(diff, left_over)
    diff.removed = sorted(left_over.values(), key=lambda p: p.order)

    diff.matched.sort(key=lambda pair: pair[1].order)
    for old, new in diff.matched:
        if _facts(old) != _facts(new):
            diff.edited.append((old, new))
        elif (old.home_score, old.away_score) != (new.home_score, new.away_score):
            diff.rescored.append((old, new))
        if old.order != new.order:
            diff.shifted.append((old, new))
    return diff


def _pair_moved_edits(diff: Diff, left_over: dict[int, Play]) -> None:
    """Find plays edited and renumbered in one go, by the instant they happened."""
    for play in list(diff.new):
        same = [
            old
            for old in left_over.values()
            if play.wallclock is not None
            and (old.period, old.wallclock) == (play.period, play.wallclock)
            and (old.type == play.type or _same_basket(old, play))
        ]
        if len(same) == 1:
            diff.matched.append((left_over.pop(same[0].order), play))
            diff.new.remove(play)


def _same_basket(old: Play, new: Play) -> bool:
    """A jumper relabelled as a layup, say. Two baskets for one team can't share an instant."""
    return old.scoring and new.scoring and old.team_id == new.team_id


def _content(play: Play) -> tuple:
    return (play.period, play.clock, play.type, play.player_ids, play.wallclock)


def _facts(play: Play) -> tuple:
    return (
        play.type,
        play.text,
        play.period,
        play.clock,
        play.scoring,
        play.points,
        play.team_id,
        play.player_ids,
    )


def _same_moment(old: Play, new: Play) -> bool:
    if old.period != new.period:
        return False
    return (old.clock is not None and old.clock == new.clock) or (
        old.wallclock is not None and old.wallclock == new.wallclock
    )


class PollFilter:
    """Distrust a list of plays that suddenly shrinks, until it says so three times."""

    MOST_REMOVED_AT_ONCE = 5
    BELIEVE_AFTER = 3

    def __init__(self) -> None:
        self._trusted = 0
        self._doubts = 0

    def accept(self, count: int) -> bool:
        emptied = count == 0 and self._trusted > 0
        shrunk = self._trusted - count > self.MOST_REMOVED_AT_ONCE
        if emptied or shrunk:
            self._doubts += 1
            if self._doubts < self.BELIEVE_AFTER:
                return False
        self._trusted = count
        self._doubts = 0
        return True
