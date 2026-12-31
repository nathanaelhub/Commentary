"""ElevenLabs v4 Turbo, over its dialogue WebSocket.

https://elevenlabs.io/docs/api-reference/text-to-dialogue/ttd-websocket
"""

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Mapping

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

from src.types import Line, Priority
from src.voice.errors import VoiceError
from src.voice.pcm import decode_audio, unreadable
from src.voice.service import TIMEOUT_SECONDS, checked_key, refusal, unreachable
from src.voice.streaming import StreamingVoice

URL = "wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input"
MODEL = "eleven_v4_turbo"
KEY_NAME = "ELEVENLABS_API_KEY"
SAMPLE_RATE = 24000

# "Infinity" stock voices: Lawrence (bright, informative) and Wyatt (seasoned mentor).
# The older Default voices expire on 2026-12-31.
# https://elevenlabs.io/docs/help-center/product/voices/my-voices/what-are-default-voices
VOICES = {"play_by_play": "ktkP7Nsj67dw2zcplQYt", "colour": "FrS6cKLB1wg4WYgPa9GW"}
# https://elevenlabs.io/docs/overview/capabilities/text-to-speech/best-practices
DELIVERY = {Priority.BIG: "[excited] [shouting] "}

_LARGEST_MESSAGE = 16 * 1024 * 1024
_CLOSE_SECONDS = 1.0

# At debug level the library logs every request header, and ours holds the key.
_quiet = logging.getLogger("src.voice.elevenlabs.socket")
_quiet.setLevel(logging.WARNING)


class ElevenLabsVoice(StreamingVoice):
    def __init__(self, key: str, voices: Mapping[str, str] = VOICES, url: str = URL):
        super().__init__(SAMPLE_RATE)
        self._key = checked_key(key, KEY_NAME)
        self._voices = voices
        self._url = f"{url}?model_id={MODEL}&output_format=pcm_{SAMPLE_RATE}"

    async def _pcm(self, line: Line) -> AsyncIterator[bytes]:
        voice = self._voices[line.speaker]
        text = DELIVERY.get(line.priority, "") + line.text
        try:
            # A connection for each line: v4 Turbo takes one voice per connection, and
            # hanging up is the only way it offers to stop a line part-way.
            async with connect(
                self._url,
                additional_headers={"xi-api-key": self._key},
                open_timeout=TIMEOUT_SECONDS,
                close_timeout=_CLOSE_SECONDS,
                max_size=_LARGEST_MESSAGE,
                logger=_quiet,
            ) as socket:
                await socket.send(json.dumps({"voices": [voice]}))
                await socket.send(json.dumps({"inputs": [{"text": text, "voice_id": voice}]}))
                # Says there is no more text, so a short line is not held back for more.
                await socket.send(json.dumps({"close_socket": True}))
                while not (message := await _receive(socket)).get("is_final"):
                    if encoded := message.get("audio"):
                        yield decode_audio(encoded)
        except InvalidStatus as error:
            raise refusal(error.response.status_code, KEY_NAME) from None
        except ConnectionClosed:
            raise VoiceError("The voice service hung up before the line was finished.") from None
        except (OSError, InvalidHandshake) as error:
            raise unreachable(error) from None


async def _receive(socket: ClientConnection) -> dict:
    async with asyncio.timeout(TIMEOUT_SECONDS):
        text = await socket.recv()
    try:
        message = json.loads(text)
    except ValueError:
        raise unreadable() from None
    if not isinstance(message, dict):
        raise unreadable()
    if error := message.get("error"):
        # Documented as a plain identifier. Anything else might quote the request.
        known = isinstance(error, str) and re.fullmatch(r"[a-z_]{1,60}", error)
        reason = error.replace("_", " ") if known else "no reason given"
        raise VoiceError(f"The voice service stopped with an error ({reason}).")
    return message
