"""The radio booth: pick a game on the page and hear it called.

    uv run python -m src.app                             # today's games and recordings
    uv run python -m src.app --live GAME_ID              # offer only this game
    uv run python -m src.app --replay data/invented_game # offer only this recording

Then open the address it prints and press Start. Keys are read from .env.
"""

import argparse
import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

import anthropic
import httpx
from dotenv import dotenv_values

from src.booth.booth import Booth, LineWriter
from src.booth.brief import Brief, Draft
from src.booth.writer import Writer, WriterError
from src.clock import ScaledClock
from src.feed.client import Client, FeedError
from src.feed.game import game_info
from src.feed.live import LiveFeed
from src.feed.record import NOT_PLAYED, RECORDINGS
from src.feed.recording import GAME_FILE, RecordingError
from src.feed.replay import FinishedGameFeed, ReplayFeed
from src.ports import Clock, Feed, Voice
from src.session import LoggedFeed, Monitor, SessionLog
from src.types import GameInfo, Status
from src.voice import elevenlabs, inworld
from src.voice.errors import VoiceError
from src.voice.fake import FakeVoice
from src.voice.qwen import QwenVoice
from src.web.app import create_app, serve
from src.web.hub import Hub

ROOT = Path(__file__).resolve().parents[1]
INVENTED = ROOT / "data" / "invented_game"
LOGS = ROOT / "logs"
LATE_NIGHT = timedelta(hours=6)  # a game that began yesterday evening may still be on
_STATES = {"scheduled": "pre", "final": "final"}

log = logging.getLogger(__name__)

type MakeFeed = Callable[[Clock], Feed]


class Games:
    """What can be called right now, and how to follow each one."""

    def __init__(
        self,
        client: Client | None,
        folders: Callable[[], list[Path]],
        only_live: int | None = None,
        today: Callable[[], datetime] = datetime.now,
    ):
        self._client, self._folders, self._only_live = client, folders, only_live
        self._today = today
        self._feeds: dict[int, MakeFeed] = {}
        self.problem = ""  # why the feed's own games are missing from the list

    def feed(self, game_id: int, clock: Clock) -> Feed:
        return self._feeds[game_id](clock)

    async def current(self) -> list[GameInfo]:
        self.problem = ""
        listed: list[tuple[GameInfo, MakeFeed]] = []
        if self._client:
            try:
                listed = await self._from_feed(self._client)
            except FeedError as error:
                self.problem = str(error)
        # A recording of a finished game is better than fetching it: it has the real delays.
        listed.sort(key=lambda entry: entry[0].state == "final")
        current = [entry for entry in listed if entry[0].state != "final"]
        entries = current + self._from_disk() + listed[len(current) :]
        games: dict[int, GameInfo] = {}
        feeds: dict[int, MakeFeed] = {}
        for info, make in entries:
            if info.game_id not in games:
                games[info.game_id], feeds[info.game_id] = info, make
        self._feeds = feeds
        return list(games.values())

    async def _from_feed(self, client: Client) -> list[tuple[GameInfo, MakeFeed]]:
        if self._only_live is not None:
            raws = [await client.game(self._only_live)]
        else:
            now = self._today()
            days = sorted({now.date(), (now - LATE_NIGHT).date()})
            raws = [raw for day in days for raw in await client.games(day)]
        found = []
        for raw in raws:
            status = raw.get("status_state")
            if status in NOT_PLAYED:
                continue
            over = status == "final"
            saved = {"game": raw, "players": [], "lineups": []}
            try:
                info = game_info(
                    saved, _STATES.get(status, "live"), "wallclock" if over else "arrival"
                )
            except ValueError:
                continue
            kind = FinishedGameFeed if over else LiveFeed
            found.append((info, lambda clock, k=kind, i=info.game_id: k(client, i, clock)))
        return found

    def _from_disk(self) -> list[tuple[GameInfo, MakeFeed]]:
        found = []
        for folder in self._folders():
            try:
                info = ReplayFeed(folder, ScaledClock()).describe_finished()
            except RecordingError as error:
                log.warning("Skipping a recording: %s", error)
                continue
            found.append((info, lambda clock, f=folder: ReplayFeed(f, clock)))
        return found


class Station:
    """Runs one game at a time for the page."""

    def __init__(
        self,
        hub: Hub,
        games: Games,
        writer: LineWriter,
        make_voice: Callable[[Clock], Voice],
        make_clock: Callable[[], Clock],
        logs: Path = LOGS,
        sound: bool = True,
    ):
        self._hub, self._games, self._writer = hub, games, writer
        self._make_voice, self._make_clock = make_voice, make_clock
        self._logs, self._sound = logs, sound
        self._running: asyncio.Task | None = None
        self.booth: Booth | None = None

    async def list_games(self) -> list[GameInfo]:
        found = await self._games.current()
        problem = self._games.problem
        if not self._hub.running:
            await self._hub.send(Status("feed", not problem, problem))
        return found

    async def start(self, game_id: int) -> None:
        clock = self._make_clock()
        feed = self._games.feed(game_id, clock)
        try:
            await feed.info()
        except FeedError as error:
            await self._hub.send(Status("feed", False, str(error)))
            raise
        voice = self._make_voice(clock)
        prepare: Callable[[], Awaitable[None]] | None = getattr(voice, "prepare", None)
        if prepare:
            try:
                await prepare()
            except VoiceError as error:
                await self._hub.send(Status("voice", False, str(error)))
                raise
        name = f"session-{datetime.now():%Y%m%d-%H%M%S}-{game_id}.jsonl"
        session = SessionLog(self._logs / name, clock)
        monitor = Monitor(self._hub, session, self._sound)
        self.booth = Booth(LoggedFeed(feed, session), self._writer, voice, monitor, clock)
        self._running = asyncio.create_task(self._run(self.booth, monitor, session))

    async def stop(self) -> None:
        if self._running:
            self._running.cancel()
            with suppress(asyncio.CancelledError):
                await self._running
            self._running = None

    async def _run(self, booth: Booth, monitor: Monitor, session: SessionLog) -> None:
        try:
            await booth.run()
        except Exception as error:
            # Only the kind of error: its text might hold a key.
            log.error("The booth stopped: %s", type(error).__name__)
            await self._hub.send(Status("feed", False, "The booth stopped unexpectedly."))
        finally:
            monitor.close()
            stats = booth.stats
            session.write(
                "summary",
                {
                    "model_lines": stats.model,
                    "template_lines": stats.template,
                    "rejected": dict(stats.rejected),
                },
            )
        self._running = None
        self._hub.finish()


class NoWriter:
    """Stands in for Claude when there is no key, so every line is a ready-made one."""

    async def write(self, brief: Brief) -> Draft:
        raise WriterError("ANTHROPIC_API_KEY is empty.")

    async def pregame(self, info: GameInfo) -> list[Draft]:
        return []


def make_writer(keys: Mapping[str, str | None]) -> LineWriter:
    key = (keys.get("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        print("No ANTHROPIC_API_KEY in .env, so every line will be a ready-made one.")
        return NoWriter()
    # The address is fixed, so a setting in the shell can't send the key somewhere else.
    return Writer(
        anthropic.AsyncAnthropic(api_key=key, base_url="https://api.anthropic.com", max_retries=0)
    )


def voice_maker(
    name: str, keys: Mapping[str, str | None], http: httpx.AsyncClient
) -> Callable[[Clock], Voice]:
    """Raise VoiceError at once if the voice has no key, not when a game starts."""
    if name == "inworld":
        voice = inworld.InworldVoice(keys.get(inworld.KEY_NAME) or "", http)
    elif name == "elevenlabs":
        voice = elevenlabs.ElevenLabsVoice(keys.get(elevenlabs.KEY_NAME) or "")
    elif name == "qwen":
        voice = QwenVoice()
    else:
        return FakeVoice
    return lambda _clock: voice  # one for every game, so a local model loads only once


def recordings() -> list[Path]:
    return [*sorted(p.parent for p in RECORDINGS.glob(f"*/{GAME_FILE}")), INVENTED]


async def run(args: argparse.Namespace) -> None:
    keys = dotenv_values(ROOT / ".env")  # not the shell's, which may be for something else
    async with httpx.AsyncClient() as http:
        client = None
        feed_key = (keys.get("BALLDONTLIE_API_KEY") or "").strip()
        if not args.replay and (feed_key or args.live is not None):
            client = Client(feed_key, http)
        elif not args.replay:
            print("No BALLDONTLIE_API_KEY in .env, so only recordings can be played.")
        folders = recordings
        if args.replay or args.live is not None:
            chosen = [args.replay] if args.replay else []
            folders = lambda: chosen  # noqa: E731
        hub = Hub()
        station = Station(
            hub,
            Games(client, folders, args.live),
            make_writer(keys) if args.rate == 1 else NoWriter(),  # Claude can't keep up
            voice_maker(args.voice, keys, http),
            lambda: ScaledClock(args.rate),
            sound=args.rate == 1,  # a browser can't play faster
        )
        if args.voice == "silent":
            print("The announcers are silent. Choose a voice with --voice.")
        print(f"Open http://127.0.0.1:{args.port} (Ctrl+C to stop)")
        try:
            await serve(create_app(hub, station.list_games, station.start, station.stop), args.port)
        finally:
            await station.stop()


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hear an NBA game called by two AI announcers.")
    game = parser.add_mutually_exclusive_group()
    game.add_argument("--live", type=int, metavar="GAME_ID", help="offer only this game")
    game.add_argument("--replay", type=Path, metavar="FOLDER", help="offer only this recording")
    parser.add_argument("--rate", type=float, default=1.0, help="speed of a replay, without sound")
    parser.add_argument(
        "--voice", choices=("silent", "qwen", "inworld", "elevenlabs"), default="silent"
    )
    parser.add_argument("--port", type=int, default=8123)
    args = parser.parse_args(argv)
    if args.rate <= 0:
        parser.error("--rate must be above 0")
    if args.rate != 1:
        if not args.replay:
            parser.error("--rate only works with --replay")
        args.voice = "silent"
    return args


def main() -> None:
    args = parse()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        asyncio.run(run(args))
    except (FeedError, VoiceError) as error:
        raise SystemExit(str(error)) from None
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
