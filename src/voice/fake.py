"""A silent voice that takes as long as a real one. Used by tests and fast replays."""

from collections.abc import AsyncIterator

from src.ports import Clock
from src.types import Line
from src.voice.streaming import StreamingVoice

WORDS_PER_SECOND = 2.7
SAMPLE_RATE = 24000
CHUNK_SECONDS = 0.1


class FakeVoice(StreamingVoice):
    def __init__(self, clock: Clock):
        super().__init__(SAMPLE_RATE)
        self._clock = clock

    async def _pcm(self, line: Line) -> AsyncIterator[bytes]:
        left = round(max(1, len(line.text.split())) / WORDS_PER_SECOND * SAMPLE_RATE)
        due = self._clock.now()
        while left > 0:
            samples = min(left, round(CHUNK_SECONDS * SAMPLE_RATE))
            left -= samples
            # Timed from the start of the line, so small oversleeps do not add up.
            due += samples / SAMPLE_RATE
            await self._clock.sleep(due - self._clock.now())
            yield bytes(samples * 2)
