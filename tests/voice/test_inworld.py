import asyncio
import base64
import json

import httpx
import pytest

from src.types import Priority
from src.voice.errors import VoiceError
from src.voice.inworld import InworldVoice
from tests.voice.helpers import collect, line, wav

KEY = "c2VjcmV0LWtleQ=="


def said(pcm):
    return json.dumps({"result": {"audioContent": base64.b64encode(pcm).decode()}}) + "\n"


def voice_answering(answer):
    return InworldVoice(KEY, httpx.AsyncClient(transport=httpx.MockTransport(answer)))


def voice_saying(body, status=200):
    return voice_answering(lambda request: httpx.Response(status, content=body))


class Pieces(httpx.AsyncByteStream):
    """A reply that arrives in pieces, then optionally never finishes."""

    def __init__(self, pieces, then_hang=False):
        self.pieces, self.then_hang, self.closed = pieces, then_hang, False

    async def __aiter__(self):
        for piece in self.pieces:
            yield piece
        if self.then_hang:
            await asyncio.Event().wait()

    async def aclose(self):
        self.closed = True


async def test_request_follows_the_documented_shape():
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(200, text=said(b"\0\0"))

    voice = voice_answering(answer)
    await collect(voice.stream(line("Good.", speaker="play_by_play")))
    await collect(voice.stream(line("Good.", speaker="colour", priority=Priority.BIG)))
    first, second = (json.loads(request.content) for request in seen)
    assert str(seen[0].url) == "https://api.inworld.ai/tts/v1/voice:stream"
    assert seen[0].headers["Authorization"] == f"Basic {KEY}"
    assert first["modelId"] == "inworld-tts-2"
    assert first["audioConfig"] == {"audioEncoding": "PCM", "sampleRateHertz": 24000}
    assert first["text"] == "Good."
    assert first["voiceId"] != second["voiceId"]
    assert second["text"].startswith("[") and second["text"].endswith("] Good.")


async def test_messages_split_anywhere_are_rejoined():
    body = (said(b"\x01\x02\x03") + said(b"\x04\x05\x06").rstrip("\n")).encode()
    pieces = Pieces([body[i : i + 7] for i in range(0, len(body), 7)])
    voice = voice_answering(lambda request: httpx.Response(200, stream=pieces))
    chunks = await collect(voice.stream(line()))
    assert b"".join(chunk.pcm for chunk in chunks) == b"\x01\x02\x03\x04\x05\x06"
    assert all(len(chunk.pcm) % 2 == 0 for chunk in chunks)
    assert chunks[-1].last


async def test_wav_headers_never_reach_the_listener():
    chunks = await collect(voice_saying(said(wav(b"\x01\x02")) * 2).stream(line()))
    assert b"".join(chunk.pcm for chunk in chunks) == b"\x01\x02\x01\x02"


async def test_cancel_stops_a_stalled_reply_and_hangs_up():
    pieces = Pieces([said(b"\0\0").encode()], then_hang=True)
    voice = voice_answering(lambda request: httpx.Response(200, stream=pieces))
    stream = voice.stream(line())
    assert (await anext(stream)).pcm
    waiting = asyncio.create_task(collect(stream))
    await asyncio.sleep(0)
    await voice.cancel(1)
    assert await asyncio.wait_for(waiting, 1) == []
    for _ in range(10):
        await asyncio.sleep(0)
    assert pieces.closed


@pytest.mark.parametrize(
    ("status", "words"), [(401, "INWORLD_API_KEY"), (429, "too many"), (503, "503")]
)
async def test_service_failure_raises_voice_error_without_key(status, words):
    with pytest.raises(VoiceError, match=words) as caught:
        await collect(voice_saying(f"bad key {KEY}", status).stream(line()))
    assert KEY not in str(caught.value)


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
async def test_connection_failure_raises_voice_error_without_key(error):
    def answer(request):
        raise error(f"failed with {KEY}")

    with pytest.raises(VoiceError) as caught:
        await collect(voice_answering(answer).stream(line()))
    assert KEY not in str(caught.value)


async def test_failure_after_sound_has_started_is_reported():
    body = said(b"\0\0") + json.dumps({"error": {"code": 5, "message": f"No {KEY}"}}) + "\n"
    stream = voice_saying(body).stream(line())
    assert (await anext(stream)).pcm
    with pytest.raises(VoiceError, match="code 5") as caught:
        await anext(stream)
    assert KEY not in str(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        "<html>",
        "[]\n",
        '{"result": 3}\n',
        '{"result": {"audioContent": 3}}\n',
        '{"result": {"audioContent": "*"}}\n',
    ],
)
async def test_unreadable_reply_is_a_voice_error(body):
    with pytest.raises(VoiceError, match="could not be read"):
        await collect(voice_saying(body).stream(line()))


@pytest.mark.parametrize("key", ["", "  ", "two words", "line\nbreak", "café"])
def test_unusable_key_is_refused_without_repeating_it(key):
    with pytest.raises(VoiceError, match="INWORLD_API_KEY") as caught:
        InworldVoice(key, httpx.AsyncClient())
    assert not key.strip() or key not in str(caught.value)
