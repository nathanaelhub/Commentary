"""Plays one line at a time, the most important first, and never a stale one."""

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol

from src.booth.timing import within
from src.ports import Clock, Sink, Voice
from src.types import Line, LineState, Priority, Status

LET_FINISH_SECONDS = 0.7
QUIET_SECONDS = 6.0
WORDS_A_SECOND = 2.7
VOICE_LIMIT_SECONDS = 4.0  # longest wait for the next piece of sound
CANCEL_LIMIT_SECONDS = 0.5  # a big play is waiting
VOICE_REST_SECONDS = 2.0  # pause before trying a failed voice again
LISTENER_GRACE_SECONDS = 2.0  # how far behind a listener may be before we move on
LAST_TRIES = 3  # attempts left for a broken voice once the game is over
_CLOSE_ENOUGH = 0.02
_SHORTEST_NAP = 0.05


class Desk(Protocol):
    """What the scheduler asks of the booth."""

    def recap(self, keys: dict[int, float]) -> Line | None:
        """One line for big plays that waited too long. `keys` maps play to arrival."""
        ...

    def correction(self) -> Line | None: ...

    def on_air(self, line: Line) -> None: ...

    def overtaken(self) -> list[Line]:
        """Queued lines about plays earlier than the one now being called."""
        ...

    def failed(self, line: Line) -> None:
        """The voice gave out before the end of a line."""
        ...

    def on_quiet(self) -> None: ...


class EmptyDesk:
    """For running a scheduler on its own."""

    def recap(self, keys: dict[int, float]) -> Line | None:
        return None

    def correction(self) -> Line | None:
        return None

    def on_air(self, line: Line) -> None: ...

    def overtaken(self) -> list[Line]:
        return []

    def failed(self, line: Line) -> None: ...

    def on_quiet(self) -> None: ...


@dataclass(slots=True)
class _Speech:
    line: Line
    last_sound_at: float
    first_sound_at: float | None = None
    seconds: float = 0.0  # of sound received so far
    complete: bool = False


class Scheduler:
    def __init__(self, voice: Voice, sink: Sink, clock: Clock, desk: Desk | None = None):
        self.voice = voice
        self.correction_due = False
        self.owed: dict[int, float] = {}  # big plays that expired unspoken, and their arrival
        self.finished = False
        self._sink, self._clock = sink, clock
        self._desk = desk or EmptyDesk()
        self._queue: list[Line] = []
        self._wake = asyncio.Event()
        self._closing = False
        self._voice_ok = True
        self._failures = 0  # in a row
        self._rest_until = 0.0

    async def add(self, line: Line, still_true: Callable[[], bool] = lambda: True) -> bool:
        """Queue a line. False if it stopped being true while being announced."""
        await self._sink.send(line)
        await self._sink.send(LineState(line.id, "queued"))
        # Nothing may be awaited between this test and joining the queue.
        if still_true():
            self._queue.append(line)
            self._wake.set()
            return True
        await self._sink.send(LineState(line.id, "dropped"))
        return False

    def unspoken(self) -> tuple[Line, ...]:
        return tuple(self._queue)

    async def withdraw(self, lines: Iterable[Line]) -> None:
        """All of them leave the queue before anything is awaited, so none can start."""
        gone = [line for line in lines if line in self._queue]
        self._queue = [line for line in self._queue if line not in gone]
        for line in gone:
            await self._sink.send(LineState(line.id, "dropped"))

    def owe_correction(self, due: bool) -> None:
        self.correction_due = due
        if due:
            self._wake.set()

    def finish(self) -> None:
        """Say what is left, then stop."""
        self._closing = True
        self._wake.set()

    async def run(self) -> None:
        quiet_since = self._clock.now()
        while True:
            self._wake.clear()
            now = self._clock.now()
            if now < self._rest_until:
                await self._nap(self._rest_until - now)
                continue
            if line := await self._pick():
                await self._speak(line)
                quiet_since = self._clock.now()
            elif self._closing:
                break
            elif now >= quiet_since + QUIET_SECONDS:
                quiet_since = now
                self._desk.on_quiet()
            else:
                await self._nap(quiet_since + QUIET_SECONDS - now)
        self.finished = True

    async def _pick(self) -> Line | None:
        await self._drop_expired()
        if self._closing and self._failures >= LAST_TRIES:
            await self.withdraw(self.unspoken())
            return None
        fresh = max(self._queue, key=lambda line: line.priority, default=None)  # oldest of equals
        if not (fresh and fresh.priority == Priority.BIG):
            if late := self._late_line():
                return late
        if fresh:
            self._queue.remove(fresh)
        return fresh

    def _late_line(self) -> Line | None:
        """Corrections and recaps are worded at the last moment, so they are never stale."""
        if self.correction_due:
            self.correction_due = False
            if line := self._desk.correction():
                return line
        if self.owed:
            keys, self.owed = self.owed, {}
            return self._desk.recap(keys)
        return None

    async def _drop_expired(self) -> None:
        now = self._clock.now()
        await self._too_late(
            [i for i in self._queue if i.expires_at is not None and now >= i.expires_at]
        )

    async def _too_late(self, lines: list[Line]) -> None:
        """Drop lines, but still mention their big plays in a recap."""
        for line in lines:
            if line.priority == Priority.BIG:
                self.owe(line.play_keys, line.arrived_at)
        await self.withdraw(lines)

    def owe(self, keys: Iterable[int], arrived_at: float) -> None:
        self.owed |= {key: arrived_at for key in keys if key not in self.owed}
        self._wake.set()

    async def _speak(self, line: Line) -> None:
        speech = _Speech(line, last_sound_at=self._clock.now())
        # From here the words are fixed, so a later change needs a correction. Nothing has
        # been awaited since the line was picked or worded.
        self._desk.on_air(line)
        await self._too_late(self._desk.overtaken())
        if line.source in ("recap", "correction"):
            await self._sink.send(line)
            await self._sink.send(LineState(line.id, "queued"))
        await self._sink.send(LineState(line.id, "speaking"))
        sound = asyncio.create_task(self._send_sound(speech))
        try:
            while True:
                self._wake.clear()
                if self._must_cut(speech):
                    await self._cut(line, sound)
                    return
                if sound.done():
                    if sound.cancelled() or sound.exception():
                        await self._voice_failed(speech)
                        return
                    left = self._left(speech)
                    if left <= _CLOSE_ENOUGH:
                        break
                    await self._nap(max(left, _SHORTEST_NAP))
                    continue
                waited = self._clock.now() - speech.last_sound_at
                if waited >= VOICE_LIMIT_SECONDS:
                    await self._stop(sound)
                    await self._voice_failed(speech)
                    return
                await self._nap(VOICE_LIMIT_SECONDS - waited, sound)
        finally:
            sound.cancel()
        await self._sink.send(LineState(line.id, "done"))
        await self._voice_works()

    async def _send_sound(self, speech: _Speech) -> None:
        async for chunk in self.voice.stream(speech.line):
            await self._sink.send(chunk)
            speech.last_sound_at = self._clock.now()
            if speech.first_sound_at is None and chunk.pcm:
                speech.first_sound_at = speech.last_sound_at
            speech.seconds += len(chunk.pcm) / 2 / chunk.sample_rate
        if speech.first_sound_at is None:
            raise ValueError("the voice made no sound")
        speech.complete = True

    def _left(self, speech: _Speech) -> float:
        """Seconds until the listener has heard it all. Estimated if nobody is listening."""
        length = speech.seconds
        if not speech.complete:
            length = max(length, len(speech.line.text.split()) / WORDS_A_SECOND)
        if speech.first_sound_at is None:
            return length
        by_clock = speech.first_sound_at + length - self._clock.now()
        heard = self._sink.position(speech.line.id)
        if heard is None:
            return by_clock
        return min(length - heard, by_clock + LISTENER_GRACE_SECONDS)

    def _must_cut(self, speech: _Speech) -> bool:
        current = speech.line.priority
        now = self._clock.now()
        waiting = any(
            line.priority == Priority.BIG and (line.expires_at is None or now < line.expires_at)
            for line in self._queue
        )
        if not waiting or current == Priority.BIG:
            return False
        return current < Priority.NORMAL or self._left(speech) >= LET_FINISH_SECONDS

    async def _cut(self, line: Line, sound: asyncio.Task) -> None:
        try:
            await within(self._clock, CANCEL_LIMIT_SECONDS, self.voice.cancel(line.id))
        except Exception:
            await self._tell_voice_failed()
        await self._stop(sound)
        await self._sink.send(LineState(line.id, "cut"))

    async def _stop(self, sound: asyncio.Task) -> None:
        """Once this returns, no more of the line can reach the page."""
        sound.cancel()
        await asyncio.wait({sound})

    async def _voice_failed(self, speech: _Speech) -> None:
        line = speech.line
        self._failures += 1
        self._rest_until = self._clock.now() + VOICE_REST_SECONDS
        self._desk.failed(line)
        if line.priority == Priority.BIG:
            self.owe(line.play_keys, line.arrived_at)
        heard_some = speech.first_sound_at is not None
        await self._sink.send(LineState(line.id, "cut" if heard_some else "dropped"))
        await self._tell_voice_failed()

    async def _tell_voice_failed(self) -> None:
        if self._voice_ok:
            self._voice_ok = False
            message = "The voice has stopped working. Lines are shown as text while we try again."
            await self._sink.send(Status("voice", False, message))

    async def _voice_works(self) -> None:
        self._failures = 0
        if not self._voice_ok:
            self._voice_ok = True
            await self._sink.send(Status("voice", True, "The voice is working again."))

    async def _nap(self, seconds: float | None, also: asyncio.Task | None = None) -> None:
        """Sleep until the time is up, something is added, or `also` ends."""
        waits = [asyncio.ensure_future(self._wake.wait())]
        if seconds is not None:
            waits.append(asyncio.ensure_future(self._clock.sleep(seconds)))
        try:
            await asyncio.wait({*waits, *([also] if also else [])}, return_when="FIRST_COMPLETED")
        finally:
            for wait in waits:
                wait.cancel()
