"""Record the same ten lines in each voice, so the owner can pick by ear without names.

    uv run python -m scripts.voice_test

Sound goes to a new folder in recordings/voice-test/, with a key file to open after picking.
"""

import asyncio
import json
import os
import random
import wave
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path
from string import ascii_uppercase
from time import perf_counter

import httpx
from dotenv import load_dotenv

from src.ports import Voice
from src.types import Line, Priority
from src.voice import elevenlabs, inworld
from src.voice.elevenlabs import ElevenLabsVoice
from src.voice.errors import VoiceError
from src.voice.inworld import InworldVoice
from src.voice.qwen import QwenVoice

ROOT = Path(__file__).resolve().parents[1]
KEY_FILE = "OPEN-AFTER-PICKING.json"
LINE_LIMIT_SECONDS = 60.0

# Invented teams and players, with calm and frantic moments.
SCRIPT = [
    ("play_by_play", Priority.NORMAL, "Velmont brings it across half court, Herons down three."),
    ("colour", Priority.FILLER, "Harbor City has scored on four straight trips now."),
    ("play_by_play", Priority.NORMAL, "Ashgrove pulls up from fifteen feet, and it drops."),
    ("play_by_play", Priority.MINOR, "Vandermoor misses the three. Halloway has the rebound."),
    ("colour", Priority.NORMAL, "That is the third foul on Castellane, and it is a costly one."),
    ("play_by_play", Priority.BIG, "Quillfeather! Throws it down with two hands! Herons lead!"),
    ("colour", Priority.NORMAL, "Brightwater has eleven points in this fourth quarter alone."),
    ("play_by_play", Priority.NORMAL, "Timeout, Mesa Ridge. Fifty-three point four to play."),
    ("play_by_play", Priority.BIG, "Larkspur for three, at the horn! He got it! Comets by one!"),
    ("colour", Priority.FILLER, "What a finish. Nobody in this building is sitting down."),
]
LINES = tuple(
    Line(
        id=number,
        speaker=speaker,
        text=text,
        priority=priority,
        play_keys=(),
        arrived_at=0.0,
        expires_at=None,
        source="template",
        fact_ids=(),
        check="",
    )
    for number, (speaker, priority, text) in enumerate(SCRIPT, 1)
)


@dataclass(frozen=True)
class Result:
    label: str
    number: int
    first_sound: float = 0.0  # seconds, as is everything below
    total: float = 0.0
    length: float = 0.0
    problem: str = ""

    @property
    def failed(self) -> bool:
        return bool(self.problem)


async def find_voices(
    keys: Mapping[str, str], http: httpx.AsyncClient
) -> tuple[dict[str, Voice], list[str]]:
    """The voices that can run here, and why any others cannot."""
    voices: dict[str, Voice] = {}
    skipped = []
    hosted = {
        "Inworld TTS-2": (inworld.KEY_NAME, lambda key: InworldVoice(key, http)),
        "ElevenLabs v4 Turbo": (elevenlabs.KEY_NAME, ElevenLabsVoice),
    }
    for name, (key_name, build) in hosted.items():
        try:
            voices[name] = build(keys.get(key_name, ""))
        except VoiceError as error:
            skipped.append(f"Skipping {name}: {error}")
    name = "Qwen3-TTS 1.7B (local)"
    if find_spec("mlx_audio") is None:
        skipped.append(f"Skipping {name}: mlx-audio is not installed.")
        return voices, skipped
    try:
        local = QwenVoice()
        # Loaded first, so its loading time is not mistaken for a slow first line.
        await local.prepare()
        voices[name] = local
    except VoiceError as error:
        skipped.append(f"Skipping {name}: {error}")
    return voices, skipped


async def run(
    voices: Mapping[str, Voice], folder: Path, shuffle: random.Random | None = None
) -> list[Result]:
    """Record every line in every voice, under a letter dealt at random."""
    names = list(voices)
    (shuffle or random.Random()).shuffle(names)
    key = {
        label: {"voice": name, "problems": {}}
        for label, name in zip(ascii_uppercase, names, strict=False)
    }
    _write_key(folder, key)  # before any sound, so an interrupted test can still be read
    results = []
    for label, entry in key.items():
        for line in LINES:
            result = await _record(voices[entry["voice"]], line, label, folder)
            results.append(result)
            if result.failed:
                entry["problems"][result.number] = result.problem
        _write_key(folder, key)
    return results


def _write_key(folder: Path, key: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / KEY_FILE).write_text(json.dumps(key, indent=2) + "\n")


async def _record(voice: Voice, line: Line, label: str, folder: Path) -> Result:
    try:
        async with asyncio.timeout(LINE_LIMIT_SECONDS):
            return await _save(voice, line, label, folder)
    except TimeoutError:
        problem = f"Gave up after {LINE_LIMIT_SECONDS:g} seconds."
    except VoiceError as error:
        problem = str(error)
    except Exception as error:
        # One bad line must not end the test. Its text could hold a key, so only the kind.
        problem = f"Unexpected {type(error).__name__}."
    return Result(label, line.id, problem=problem)


async def _save(voice: Voice, line: Line, label: str, folder: Path) -> Result:
    sound = b""
    rate = 0
    first_sound = 0.0
    began = perf_counter()
    async for chunk in voice.stream(line):
        if chunk.pcm and not sound:
            first_sound = perf_counter() - began
        sound += chunk.pcm
        rate = chunk.sample_rate
    total = perf_counter() - began
    with wave.open(str(folder / f"{label}-{line.id:02d}.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(sound)
    return Result(label, line.id, first_sound, total, len(sound) / 2 / rate)


def table(results: list[Result]) -> str:
    rows = ["voice  line  first sound   total  length of speech"]
    for result in results:
        start = f"{result.label:>5}  {result.number:>4}"
        if result.failed:
            rows.append(f"{start}  failed (reason in {KEY_FILE})")
        else:
            rows.append(
                f"{start}  {result.first_sound:>9.2f} s  {result.total:>4.1f} s  "
                f"{result.length:>14.1f} s"
            )
    return "\n".join(rows)


async def _main() -> None:
    async with httpx.AsyncClient() as http:
        voices, skipped = await find_voices(os.environ, http)
        for message in skipped:
            print(message)
        if not voices:
            print("No voice can run yet. Add a key to .env, then try again.")
            return
        folder = ROOT / "recordings" / "voice-test" / f"{datetime.now():%Y-%m-%d-%H%M%S}"
        print(f"Recording {len(LINES)} lines in {len(voices)} voice(s)...\n")
        print(table(await run(voices, folder)))
        print(f"\nListen in {folder}\nOpen {KEY_FILE} only after picking.")


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    asyncio.run(_main())
