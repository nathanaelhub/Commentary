"""Inworld TTS-2, streamed over HTTP as one JSON message a line.

https://docs.inworld.ai/api-reference/ttsAPI/texttospeech/synthesize-speech-stream
"""

import json
from collections.abc import AsyncIterator, Mapping

import httpx

from src.types import Line, Priority
from src.voice.errors import VoiceError
from src.voice.pcm import decode_audio, unreadable
from src.voice.service import TIMEOUT_SECONDS, checked_key, refusal, unreachable
from src.voice.streaming import StreamingVoice

URL = "https://api.inworld.ai/tts/v1/voice:stream"
MODEL = "inworld-tts-2"
KEY_NAME = "INWORLD_API_KEY"
SAMPLE_RATE = 24000

# Stock voices.
VOICES = {"play_by_play": "Alex", "colour": "Dennis"}
# https://docs.inworld.ai/tts/capabilities/steering
DELIVERY = {
    Priority.BIG: "[shouting with excitement, very loud and very fast] ",
}


class InworldVoice(StreamingVoice):
    def __init__(self, key: str, http: httpx.AsyncClient, voices: Mapping[str, str] = VOICES):
        super().__init__(SAMPLE_RATE)
        self._key = checked_key(key, KEY_NAME)
        self._http = http
        self._voices = voices

    async def _pcm(self, line: Line) -> AsyncIterator[bytes]:
        request = self._http.stream(
            "POST",
            URL,
            headers={"Authorization": f"Basic {self._key}"},
            json={
                "text": DELIVERY.get(line.priority, "") + line.text,
                "voiceId": self._voices[line.speaker],
                "modelId": MODEL,
                "language": "en-US",
                "audioConfig": {"audioEncoding": "PCM", "sampleRateHertz": SAMPLE_RATE},
            },
            timeout=TIMEOUT_SECONDS,
        )
        try:
            # Leaving this block hangs up, which is how the service is told to stop.
            async with request as response:
                if response.status_code != 200:
                    raise refusal(response.status_code, KEY_NAME)
                async for text in response.aiter_lines():
                    if text.strip():
                        yield _audio(text)
        except httpx.HTTPError as error:
            raise unreachable(error) from None


def _audio(text: str) -> bytes:
    try:
        message = json.loads(text)
    except ValueError:
        raise unreadable() from None
    if not isinstance(message, dict):
        raise unreadable()
    if error := message.get("error"):
        code = error.get("code") if isinstance(error, dict) else None
        reason = f"code {code}" if isinstance(code, int) else "no reason given"
        raise VoiceError(f"The voice service stopped with an error ({reason}).")
    result = message.get("result")
    if not isinstance(result, dict):
        raise unreadable()
    # Messages that only carry timing have no audio.
    return decode_audio(result.get("audioContent") or "")
