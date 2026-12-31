"""Passes what the booth sends to every open browser tab, and hears back from them.

To the browser, as JSON text with a `type`:
    snapshot     run, running, game, scoreboard, lines, statuses. Replaces everything shown.
    line         the `Line` fields, plus state and excitement (None until measured)
    line_state, scoreboard, excitement, status    the fields of the shared type
    audio_start  line_id, sample_rate. Comes before a line's first sound.
    audio_end    line_id. There is no more sound for this line.
    sound        on (this tab plays the sound), elsewhere (another one does)
    ended        the game ended by itself. The last line may play out.
Sound is binary: the line id as 4 bytes (unsigned, little-endian), then mono signed 16-bit
little-endian PCM. Messages arrive in order, and a line keeps one sample rate throughout.

From the browser, as JSON text:
    listen       on. Asks for the sound, or gives it up.
    position     run, line_id, seconds
    alive        nothing to report, but still here

Only one tab plays sound at a time, the one that asked most recently. Two would echo, and
the booth needs one answer to "how far has this line played?".
"""

import asyncio
import json
import math
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass

from src.types import (
    AudioChunk,
    Excitement,
    GameInfo,
    Line,
    LineState,
    Outgoing,
    Scoreboard,
    Status,
    Team,
)

MAX_WAITING_BYTES = 8_000_000  # over a minute of sound at 48 kHz
MESSAGE_OVERHEAD = 200  # so that many tiny messages also count towards the limit
MAX_TRANSCRIPT = 2000  # lines; more than a long game needs
MAX_AIRINGS = 20
STALE_AFTER = 3.0  # seconds without a word from the listening tab, which reports every second


class TooSlowError(Exception):
    """The tab fell too far behind. It should reconnect and get a fresh snapshot."""


class Tab:
    """One open page, and the messages it has not taken yet."""

    def __init__(self, heard_from: float):
        self.heard_from = heard_from
        self.too_slow = asyncio.Event()
        self.waiting_bytes = 0
        self._ready = asyncio.Event()
        self._queue: deque[tuple[int | None, str | bytes]] = deque()  # line id for sound only

    def put(self, message: str | bytes, sound_of: int | None = None) -> None:
        """Never waits. A tab too far behind loses its queue and is marked too slow."""
        if self.too_slow.is_set():
            return
        self.waiting_bytes += len(message) + MESSAGE_OVERHEAD
        if self.waiting_bytes > MAX_WAITING_BYTES:
            self.drain()
            self.too_slow.set()
        else:
            self._queue.append((sound_of, message))
        self._ready.set()

    async def next_message(self) -> str | bytes:
        while not self._queue:
            if self.too_slow.is_set():
                raise TooSlowError
            self._ready.clear()
            await self._ready.wait()
        _, message = self._queue.popleft()
        self.waiting_bytes -= len(message) + MESSAGE_OVERHEAD
        return message

    def drain(self) -> list[str | bytes]:
        messages = [message for _, message in self._queue]
        self._queue.clear()
        self.waiting_bytes = 0
        return messages

    def forget_sound(self, line_id: int | None = None) -> None:
        """Discard unsent sound of one line, or of every line."""
        kept = [
            (sound_of, message)
            for sound_of, message in self._queue
            if sound_of is None or (line_id is not None and sound_of != line_id)
        ]
        self._queue = deque(kept)
        self.waiting_bytes = sum(len(message) + MESSAGE_OVERHEAD for _, message in kept)


@dataclass
class Airing:
    """A line being played, and the one tab that has heard it from the start."""

    tab: Tab | None
    seconds: float = 0.0
    sent: float = 0.0
    sample_rate: int | None = None


class Hub:
    """The booth's `Sink`. Everything runs on one event loop, so nothing needs a lock.

    Call `begin` before the booth sends anything, and `finish` when the game ends. Sound
    sent outside a game is discarded.
    """

    def __init__(self, now: Callable[[], float] = time.monotonic):
        # Real time, not the booth's clock: it measures the browser, which can't be sped up.
        self._now = now
        self._tabs: set[Tab] = set()
        self._sound_tab: Tab | None = None
        self._running = False
        self._game: GameInfo | None = None
        self._reset()

    @property
    def running(self) -> bool:
        return self._running

    def begin(self, game: GameInfo) -> None:
        """Clear the last game from every page and show this one."""
        self._game = game
        self._running = True
        self._reset()
        self._start_over()

    def finish(self, silence: bool = False) -> None:
        """The game is over. `silence` also stops what is playing, for a Stop button."""
        self._running = False
        if not silence:
            self._broadcast({"type": "ended"})
            return
        self._lines = {
            line_id: entry | ({"state": "cut"} if entry["state"] == "speaking" else {})
            for line_id, entry in self._lines.items()
            if entry["state"] != "queued"
        }
        self._start_over()

    async def send(self, item: Outgoing) -> None:
        match item:
            case AudioChunk():
                self._send_sound(item)
            case Line():
                self._send_line(item)
            case LineState():
                self._send_line_state(item)
            case Excitement():
                if item.line_id in self._lines:
                    self._lines[item.line_id]["excitement"] = item.value
                self._broadcast({"type": "excitement", **asdict(item)})
            case Scoreboard():
                self._scoreboard = asdict(item)
                self._broadcast({"type": "scoreboard", **self._scoreboard})
            case Status():
                self._statuses[item.part] = asdict(item)
                self._broadcast({"type": "status", **self._statuses[item.part]})
        # A voice that delivers a line in one burst would otherwise never let tabs read.
        await asyncio.sleep(0)

    def position(self, line_id: int) -> float | None:
        """Seconds of the line heard so far, or None if nobody is hearing it.

        None also covers a listener who joined partway through the line, and a tab that
        has gone quiet. A line whose sound has not begun is at 0.
        """
        tab = self._active_tab()
        if tab is None:
            return None
        airing = self._airings.get(line_id)
        if airing is None:
            return 0.0
        return airing.seconds if airing.tab is tab else None

    def join(self) -> Tab:
        tab = Tab(self._now())
        self._tabs.add(tab)
        tab.put(json.dumps(self._snapshot()))
        self._tell_about_sound(tab)
        return tab

    def leave(self, tab: Tab) -> None:
        self._tabs.discard(tab)
        if tab is self._sound_tab:
            self._give_sound_to(None)

    def receive(self, tab: Tab, text: str) -> None:
        """Take a message from a page. Anything malformed is ignored."""
        tab.heard_from = self._now()
        try:
            message = json.loads(text)
        except (ValueError, RecursionError):
            return
        match message:
            case {"type": "listen", "on": True} if tab in self._tabs:
                self._give_sound_to(tab)
            case {"type": "listen", "on": False} if tab is self._sound_tab:
                self._give_sound_to(None)
            case {
                "type": "position",
                "run": self._run,
                "line_id": int(line_id),
                "seconds": int() | float() as seconds,
            }:
                airing = self._airings.get(line_id)
                if airing and airing.tab is tab and 0 <= seconds < math.inf:
                    airing.seconds = max(airing.seconds, min(seconds, airing.sent))

    def _reset(self) -> None:
        self._run = uuid.uuid4().hex  # line ids may repeat from one game to the next
        self._lines: dict[int, dict] = {}
        self._statuses: dict[str, dict] = {}
        self._scoreboard: dict | None = None
        self._airings: dict[int, Airing] = {}

    def _start_over(self) -> None:
        for tab in self._tabs:
            tab.forget_sound()
        self._broadcast(self._snapshot())

    def _snapshot(self) -> dict:
        return {
            "type": "snapshot",
            "run": self._run,
            "running": self._running,
            "game": game_summary(self._game) if self._game else None,
            "scoreboard": self._scoreboard,
            "lines": list(self._lines.values()),
            "statuses": list(self._statuses.values()),
        }

    def _broadcast(self, message: dict) -> None:
        text = json.dumps(message)
        for tab in self._tabs:
            tab.put(text)

    def _send_line(self, line: Line) -> None:
        before = self._lines.get(line.id, {"state": "queued", "excitement": None})
        entry = asdict(line) | {"state": before["state"], "excitement": before["excitement"]}
        self._lines[line.id] = entry
        if len(self._lines) > MAX_TRANSCRIPT:
            del self._lines[next(iter(self._lines))]
        self._broadcast({"type": "line", **entry})

    def _send_line_state(self, change: LineState) -> None:
        entry = self._lines.get(change.line_id)
        if entry and change.state == "dropped" and entry["state"] == "queued":
            del self._lines[change.line_id]
        elif entry:
            entry["state"] = change.state
        if change.state in ("cut", "dropped"):
            self._airing(change.line_id).tab = None
            for tab in self._tabs:
                tab.forget_sound(change.line_id)
        self._broadcast({"type": "line_state", **asdict(change)})

    def _send_sound(self, chunk: AudioChunk) -> None:
        if not self._running:
            return
        airing = self._airing(chunk.line_id)
        tab = airing.tab
        if tab is None:
            return
        if tab is not self._active_tab():
            airing.tab = None  # a missing middle would sound broken, so give up on this line
            return
        if chunk.sample_rate != airing.sample_rate:
            airing.sample_rate = chunk.sample_rate
            tab.put(
                json.dumps(
                    {
                        "type": "audio_start",
                        "line_id": chunk.line_id,
                        "sample_rate": chunk.sample_rate,
                    }
                )
            )
        if chunk.pcm:
            airing.sent += len(chunk.pcm) / 2 / chunk.sample_rate
            tab.put(chunk.line_id.to_bytes(4, "little") + chunk.pcm, sound_of=chunk.line_id)
        if chunk.last:
            tab.put(json.dumps({"type": "audio_end", "line_id": chunk.line_id}))

    def _airing(self, line_id: int) -> Airing:
        """The line's airing. A new one belongs to whoever is listening right now."""
        if line_id not in self._airings:
            self._airings[line_id] = Airing(self._active_tab())
            if len(self._airings) > MAX_AIRINGS:
                del self._airings[next(iter(self._airings))]
        return self._airings[line_id]

    def _active_tab(self) -> Tab | None:
        tab = self._sound_tab
        if tab is None or tab.too_slow.is_set() or self._now() - tab.heard_from > STALE_AFTER:
            return None
        return tab

    def _give_sound_to(self, tab: Tab | None) -> None:
        if self._sound_tab is tab:
            return
        if self._sound_tab:
            self._sound_tab.forget_sound()
        self._sound_tab = tab
        for each in self._tabs:
            self._tell_about_sound(each)

    def _tell_about_sound(self, tab: Tab) -> None:
        on = tab is self._sound_tab
        elsewhere = self._sound_tab is not None and not on
        tab.put(json.dumps({"type": "sound", "on": on, "elsewhere": elsewhere}))


def game_summary(game: GameInfo) -> dict:
    """What a page needs to name a game."""
    return {
        "id": game.game_id,
        "home": _team(game.home),
        "away": _team(game.away),
        "state": game.state,
        "paced_by": game.paced_by,
    }


def _team(team: Team) -> dict:
    return {"city": team.city, "name": team.name, "abbr": team.abbr}
