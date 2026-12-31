"""Follow a game as it is played."""

from collections.abc import AsyncIterator

from src.feed.client import Client, FeedError
from src.feed.game import game_info
from src.feed.reader import PollReader, notice, trouble
from src.feed.record import (
    AFTER_FINAL_SECONDS,
    NOT_PLAYED,
    POLL_SECONDS,
    STATUS_SECONDS,
    fetch_plays,
    retry_wait,
)
from src.feed.recording import Poll
from src.ports import Clock
from src.types import Batch, GameInfo, Status


class LiveFeed:
    """Asks the feed every two seconds. Ends five minutes after the final, for late edits.

    Call `info()` again for the latest state and roster: lineups come out at tip-off.
    """

    def __init__(self, client: Client, game_id: int, clock: Clock):
        self._client = client
        self._game_id = game_id
        self._clock = clock
        self._saved: dict | None = None  # raw game, players and lineups
        self._want_lineups = True
        self._checked_at = 0.0  # when the game's state was last asked for
        self._seen_plays = False

    async def info(self) -> GameInfo:
        """Raise FeedError if the game can't be loaded."""
        await self._load()
        return self._describe()

    async def batches(self) -> AsyncIterator[Batch | Status]:
        reader = PollReader()
        failures = 0
        said_waiting = False
        final_at: float | None = None
        saw_it_running = False

        while True:
            try:
                await self._load()
                reader.home_id = self._describe().home.id
                await self._refresh()
                state = self._saved["game"].get("status_state")
                if state in NOT_PLAYED:
                    yield trouble(f"This game is {state}.")
                    return
                if state != "final":
                    final_at = None
                    saw_it_running = True
                elif final_at is None:
                    final_at = self._clock.now()

                plays = await fetch_plays(self._client, self._game_id)
                poll = Poll(self._clock.now(), plays)
                failures = 0
                wait = POLL_SECONDS
                give_up = False
            except FeedError as error:
                give_up = error.fatal
                poll = Poll(self._clock.now(), None, error=str(error))
                failures += 1
                wait = retry_wait(failures, error)

            self._seen_plays = self._seen_plays or bool(poll.plays)
            for item in reader.read(poll):
                yield item
            if give_up:
                return

            if poll.plays == [] and not said_waiting and self._describe().state == "pre":
                said_waiting = True
                yield notice("The game has not started yet.")
            if final_at is not None:
                if not saw_it_running and poll.plays is not None:
                    yield notice("This game is already over.")
                    return
                if self._clock.now() - final_at >= AFTER_FINAL_SECONDS:
                    return
            await self._clock.sleep(wait)

    async def _load(self) -> None:
        """Fetch what we can't start without, once."""
        if self._saved is not None:
            return
        game = await self._client.game(self._game_id)
        saved = {"game": game, "players": [], "lineups": []}
        try:
            info = game_info(saved, "pre", "arrival")
        except ValueError:
            raise FeedError("The feed's reply could not be read.") from None
        saved["players"] = await self._client.players([info.home.id, info.away.id])
        self._saved = saved
        self._checked_at = self._clock.now()
        await self._add_lineups()

    async def _refresh(self) -> None:
        """Now and then, see whether the game has started or ended and lineups are out."""
        if self._clock.now() - self._checked_at < STATUS_SECONDS:
            return
        self._checked_at = self._clock.now()
        try:
            game = await self._client.game(self._game_id)
        except FeedError:
            return  # the plays matter more, and will report any lasting trouble
        self._saved["game"] = self._saved["game"] | {"status_state": game.get("status_state")}
        await self._add_lineups()

    async def _add_lineups(self) -> None:
        if not self._want_lineups:
            return
        try:
            self._saved["lineups"] = await self._client.lineups(self._game_id)
            self._want_lineups = not self._saved["lineups"]  # empty until the game starts
        except FeedError as error:
            self._want_lineups = not error.fatal  # a plan without lineups never gets them

    def _describe(self) -> GameInfo:
        status = self._saved["game"].get("status_state")
        if status == "final":
            state = "final"
        elif status == "in_progress" or self._seen_plays:
            state = "live"
        else:
            state = "pre"
        return game_info(self._saved, state, "arrival")
