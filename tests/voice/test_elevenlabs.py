import asyncio
import base64
import json
import logging
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

import pytest
from websockets.asyncio.server import serve

from src.types import Priority
from src.voice.elevenlabs import ElevenLabsVoice
from src.voice.errors import VoiceError
from tests.voice.helpers import collect, line, wav

KEY = "sk_secret123"


def said(pcm):
    return json.dumps({"audio": base64.b64encode(pcm).decode()})


FINAL = json.dumps({"is_final": True})


@asynccontextmanager
async def service(*replies, then_hang=False, refuse=None):
    """A local stand-in. Yields the voice, and what the stand-in saw."""
    seen = {"messages": [], "left": asyncio.Event()}

    async def answer(socket):
        seen["path"] = socket.request.path
        seen["key"] = socket.request.headers.get("xi-api-key")
        async for message in socket:
            seen["messages"].append(json.loads(message))
            if seen["messages"][-1].get("close_socket"):
                break
        for reply in replies:
            await socket.send(reply)
        if then_hang:
            await socket.wait_closed()
            seen["left"].set()

    def gate(connection, request):
        return connection.respond(refuse, f"bad key {KEY}") if refuse else None

    async with serve(answer, "127.0.0.1", 0, process_request=gate) as server:
        port = server.sockets[0].getsockname()[1]
        yield ElevenLabsVoice(KEY, url=f"ws://127.0.0.1:{port}/v1/ttd"), seen


async def test_conversation_follows_the_documented_shape():
    async with service(said(b"\0\0"), FINAL) as (voice, seen):
        await collect(voice.stream(line("Good.", speaker="colour", priority=Priority.BIG)))
    query = parse_qs(urlsplit(seen["path"]).query)
    assert query == {"model_id": ["eleven_v4_turbo"], "output_format": ["pcm_24000"]}
    assert seen["key"] == KEY
    hello, words, goodbye = seen["messages"]
    assert len(hello["voices"]) == 1
    (spoken,) = words["inputs"]
    assert spoken["voice_id"] == hello["voices"][0]
    assert spoken["text"].startswith("[") and spoken["text"].endswith("] Good.")
    assert goodbye == {"close_socket": True}
    assert KEY not in json.dumps(seen["messages"])


def test_real_address_is_the_documented_one():
    from src.voice import elevenlabs

    assert elevenlabs.URL == "wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input"


async def test_announcers_have_different_voices():
    async with service(said(b"\0\0"), FINAL) as (voice, seen):
        await collect(voice.stream(line(speaker="colour")))
        await collect(voice.stream(line(speaker="play_by_play")))
    first, second = (m["voices"] for m in seen["messages"] if "voices" in m)
    assert first != second


async def test_odd_pieces_and_headers_become_clean_samples():
    async with service(
        said(wav(b"\x01\x02")),
        said(b"\x03"),
        json.dumps({"is_final_audio_for_turn": True}),
        json.dumps({"audio": None}),
        said(b"\x04\x05\x06"),
        FINAL,
    ) as (voice, _):
        chunks = await collect(voice.stream(line()))
    assert b"".join(chunk.pcm for chunk in chunks) == b"\x01\x02\x03\x04\x05\x06"
    assert all(len(chunk.pcm) % 2 == 0 for chunk in chunks)
    assert chunks[-1].last


async def test_cancel_stops_a_stalled_reply_and_hangs_up():
    async with service(said(b"\0\0"), then_hang=True) as (voice, seen):
        stream = voice.stream(line())
        assert (await anext(stream)).pcm
        waiting = asyncio.create_task(collect(stream))
        await asyncio.sleep(0)
        await voice.cancel(1)
        assert await asyncio.wait_for(waiting, 0.5) == []
        await asyncio.wait_for(seen["left"].wait(), 1)


@pytest.mark.parametrize(
    ("status", "words"), [(401, "ELEVENLABS_API_KEY"), (429, "too many"), (503, "503")]
)
async def test_service_failure_raises_voice_error_without_key(status, words):
    async with service(refuse=status) as (voice, _):
        with pytest.raises(VoiceError, match=words) as caught:
            await collect(voice.stream(line()))
    assert KEY not in str(caught.value)


async def test_error_message_names_the_reason_but_not_the_key():
    reply = {"error": "quota_exceeded", "message": f"Key {KEY} is out", "code": 1008}
    async with service(said(b"\0\0"), json.dumps(reply)) as (voice, _):
        stream = voice.stream(line())
        assert (await anext(stream)).pcm
        with pytest.raises(VoiceError, match="quota exceeded") as caught:
            await anext(stream)
    assert KEY not in str(caught.value)


async def test_a_reason_that_is_not_a_plain_word_is_left_out():
    async with service(json.dumps({"error": f"no {KEY}"})) as (voice, _):
        with pytest.raises(VoiceError) as caught:
            await collect(voice.stream(line()))
    assert KEY not in str(caught.value)


async def test_hanging_up_early_is_a_failure():
    async with service(said(b"\0\0")) as (voice, _):
        with pytest.raises(VoiceError, match="before the line was finished"):
            await collect(voice.stream(line()))


@pytest.mark.parametrize("reply", ["<html>", "[]", '{"audio": 3}', '{"audio": "*"}'])
async def test_unreadable_reply_is_a_voice_error(reply):
    async with service(reply, FINAL) as (voice, _):
        with pytest.raises(VoiceError, match="could not be read"):
            await collect(voice.stream(line()))


async def test_nobody_answering_is_a_voice_error():
    voice = ElevenLabsVoice(KEY, url="ws://127.0.0.1:1/")
    with pytest.raises(VoiceError, match="could not be reached") as caught:
        await collect(voice.stream(line()))
    assert KEY not in str(caught.value)


async def test_key_is_not_logged_even_when_everything_is(caplog):
    caplog.set_level(logging.DEBUG)
    logging.getLogger("websockets").setLevel(logging.DEBUG)
    try:
        async with service(said(b"\0\0"), FINAL) as (voice, _):
            caplog.clear()
            await collect(voice.stream(line()))
    finally:
        logging.getLogger("websockets").setLevel(logging.NOTSET)
    ours = [r.getMessage() for r in caplog.records if r.name != "websockets.server"]
    assert not any(KEY in message for message in ours)
