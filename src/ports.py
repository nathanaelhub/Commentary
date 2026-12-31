"""What each part offers the others. Real and fake versions both follow these."""

from collections.abc import AsyncIterator
from typing import Protocol

from src.types import AudioChunk, Batch, GameInfo, Line, Outgoing, Status


class Clock(Protocol):
    def now(self) -> float:
        """Epoch seconds."""
        ...

    async def sleep(self, seconds: float) -> None: ...


class Feed(Protocol):
    async def info(self) -> GameInfo: ...

    def batches(self) -> AsyncIterator[Batch | Status]:
        """Yield plays as they arrive. Ends when the game does."""
        ...


class Voice(Protocol):
    def stream(self, line: Line) -> AsyncIterator[AudioChunk]: ...

    async def cancel(self, line_id: int) -> None:
        """Stop a line. Harmless if it already ended."""
        ...


class Sink(Protocol):
    """Where the booth sends everything a listener sees or hears."""

    async def send(self, item: Outgoing) -> None: ...

    def position(self, line_id: int) -> float | None:
        """Seconds of the line actually played, or None if nobody is listening."""
        ...
