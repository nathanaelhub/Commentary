"""Qwen3-TTS 1.7B CustomVoice, run on this Mac by mlx-audio. No key and no network.

https://github.com/Blaizzy/mlx-audio/blob/v0.6.13/mlx_audio/tts/models/qwen3_tts/README.md
"""

import asyncio
from collections.abc import AsyncIterator, Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import numpy as np

from src.types import Line, Priority
from src.voice.errors import VoiceError
from src.voice.streaming import StreamingVoice

MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-bf16"
REVISION = "52f4770fd9726457eae3d3b6aa92047a25a10776"
SAMPLE_RATE = 24000
CHUNK_SECONDS = 0.32  # smaller starts sooner but costs more work a second

# The two built-in speakers whose first language is English.
VOICES = {"play_by_play": "Ryan", "colour": "Aiden"}
CALM = "Speak like a relaxed radio sports announcer, clear and natural."
DELIVERY = {
    Priority.BIG: "Shout with huge excitement, loud and fast, like a radio announcer on a big play."
}

_WARM_UP = Line(0, "play_by_play", "Welcome in.", Priority.NORMAL, (), 0, None, "template", (), "")


def load_model() -> Any:
    """Load the model, downloading it (about 4.5 GB) the first time."""
    try:
        from mlx_audio.tts.utils import load_model as load
    except ImportError:
        raise VoiceError("mlx-audio is not installed, so the local voice cannot run.") from None
    return load(MODEL, revision=REVISION)


class QwenVoice(StreamingVoice):
    def __init__(self, voices: Mapping[str, str] = VOICES, load: Callable[[], Any] = load_model):
        super().__init__(SAMPLE_RATE)
        self._voices = voices
        self._load = load
        self._model: Any = None
        # The model blocks while it works, and is loaded and used on one thread only.
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="qwen")
        # Lines share the model's decoder, so two at once would garble each other.
        self._one_line = asyncio.Lock()

    async def prepare(self) -> None:
        """Load the model and say something unheard, or the first line starts seconds late."""
        async with self._one_line:
            if self._model is not None:
                return
            await self._ready()
        async for _ in self._pcm(_WARM_UP):
            pass

    async def _ready(self) -> None:
        if self._model is None:
            try:
                self._model = await self._run(self._load)
            except VoiceError:
                raise
            except Exception as error:
                raise VoiceError(
                    f"The local voice could not be loaded ({type(error).__name__})."
                ) from None
            self.sample_rate = self._model.sample_rate

    async def _pcm(self, line: Line) -> AsyncIterator[bytes]:
        async with self._one_line:
            await self._ready()
            speech = self._model.generate_custom_voice(
                text=line.text,
                speaker=self._voices[line.speaker],
                language="English",
                instruct=DELIVERY.get(line.priority, CALM),
                stream=True,
                streaming_interval=CHUNK_SECONDS,
            )
            try:
                while (piece := await self._run(_next_piece, speech)) is not None:
                    yield piece
            finally:
                # Queued behind any step still running, so the next line starts clean.
                self._thread.submit(speech.close)

    async def _run(self, work: Callable, *args: Any) -> Any:
        return await asyncio.get_running_loop().run_in_executor(self._thread, work, *args)


def _next_piece(speech: Any) -> bytes | None:
    result = next(speech, None)
    if result is None:
        return None
    audio = result.audio
    if "bfloat16" in str(audio.dtype):  # numpy has no such type
        import mlx.core as mx

        audio = audio.astype(mx.float32)
    samples = np.clip(np.asarray(audio, dtype=np.float32), -1, 1)
    return (samples * 32767).astype("<i2").tobytes()
