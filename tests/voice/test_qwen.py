import asyncio
import sys
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from src.types import Priority
from src.voice.errors import VoiceError
from src.voice.qwen import QwenVoice
from tests.voice.helpers import collect, line


class FakeModel:
    sample_rate = 24000

    def __init__(self, pieces=((0.0, 0.5), (-1.0, 2.0)), error=None):
        self.pieces, self.error = pieces, error
        self.calls, self.closed, self.threads = [], 0, set()

    def generate_custom_voice(self, **asked):
        self.calls.append(asked)
        try:
            for piece in self.pieces:
                self.threads.add(threading.current_thread().name)
                yield SimpleNamespace(audio=np.array(piece, dtype=np.float32))
            if self.error:
                raise self.error
        finally:
            self.threads.add(threading.current_thread().name)
            self.closed += 1


async def test_samples_become_16_bit_and_never_wrap_round():
    chunks = await collect(QwenVoice(load=FakeModel).stream(line()))
    samples = np.frombuffer(b"".join(chunk.pcm for chunk in chunks), dtype="<i2")
    assert samples.tolist() == [0, 16383, -32767, 32767]
    assert chunks[-1].last


async def test_request_names_speaker_language_and_delivery():
    model = FakeModel()
    voice = QwenVoice(load=lambda: model)
    await collect(voice.stream(line("Good.", speaker="play_by_play")))
    await collect(voice.stream(line("Good.", speaker="colour", priority=Priority.BIG)))
    first, second = model.calls
    assert first["text"] == second["text"] == "Good."
    assert first["language"] == "English"
    assert first["stream"] is True
    assert first["speaker"] != second["speaker"]
    assert first["instruct"] != second["instruct"]


async def test_model_loads_once_and_stays_on_one_thread():
    models = []

    def load():
        models.append(FakeModel())
        models[-1].threads.add(threading.current_thread().name)
        return models[-1]

    voice = QwenVoice(load=load)
    await voice.prepare()
    await collect(voice.stream(line(id=1)))
    await collect(voice.stream(line(id=2)))
    (model,) = models
    assert len(model.threads) == 1
    assert threading.current_thread().name not in model.threads


async def test_cancel_stops_the_model_before_the_next_line():
    model = FakeModel(pieces=[(0.1, 0.1)] * 10_000)
    voice = QwenVoice(load=lambda: model)
    stream = voice.stream(line(id=1))
    assert (await anext(stream)).pcm
    await voice.cancel(1)
    assert await collect(stream) == []
    model.pieces = [(0.2, 0.2)]
    chunks = await asyncio.wait_for(collect(voice.stream(line(id=2))), 1)
    assert chunks[-1].last
    assert model.closed == 2


async def test_service_failure_raises_voice_error():
    voice = QwenVoice(load=lambda: FakeModel(error=RuntimeError("Metal ran out of memory")))
    with pytest.raises(VoiceError, match="RuntimeError"):
        await collect(voice.stream(line()))


async def test_model_that_will_not_load_is_a_voice_error():
    def load():
        raise OSError("/Users/somebody/weights are broken")

    with pytest.raises(VoiceError, match=r"could not be loaded \(OSError\)") as caught:
        await QwenVoice(load=load).prepare()
    assert "somebody" not in str(caught.value)


async def test_missing_package_says_so(monkeypatch):
    monkeypatch.setitem(sys.modules, "mlx_audio", None)
    monkeypatch.setitem(sys.modules, "mlx_audio.tts.utils", None)
    with pytest.raises(VoiceError, match="mlx-audio is not installed"):
        await QwenVoice().prepare()
