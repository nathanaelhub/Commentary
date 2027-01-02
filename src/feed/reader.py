"""Turn polls into what the booth hears. Live games and replays both go through here."""

from dataclasses import replace
from itertools import pairwise

from src.feed.differ import Differ
from src.feed.match import PollFilter
from src.feed.parse import parse_play
from src.feed.recording import Poll
from src.types import Batch, Play, Status

BASKETS_TO_JUDGE_BY = 3
# More first plays than this means the game was under way, even if an earlier poll was empty.
MOST_PLAYS_AT_TIP_OFF = 10


def trouble(message: str) -> Status:
    return Status("feed", False, message)


def notice(message: str) -> Status:
    return Status("feed", True, message)


class PollReader:
    def __init__(self, home_id: int | None = None) -> None:
        self.home_id = home_id  # may be filled in later; scores stay unconfirmed until then
        self._filter = PollFilter()
        self._sides = ScoreSides()
        self._differ = Differ()
        self._problem: str | None = None  # what the listener was last told is wrong
        self._reported: set[str] = set()  # unreadable plays already mentioned
        self._saw_empty_list = False  # before any play
        self._started = False
        self._confirmed = False
        self._last_raw: list[dict] | None = None
        self._last_parsed: tuple[list[Play], set[int]] = ([], set())

    def read(self, poll: Poll) -> list[Batch | Status]:
        """What this poll adds. Nothing, for most polls."""
        if poll.plays is None:
            return self._trouble(poll.error or "The feed did not answer.")
        if not self._filter.accept(len(poll.plays)):
            what = "far fewer plays than before" if poll.plays else "no plays"
            return self._trouble(f"The feed suddenly sent {what}. Keeping the ones we have.")
        plays, unreadable, skipped = self._parse(poll.plays)
        if poll.plays and not plays:
            return self._trouble("The feed's plays could not be read.")

        heard: list[Batch | Status] = []
        if self._problem is not None:
            self._problem = None
            heard.append(notice("The feed is back."))
        if skipped:
            heard.append(notice(_describe_skipped(skipped)))

        if self.home_id is not None:
            self._sides.judge(plays, self.home_id)
        if self._sides.reversed:
            plays = [_swap_sides(play) for play in plays]
        snapshot = self._is_snapshot(len(plays))
        events = self._differ.update(plays, unreadable)
        if events or self._sides.confirmed != self._confirmed:
            self._confirmed = self._sides.confirmed
            heard.append(
                Batch(poll.arrived_at, tuple(events), snapshot, self._confirmed, self._differ.plays)
            )
        return heard

    def _trouble(self, message: str) -> list[Batch | Status]:
        if message == self._problem:
            return []
        self._problem = message
        return [trouble(message)]

    def _is_snapshot(self, count: int) -> bool:
        if self._started:
            return False
        if count == 0:
            self._saw_empty_list = True
            return False
        self._started = True
        return not self._saw_empty_list or count > MOST_PLAYS_AT_TIP_OFF

    def _parse(self, raws: list[dict]) -> tuple[list[Play], set[int], list[str]]:
        """The plays, the numbers of unreadable ones, and the text of any not yet mentioned."""
        if raws == self._last_raw:  # most polls bring nothing new
            return *self._last_parsed, []
        plays: list[Play] = []
        unreadable: set[int] = set()
        skipped: list[str] = []
        for raw in raws:
            try:
                plays.append(parse_play(raw))
            except ValueError as error:
                fields = raw if isinstance(raw, dict) else {}
                if isinstance(fields.get("order"), int):
                    unreadable.add(fields["order"])
                text = str(fields.get("text") or "a play with no text")
                problem = f"{error}: {text}"
                if problem not in self._reported:
                    self._reported.add(problem)
                    skipped.append(text)
        plays.sort(key=lambda play: play.order)
        self._last_raw, self._last_parsed = raws, (plays, unreadable)
        return plays, unreadable, skipped


class ScoreSides:
    """Whether the feed's home and away scores are the right way round.

    The first three baskets decide. Once decided it stays so, because a later oddity is
    far more likely to be one mistyped play than the feed swapping sides mid-game.
    """

    def __init__(self) -> None:
        self.confirmed = False
        self.reversed = False

    def judge(self, plays: list[Play], home_id: int) -> None:
        if self.confirmed:
            return
        agree: list[bool] = []
        for earlier, play in pairwise(plays):
            home_rose = play.home_score > earlier.home_score
            away_rose = play.away_score > earlier.away_score
            if play.scoring and play.team_id is not None and home_rose != away_rose:
                agree.append(home_rose == (play.team_id == home_id))
        agree = agree[:BASKETS_TO_JUDGE_BY]
        if len(agree) == BASKETS_TO_JUDGE_BY and len(set(agree)) == 1:
            self.confirmed = True
            self.reversed = not agree[0]


def _swap_sides(play: Play) -> Play:
    return replace(play, home_score=play.away_score, away_score=play.home_score)


def _describe_skipped(texts: list[str]) -> str:
    if len(texts) == 1:
        return f"Skipped a play that could not be read: {texts[0]}"
    return f"Skipped {len(texts)} plays that could not be read, such as: {texts[0]}"
