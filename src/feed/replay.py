"""Play back a game that is over, at the pace it really had.

`ReplayFeed(folder, clock)` replays a recording. `FinishedGameFeed(client, game_id, clock)`
is for a game nobody recorded: it is fetched once and paced by when each play happened,
so it shows none of the feed's real delay.
"""

from collections.abc import AsyncIterator, Iterable
from pathlib import Path

from src.feed.client import Client, FeedError
from src.feed.game import game_info
from src.feed.parse import parse_wallclock
from src.feed.reader import PollReader, trouble
from src.feed.recording import Poll, RecordingError, load_game, read_polls
from src.ports import Clock
from src.types import Batch, GameInfo, Status


class ReplayFeed:
    """A recorded game. `info().state` follows the replay, not the saved final result."""

    def __init__(self, folder: Path, clock: Clock):
        """Raise RecordingError if there is no usable recording in the folder."""
        self._folder = Path(folder)
        self._clock = clock
        first = next((p.plays for p in read_polls(self._folder) if p.plays is not None), None)
        try:
            saved = load_game(self._folder)
            self._info = game_info(saved, "live" if first else "pre", "arrival")
        except ValueError as error:
            raise RecordingError(f"{self._folder} is damaged: {error}") from error
        self._saved = saved
        self._state = self._info.state

    def describe_finished(self) -> GameInfo:
        """The game as it is today, for a list of games to choose from."""
        return game_info(self._saved, "final", "arrival")

    async def info(self) -> GameInfo:
        return game_info(self._saved, self._state, "arrival")

    async def batches(self) -> AsyncIterator[Batch | Status]:
        self._state = self._info.state
        reader = PollReader(self._info.home.id)
        try:
            async for item in _play_back(read_polls(self._folder), reader, self._clock):
                if isinstance(item, Batch):
                    self._state = "live"
                yield item
        except RecordingError:
            yield trouble("The recording is damaged from here on, so the replay stops.")
        self._state = "final"


class FinishedGameFeed:
    """A finished game that was never recorded, fetched once when first needed."""

    def __init__(self, client: Client, game_id: int, clock: Clock):
        self._client = client
        self._game_id = game_id
        self._clock = clock
        self._saved: dict | None = None
        self._polls: list[Poll] = []
        self._state = "pre"

    async def info(self) -> GameInfo:
        """Raise FeedError if the game can't be fetched or isn't over."""
        await self._fetch()
        return self._describe()

    async def batches(self) -> AsyncIterator[Batch | Status]:
        try:
            await self._fetch()
        except FeedError as error:
            yield trouble(str(error))
            return
        self._state = "pre"
        reader = PollReader(self._describe().home.id)
        async for item in _play_back(self._polls, reader, self._clock):
            if isinstance(item, Batch):
                self._state = "live"
            yield item
        self._state = "final"

    async def _fetch(self) -> None:
        if self._saved is not None:
            return
        game = await self._client.game(self._game_id)
        if game.get("status_state") != "final":
            raise FeedError("This game is not over, so it can't be replayed yet.", fatal=True)
        saved = {"game": game, "players": [], "lineups": []}
        try:
            info = game_info(saved, "pre", "wallclock")
        except ValueError:
            raise FeedError("The feed's reply could not be read.") from None
        saved["players"] = await self._client.players([info.home.id, info.away.id])
        try:
            saved["lineups"] = await self._client.lineups(self._game_id)
        except FeedError:
            pass  # the players list has most names, and the rest are called by team
        self._polls = _polls_from_wallclocks(await self._client.plays(self._game_id))
        self._saved = saved

    def _describe(self) -> GameInfo:
        return game_info(self._saved, self._state, "wallclock")


async def _play_back(
    polls: Iterable[Poll], reader: PollReader, clock: Clock
) -> AsyncIterator[Batch | Status]:
    """Release each poll as long after the first as it really was."""
    offset: float | None = None
    for poll in polls:
        if offset is None:
            offset = clock.now() - poll.arrived_at
        due = poll.arrived_at + offset
        if due > clock.now():
            await clock.sleep(due - clock.now())
        for item in reader.read(Poll(due, poll.plays, poll.same, poll.error)):
            yield item


def _polls_from_wallclocks(raws: list[dict]) -> list[Poll]:
    """The polls we would have seen had each play been listed the moment it happened."""
    if not raws:
        raise FeedError("The feed has no plays for this game.", fatal=True)
    raws = sorted(raws, key=_order)
    known = [moment for raw in raws if (moment := _wallclock(raw)) is not None]
    if not known:
        raise FeedError("The feed doesn't say when its plays happened, so it can't be paced.")

    now = known[0]
    polls = [Poll(now, [])]  # as if watching since before tip-off
    for count, raw in enumerate(raws, start=1):
        # A play with no time, or one before the last play's, comes along with the last.
        moment = max(now, _wallclock(raw) or now)
        if moment == now and polls[-1].plays:
            polls.pop()
        polls.append(Poll(moment, raws[:count]))
        now = moment
    return polls


def _order(raw: dict) -> float:
    order = raw.get("order") if isinstance(raw, dict) else None
    return order if isinstance(order, int) else float("inf")


def _wallclock(raw: dict) -> float | None:
    try:
        return parse_wallclock(raw.get("wallclock"))
    except (AttributeError, TypeError, ValueError):
        return None
