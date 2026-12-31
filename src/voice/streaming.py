"""What every voice shares: chunks in order, a clean ending, and cancelling at once."""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from weakref import WeakValueDictionary

from src.types import AudioChunk, Line
from src.voice.errors import VoiceError


@dataclass(eq=False)
class _Playing:
    """One line on its way. `pieces` holds PCM, then an error or None for the end."""

    stopped: bool = False
    pieces: asyncio.Queue[bytes | VoiceError | None] = field(default_factory=asyncio.Queue)


class StreamingVoice(ABC):
    """Follows the `Voice` protocol. A voice only has to supply `_pcm`.

    A finished line ends with an empty chunk marked `last`: waiting to learn which chunk
    of sound is the final one would delay them all. A cancelled line just stops.
    """

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        # Weak, so a stream that nobody ever listens to is forgotten with its generator.
        self._playing: WeakValueDictionary[int, _Playing] = WeakValueDictionary()
        self._fetching: set[asyncio.Task[None]] = set()

    @abstractmethod
    def _pcm(self, line: Line) -> AsyncIterator[bytes]:
        """Yield 16-bit mono PCM in pieces of any length."""

    def stream(self, line: Line) -> AsyncIterator[AudioChunk]:
        # Registered here, not on first use, so a line can be cancelled before it is heard.
        playing = self._playing[line.id] = _Playing()
        return self._chunks(line, playing)

    async def cancel(self, line_id: int) -> None:
        playing = self._playing.get(line_id)
        if playing:
            playing.stopped = True
            playing.pieces.put_nowait(None)  # wakes a listener waiting for sound

    async def _chunks(self, line: Line, playing: _Playing) -> AsyncIterator[AudioChunk]:
        if playing.stopped:
            return
        # A separate task, so that cancelling never waits for a service to answer.
        fetching = asyncio.create_task(self._fetch(line, playing))
        self._fetching.add(fetching)
        fetching.add_done_callback(self._fetching.discard)
        try:
            half_sample = b""
            heard = False
            while (piece := await playing.pieces.get()) is not None and not playing.stopped:
                if isinstance(piece, VoiceError):
                    raise piece
                piece = half_sample + piece
                whole = len(piece) - len(piece) % 2
                half_sample = piece[whole:]
                if whole:
                    heard = True
                    yield AudioChunk(line.id, piece[:whole], self.sample_rate, last=False)
            if playing.stopped:
                return
            if not heard:
                raise VoiceError("The voice sent no sound for this line.")
            yield AudioChunk(line.id, b"", self.sample_rate, last=True)
        finally:
            fetching.cancel()

    async def _fetch(self, line: Line, playing: _Playing) -> None:
        ending: VoiceError | None = None
        try:
            async for piece in self._pcm(line):
                playing.pieces.put_nowait(piece)
        except VoiceError as error:
            ending = error
        except Exception as error:
            # Only the kind of error: its text could quote the request, key included.
            ending = VoiceError(f"The voice failed unexpectedly ({type(error).__name__}).")
        playing.pieces.put_nowait(ending)
