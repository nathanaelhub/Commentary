import asyncio

import pytest

from src.clock import ManualClock
from src.voice.errors import VoiceError
from src.voice.fake import FakeVoice
from src.voice.streaming import StreamingVoice
from tests.voice.helpers import collect, line

TWENTY_SEVEN_WORDS = " ".join(["word"] * 27)


async def test_fake_voice_speaks_at_2_7_words_a_second():
    clock = ManualClock(start=100.0)
    playing = asyncio.create_task(collect(FakeVoice(clock).stream(line(TWENTY_SEVEN_WORDS))))
    await clock.run_for(9.9)
    assert not playing.done()
    await clock.run_for(0.2)
    chunks = playing.result()
    seconds = sum(len(chunk.pcm) for chunk in chunks) / 2 / chunks[0].sample_rate
    assert seconds == pytest.approx(10.0, abs=0.001)
    assert not any(b"".join(chunk.pcm for chunk in chunks))
    assert [chunk.last for chunk in chunks] == [False] * (len(chunks) - 1) + [True]
    assert {chunk.line_id for chunk in chunks} == {1}


async def test_cancel_stops_within_one_chunk():
    clock = ManualClock()
    voice = FakeVoice(clock)
    heard = []

    async def listen():
        async for chunk in voice.stream(line(TWENTY_SEVEN_WORDS)):
            heard.append(chunk)

    playing = asyncio.create_task(listen())
    await clock.run_for(2.0)
    before = len(heard)
    await voice.cancel(1)
    await clock.run_for(0.0)
    assert playing.done()
    assert before > 0
    assert len(heard) <= before + 1
    assert not any(chunk.last for chunk in heard)


async def test_cancel_after_end_is_harmless():
    clock = ManualClock()
    voice = FakeVoice(clock)
    playing = asyncio.create_task(collect(voice.stream(line("Good."))))
    await clock.run_for(1.0)
    assert playing.done()
    await voice.cancel(1)
    await voice.cancel(999)


async def test_cancel_before_listening_starts_stays_silent():
    voice = FakeVoice(ManualClock())
    stream = voice.stream(line())
    await voice.cancel(1)
    assert await collect(stream) == []


async def test_cancelling_one_line_leaves_the_next_alone():
    clock = ManualClock()
    voice = FakeVoice(clock)
    first = asyncio.create_task(collect(voice.stream(line(TWENTY_SEVEN_WORDS, id=1))))
    await clock.run_for(1.0)
    await voice.cancel(1)
    second = asyncio.create_task(collect(voice.stream(line("Here we go.", id=2))))
    await clock.run_for(2.0)
    assert first.done()
    assert second.result()[-1].last


class Broken(StreamingVoice):
    def __init__(self, pieces, error=None):
        super().__init__(sample_rate=24000)
        self._pieces, self._error = pieces, error

    async def _pcm(self, line):
        for piece in self._pieces:
            yield piece
        if self._error:
            raise self._error


async def test_samples_split_across_pieces_are_rejoined():
    chunks = await collect(Broken([b"\x01", b"\x02\x03", b"\x04\x05"]).stream(line()))
    assert all(len(chunk.pcm) % 2 == 0 for chunk in chunks)
    assert (
        b"".join(chunk.pcm for chunk in chunks) == b"\x01\x02\x03\x04"
    )  # half a sample is dropped
    assert chunks[-1].last


async def test_no_sound_at_all_is_a_failure():
    with pytest.raises(VoiceError, match="no sound"):
        await collect(Broken([]).stream(line()))


async def test_sound_before_a_failure_is_still_delivered():
    heard = []
    with pytest.raises(VoiceError, match="gone"):
        async for chunk in Broken([b"\0\0"], VoiceError("gone")).stream(line()):
            heard.append(chunk)
    assert len(heard) == 1 and not heard[0].last


async def test_unexpected_errors_become_voice_errors_without_their_text():
    with pytest.raises(VoiceError) as caught:
        await collect(Broken([b"\0\0"], KeyError("secret-key")).stream(line()))
    assert "KeyError" in str(caught.value)
    assert "secret-key" not in str(caught.value)
