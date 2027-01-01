"""The game as the feed describes it right now: its own list, never pieced together here."""

from collections.abc import Iterator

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
        self._plays = dict(batch.plays)
        self._keys = list(self._plays)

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

    def is_before(self, keys: tuple[int, ...], key: int) -> bool:
        """Whether all of `keys` come before `key` in the game."""
        if key not in self._plays:
            return False
        earlier = self._keys[: self._keys.index(key)]
        return bool(keys) and all(k in earlier for k in keys)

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
