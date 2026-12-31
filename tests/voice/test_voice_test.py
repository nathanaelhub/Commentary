import json
import random
import wave

import httpx

from scripts import voice_test
from scripts.voice_test import KEY_FILE, LINES, find_voices, run, table
from src.clock import ScaledClock
from src.types import AudioChunk
from src.voice.errors import VoiceError
from src.voice.fake import FakeVoice
from src.voice.streaming import StreamingVoice


class Tone(StreamingVoice):
    def __init__(self, fail_on=None):
        super().__init__(sample_rate=24000)
        self.fail_on = fail_on
        self.heard = []

    async def _pcm(self, line):
        self.heard.append(line)
        yield b"\x01\x02" * 2400
        if line.id == self.fail_on:
            raise VoiceError("Inworld and ElevenLabs are both named here")


def test_ten_lines_for_two_announcers():
    assert len(LINES) == 10
    assert {line.speaker for line in LINES} == {"play_by_play", "colour"}
    assert len({line.text for line in LINES}) == 10


async def test_every_voice_says_the_same_lines(tmp_path):
    voices = {"Inworld": Tone(), "ElevenLabs": Tone()}
    results = await run(voices, tmp_path, random.Random(1))
    assert voices["Inworld"].heard == voices["ElevenLabs"].heard == list(LINES)
    assert len(results) == 20
    assert len(list(tmp_path.glob("*.wav"))) == 20
    with wave.open(str(tmp_path / "A-01.wav")) as saved:
        assert (saved.getnchannels(), saved.getsampwidth(), saved.getframerate()) == (1, 2, 24000)
        assert saved.getnframes() == 2400


async def test_names_are_only_in_the_key_file(tmp_path):
    results = await run({"Inworld": Tone(fail_on=2), "ElevenLabs": Tone()}, tmp_path)
    shown = table(results) + " ".join(p.name for p in tmp_path.iterdir())
    assert "Inworld" not in shown and "ElevenLabs" not in shown
    key = json.loads((tmp_path / KEY_FILE).read_text())
    assert {entry["voice"] for entry in key.values()} == {"Inworld", "ElevenLabs"}
    assert set(key) == {"A", "B"}


async def test_letters_are_dealt_differently_each_time(tmp_path):
    first = set()
    for seed in range(8):
        folder = tmp_path / str(seed)
        await run({"one": Tone(), "two": Tone()}, folder, random.Random(seed))
        first.add(json.loads((folder / KEY_FILE).read_text())["A"]["voice"])
    assert first == {"one", "two"}


async def test_one_failure_does_not_stop_the_rest(tmp_path):
    results = await run({"Inworld": Tone(fail_on=3)}, tmp_path)
    assert [result.number for result in results if result.failed] == [3]
    assert not (tmp_path / "A-03.wav").exists()
    assert (tmp_path / "A-10.wav").exists()
    assert "failed" in table(results)
    key = json.loads((tmp_path / KEY_FILE).read_text())
    assert key["A"]["problems"] == {"3": "Inworld and ElevenLabs are both named here"}


async def test_a_bug_in_one_voice_does_not_stop_the_other(tmp_path):
    class Buggy:
        def stream(self, line):
            raise RuntimeError("holds a secret")

        async def cancel(self, line_id): ...

    results = await run({"one": Buggy(), "two": Tone()}, tmp_path)
    assert sum(result.failed for result in results) == 10
    assert "secret" not in (tmp_path / KEY_FILE).read_text()


async def test_a_stalled_voice_is_given_up_on(tmp_path, monkeypatch):
    monkeypatch.setattr(voice_test, "LINE_LIMIT_SECONDS", 0.01)
    results = await run({"slow": FakeVoice(ScaledClock(rate=1.0))}, tmp_path)
    assert all(result.failed for result in results)


async def test_empty_chunks_do_not_count_as_first_sound(tmp_path, monkeypatch):
    now = iter(float(n) for n in range(1000))
    monkeypatch.setattr(voice_test, "perf_counter", lambda: next(now))

    class LateSound:
        async def stream(self, line):
            yield AudioChunk(line.id, b"", 24000, last=False)
            yield AudioChunk(line.id, b"\0\0", 24000, last=False)
            yield AudioChunk(line.id, b"", 24000, last=True)

        async def cancel(self, line_id): ...

    (first, *_) = await run({"late": LateSound()}, tmp_path)
    assert (first.first_sound, first.total) == (1.0, 2.0)


async def test_missing_keys_and_packages_are_skipped_with_a_reason(monkeypatch):
    monkeypatch.setattr(voice_test, "find_spec", lambda name: None)
    async with httpx.AsyncClient() as http:
        voices, skipped = await find_voices({}, http)
        assert voices == {}
        assert len(skipped) == 3
        for reason in ("INWORLD_API_KEY", "ELEVENLABS_API_KEY", "mlx-audio"):
            assert any(reason in message for message in skipped)
        voices, skipped = await find_voices({"INWORLD_API_KEY": "abc"}, http)
        assert len(voices) == 1 and len(skipped) == 2


async def test_local_voice_that_will_not_load_is_skipped(monkeypatch):
    class WillNotLoad:
        async def prepare(self):
            raise VoiceError("The local voice could not be loaded (OSError).")

    monkeypatch.setattr(voice_test, "find_spec", lambda name: object())
    monkeypatch.setattr(voice_test, "QwenVoice", WillNotLoad)
    async with httpx.AsyncClient() as http:
        voices, skipped = await find_voices({}, http)
    assert voices == {}
    assert any("could not be loaded" in message for message in skipped)
