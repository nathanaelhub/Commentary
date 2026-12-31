"""A recorded game on disk: what every poll said, and when it arrived.

A recording is a folder holding `game.json` and `polls.jsonl.gz`. Each poll is its own
gzip member, so a crash loses at most the last one, and an unchanged poll is stored as
a short "same" note.
"""

import gzip
import json
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

GAME_FILE = "game.json"
POLLS_FILE = "polls.jsonl.gz"
_READ_SIZE = 65536
_GZIP_ONLY = 31  # zlib's code for "expect a gzip header"


class RecordingError(Exception):
    """A recording is missing or damaged."""


@dataclass(frozen=True, slots=True)
class Poll:
    arrived_at: float
    plays: list[dict] | None  # None when the poll failed
    same: bool = False
    error: str | None = None


class RecordingWriter:
    def __init__(self, folder: Path):
        self._folder = Path(folder)
        self._folder.mkdir(parents=True, exist_ok=True)
        self._polls = self._folder / POLLS_FILE
        self._last: list[dict] | None = None
        self._drop_half_written_poll()

    @property
    def folder(self) -> Path:
        return self._folder

    def save_game(self, game: dict, players: list[dict], lineups: list[dict]) -> None:
        content = {"game": game, "players": players, "lineups": lineups}
        temporary = self._folder / f"{GAME_FILE}.tmp"
        temporary.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")
        temporary.replace(self._folder / GAME_FILE)

    def poll(self, arrived_at: float, plays: list[dict] | None, error: str | None = None) -> None:
        if plays is None:
            entry = {"arrived_at": arrived_at, "error": error or "unknown error"}
        elif plays == self._last:
            entry = {"arrived_at": arrived_at, "same": True}
        else:
            entry = {"arrived_at": arrived_at, "plays": plays}
            self._last = plays
        line = json.dumps(entry, separators=(",", ":")) + "\n"
        with self._polls.open("ab") as file:
            file.write(gzip.compress(line.encode(), mtime=0))

    def _drop_half_written_poll(self) -> None:
        """Anything added after a half-written poll would be unreadable."""
        if not self._polls.exists():
            return
        good_until = max((end for _, end in _members(self._polls)), default=0)
        with self._polls.open("r+b") as file:
            file.truncate(good_until)


def load_game(folder: Path) -> dict:
    path = Path(folder) / GAME_FILE
    if not path.exists():
        raise RecordingError(f"No recording at {folder}: {GAME_FILE} is missing")
    return json.loads(path.read_text(encoding="utf-8"))


def read_polls(folder: Path) -> Iterator[Poll]:
    path = Path(folder) / POLLS_FILE
    if not path.exists():
        raise RecordingError(f"No recording at {folder}: {POLLS_FILE} is missing")
    last: list[dict] | None = None
    for text, _ in _members(path):
        entry = json.loads(text)
        if "error" in entry:
            yield Poll(entry["arrived_at"], None, error=entry["error"])
        elif entry.get("same"):
            yield Poll(entry["arrived_at"], last, same=True)
        else:
            last = entry["plays"]
            yield Poll(entry["arrived_at"], last)


def _members(path: Path) -> Iterator[tuple[bytes, int]]:
    """Yield each complete gzip member and where it ends. A cut-off last one is skipped."""
    with path.open("rb") as file:
        waiting = b""
        while waiting or (waiting := file.read(_READ_SIZE)):
            member = zlib.decompressobj(_GZIP_ONLY)
            text = b""
            while not member.eof:
                try:
                    text += member.decompress(waiting)
                except zlib.error as error:
                    raise RecordingError(f"{path} is damaged: {error}") from error
                if member.eof:
                    break
                waiting = file.read(_READ_SIZE)
                if not waiting:
                    return
            waiting = member.unused_data
            yield text, file.tell() - len(waiting)
