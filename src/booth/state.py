"""The game as the feed describes it right now.

Scores are kept per play, because the feed can correct an early one. It then reports
only the first play affected, so the change is carried to the later ones here.
"""

from collections.abc import Iterator
from dataclasses import replace

from src.types import Batch, GameInfo, Play

type Score = tuple[int, int]  # home, away


class GameState:
    def __init__(self, info: GameInfo):
        self.info = info
        self.confirmed = False  # the feed has shown which side of the score is which
        self.before_we_joined: set[int] = set()  # plays the listener never heard
        self._plays: dict[int, Play] = {}
        self._keys: list[int] = []  # in game order

    def apply(self, batch: Batch) -> None:
        self.confirmed = batch.score_confirmed
        if batch.snapshot:
            self.before_we_joined |= {event.key for event in batch.events}
        in_order = sorted(batch.events, key=lambda e: e.play.order)
        for event in in_order:
            if event.kind == "removed" and event.key in self._plays:
                self._remove(event.key)
        for event in in_order:
            if event.kind == "changed" and event.key in self._plays:
                self._change(event.key, event.play)
            elif event.kind != "removed" and event.key not in self._plays:
                self._insert(event.key, event.play, at_end=batch.snapshot)

    def play(self, key: int) -> Play | None:
        return self._plays.get(key)

    def plays(self) -> Iterator[tuple[int, Play]]:
        return ((key, self._plays[key]) for key in self._keys)

    @property
    def latest_key(self) -> int | None:
        return self._keys[-1] if self._keys else None

    @property
    def score(self) -> Score | None:
        return self.score_of(self.latest_key)

    def score_of(self, key: int | None) -> Score | None:
        play = self._plays.get(key)
        return (play.home_score, play.away_score) if play else None

    def side(self, play: Play) -> int | None:
        """0 if the home team made this play, 1 if the away team did."""
        ids = (self.info.home.id, self.info.away.id)
        return ids.index(play.team_id) if play.team_id in ids else None

    def adds_up(self, key: int) -> bool:
        """A basket's score is the score before it plus its points, on the right side."""
        play, side = self._plays[key], self.side(self._plays[key])
        if side is None or not play.scoring or play.points <= 0:
            return False
        before = self._score_without(play, side)
        earlier = self._before(key)
        return min(before) >= 0 and (earlier is None or self.score_of(earlier) == before)

    def margins(self, key: int) -> tuple[int, int] | None:
        """How far the scoring team was ahead before and after. None if unsure."""
        if not self.confirmed or not self.adds_up(key):
            return None
        play = self._plays[key]
        side = self.side(play)
        before, after = self._score_without(play, side), self.score_of(key)
        return before[side] - before[1 - side], after[side] - after[1 - side]

    def leader_before(self, key: int) -> int | None:
        """The team that last led before this play."""
        for earlier in reversed(self._keys[: self._keys.index(key)]):
            home, away = self.score_of(earlier)
            if home != away:
                return self.info.home.id if home > away else self.info.away.id
        play = self._plays[key]
        home, away = self._score_without(play, self.side(play))
        if home != away:
            return self.info.home.id if home > away else self.info.away.id
        return None

    def _score_without(self, play: Play, side: int) -> Score:
        points = (play.points, 0) if side == 0 else (0, play.points)
        return play.home_score - points[0], play.away_score - points[1]

    def _before(self, key: int) -> int | None:
        place = self._keys.index(key)
        return self._keys[place - 1] if place else None

    def _insert(self, key: int, play: Play, at_end: bool) -> None:
        place = len(self._keys)
        while not at_end and place and _is_later(self._plays[self._keys[place - 1]], play):
            place -= 1
        self._keys.insert(place, key)
        self._plays[key] = play

    def _remove(self, key: int) -> None:
        place = self._keys.index(key)
        play, side = self._plays[key], self.side(self._plays[key])
        after = self.score_of(key)
        before = self.score_of(self._before(key))
        if before is None:
            counts = play.scoring and side is not None
            before = self._score_without(play, side) if counts else after
        self._keys.pop(place)
        del self._plays[key]
        self._carry(place, after, before)

    def _change(self, key: int, play: Play) -> None:
        old = self.score_of(key)
        self._plays[key] = play
        self._carry(self._keys.index(key) + 1, old, self.score_of(key))

    def _carry(self, place: int, old: Score, new: Score) -> None:
        """Move later scores by the same amount, if they were built on the old one."""
        if old == new or place >= len(self._keys):
            return
        following = self._plays[self._keys[place]]
        gained = (following.home_score - old[0], following.away_score - old[1])
        points = following.points if following.scoring else 0
        if min(gained) < 0 or sum(gained) != points:
            return
        for key in self._keys[place:]:
            play = self._plays[key]
            self._plays[key] = replace(
                play,
                home_score=play.home_score + new[0] - old[0],
                away_score=play.away_score + new[1] - old[1],
            )


def _is_later(a: Play, b: Play) -> bool:
    if a.period != b.period:
        return a.period > b.period
    if a.clock is not None and b.clock is not None and a.clock != b.clock:
        return a.clock < b.clock
    if a.wallclock is not None and b.wallclock is not None:
        return a.wallclock > b.wallclock
    return False
