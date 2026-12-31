"""Record a live game: every poll, with the time it arrived.

uv run python -m src.feed.record --list 2026-12-31
caffeinate -i uv run python -m src.feed.record GAME_ID
"""

import argparse
import asyncio
import os
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
from dotenv import load_dotenv

from src.clock import ScaledClock
from src.feed.client import Client, FeedError
from src.feed.recording import RecordingWriter
from src.ports import Clock

RECORDINGS = Path(__file__).parents[2] / "recordings"
POLL_SECONDS = 2.0
SLOWEST_RETRY_SECONDS = 30.0
STATUS_SECONDS = 30.0
AFTER_FINAL_SECONDS = 300.0
NOT_PLAYED = {"postponed", "canceled", "abandoned"}


async def record(
    client: Client,
    game_id: int,
    writer: RecordingWriter,
    clock: Clock,
    say: Callable[[str], None] = print,
) -> None:
    """Record until five minutes after the final whistle, so late edits are kept."""
    game: dict = {}
    players: list[dict] = []
    lineups: list[dict] = []
    want_lineups = True
    failures = 0
    status_at: float | None = None
    final_at: float | None = None

    while True:
        try:
            if status_at is None or clock.now() - status_at >= STATUS_SECONDS:
                game = await client.game(game_id)
                if not players:
                    teams = [game["home_team"]["id"], game["visitor_team"]["id"]]
                    players = await client.players(teams)
                    say(f"Recording {describe(game)} to {writer.folder}")
                if want_lineups:
                    try:
                        lineups = await client.lineups(game_id)
                        want_lineups = not lineups  # empty until the game starts
                    except FeedError as error:
                        if error.fatal:
                            want_lineups = False
                            say("Lineups are not available. Recording without them.")
                writer.save_game(game, players, lineups)
                status_at = clock.now()

                state = game.get("status_state")
                if state in NOT_PLAYED:
                    say(f"Stopped: this game is {state}.")
                    return
                if state == "final" and final_at is None:
                    final_at = clock.now()
                    say("Final. Recording five more minutes for late changes.")

            plays = await fetch_plays(client, game_id)
            writer.poll(clock.now(), plays)
            if failures:
                say("The feed is back.")
            failures = 0
            wait = POLL_SECONDS
        except FeedError as error:
            writer.poll(clock.now(), None, str(error))
            if error.fatal:
                say(f"Stopped: {error}")
                return
            failures += 1
            if failures == 1:
                say(f"{error} Trying again.")
            wait = retry_wait(failures, error)

        if final_at is not None and clock.now() - final_at >= AFTER_FINAL_SECONDS:
            say("Done.")
            return
        await clock.sleep(wait)


async def fetch_plays(client: Client, game_id: int) -> list[dict]:
    try:
        return await client.plays(game_id)
    except FeedError as error:
        # The game itself was found, so this only means it has no plays yet.
        if error.code == 404:
            return []
        raise


def retry_wait(failures: int, error: FeedError) -> float:
    """Seconds to wait after this many failures in a row."""
    if error.retry_after is not None:
        return max(POLL_SECONDS, error.retry_after)
    return min(SLOWEST_RETRY_SECONDS, POLL_SECONDS * 2**failures)


def describe(game: dict) -> str:
    away, home = game["visitor_team"], game["home_team"]
    return f"{away['city']} {away['name']} at {home['city']} {home['name']}"


async def _main(args: argparse.Namespace) -> None:
    async with httpx.AsyncClient() as http:
        client = Client(os.environ.get("BALLDONTLIE_API_KEY", ""), http)
        if args.list:
            games = await client.games(args.list)
            for game in games:
                print(f"{game['id']}  {describe(game)}  {game.get('status')}")
            if not games:
                print(f"No games on {args.list}.")
            return
        writer = RecordingWriter(RECORDINGS / str(args.game_id))
        await record(client, args.game_id, writer, ScaledClock())


def main() -> None:
    parser = argparse.ArgumentParser(description="Record a live NBA game")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("game_id", nargs="?", type=int, help="the game to record")
    what.add_argument("--list", type=date.fromisoformat, metavar="YYYY-MM-DD", help="list games")
    args = parser.parse_args()
    load_dotenv()
    try:
        asyncio.run(_main(args))
    except FeedError as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        print("\nStopped. Everything so far is saved.")


if __name__ == "__main__":
    main()
