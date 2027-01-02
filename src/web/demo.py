"""Try the page alone, with an invented game and tones in place of voices.

    python -m src.web.demo --port 8123

It takes about a minute and a half and shows every kind of message, including failures.
No keys and no network are used.
"""

import argparse
import asyncio
import math
from array import array
from collections.abc import Iterator
from contextlib import suppress
from itertools import count

from src.clock import ScaledClock
from src.ports import Clock
from src.types import (
    AudioChunk,
    Excitement,
    GameInfo,
    Line,
    LineState,
    Priority,
    Scoreboard,
    Status,
    Team,
)
from src.web.app import create_app, serve
from src.web.hub import Hub

HERONS = Team(9001, "Harbor City", "Herons", "HCH")
COMETS = Team(9002, "Mesa Ridge", "Comets", "MRC")
GAMES = (
    GameInfo(1, HERONS, COMETS, {}, "live", "arrival"),
    GameInfo(2, COMETS, HERONS, {}, "final", "wallclock"),
)
VOICES = {"play_by_play": (220, 24000), "colour": (330, 22050)}  # pitch, sample rate
CHUNK_SECONDS = 0.1
WORDS_A_SECOND = 2.7


class Demo:
    def __init__(self, hub: Hub, clock: Clock):
        self._hub = hub
        self._clock = clock
        self._ids = count(1)
        self._running: asyncio.Task | None = None

    async def list_games(self) -> tuple[GameInfo, ...]:
        return GAMES

    async def start(self, _game_id: int) -> None:
        self._running = asyncio.create_task(self._play())

    async def stop(self) -> None:
        if self._running:
            self._running.cancel()
            with suppress(asyncio.CancelledError):
                await self._running
            self._running = None

    async def _play(self) -> None:
        send, wait = self._hub.send, self._clock.sleep
        await self._say(
            "Good evening from Harbor City, where the Herons host the Comets.",
            speaker="colour",
            priority=Priority.FILLER,
            source="template",
            play_keys=(),
            excitement=0.15,
        )
        await send(Scoreboard(98, 97, 4, 285.0, confirmed=False))
        await self._say("Velmont pulls up from the wing, and it drops.", 41, excitement=0.4)
        await send(Scoreboard(100, 97, 4, 262.0, confirmed=True))
        await self._say(
            "The Herons have scored the last seven points of this quarter, and the Comets "
            "have not had a basket in more than two minutes.",
            speaker="colour",
            priority=Priority.FILLER,
            play_keys=(),
            fact_ids=("run-herons-7", "drought-comets"),
            excitement=0.25,
            cut_after=2.0,
        )
        await self._say(
            "Larkspur throws it down! What a dunk for the Comets!",
            44,
            priority=Priority.BIG,
            excitement=0.92,
        )
        await send(Scoreboard(100, 99, 4, 240.0, confirmed=True))

        await send(Status("feed", False, "No answer from the play feed. Trying again."))
        await wait(4)
        await send(Status("feed", True, "Plays are arriving again."))
        dropped = self._line("Substitution for the Herons.", 45, priority=Priority.MINOR)
        await send(dropped)
        await send(LineState(dropped.id, "queued"))
        await send(LineState(dropped.id, "dropped"))
        await self._say(
            "Moments ago, Castellane tied it up with a free throw.",
            46,
            source="recap",
            check="Not needed: code wrote this line from the play.",
            excitement=0.5,
        )
        await send(Scoreboard(100, 100, 4, None, confirmed=True))

        await send(Status("writer", False, "The writer is slow, so ready-made lines are used."))
        await self._say(
            "Foul on Pemberwick.",
            47,
            source="template",
            check="The written line named the wrong player, so a ready-made one was used.",
            excitement=0.2,
        )
        await send(Status("writer", True, "Lines are being written again."))
        await self._say(
            "A correction: that foul was on Quillfeather, not Pemberwick.",
            47,
            source="correction",
            excitement=0.2,
        )
        await send(Status("voice", False, "The voice service stopped. Reconnecting."))
        await wait(4)
        await send(Status("voice", True, "The announcers are back."))
        await self._say(
            "Ashgrove at the buzzer. It is good! The Herons lead!",
            51,
            priority=Priority.BIG,
            excitement=1.0,
        )
        await send(Scoreboard(102, 100, 4, 0.8, confirmed=True))
        await self._say("And that is the final whistle.", 52, source="template", excitement=0.6)
        self._running = None
        self._hub.finish()

    def _line(
        self,
        text: str,
        play: int | None = None,
        *,
        speaker="play_by_play",
        priority=Priority.NORMAL,
        source="model",
        fact_ids=(),
        play_keys: tuple[int, ...] | None = None,
        check="Passed: every name and number matches the play.",
    ) -> Line:
        now = self._clock.now()
        keys = (play,) if play_keys is None else play_keys
        return Line(
            next(self._ids),
            speaker,
            text,
            priority,
            keys,
            now,
            now + 5,
            source,
            fact_ids,
            check,
            play_texts=tuple(f"Invented play {key}" for key in keys),
            facts=fact_ids,
        )

    async def _say(self, *args, excitement: float, cut_after: float | None = None, **kwargs):
        """Do what the scheduler does: send a line, its sound, and wait for it to be heard."""
        line = self._line(*args, **kwargs)
        send = self._hub.send
        await send(line)
        await send(LineState(line.id, "queued"))
        await self._clock.sleep(0.3)
        await send(LineState(line.id, "speaking"))
        began = self._clock.now()

        seconds = round(len(line.text.split()) / WORDS_A_SECOND, 1)
        pitch, rate = VOICES[line.speaker]
        chunks = list(tone(seconds, pitch * (1 + excitement), rate))
        for number, pcm in enumerate(chunks, 1):
            await send(AudioChunk(line.id, pcm, rate, last=number == len(chunks)))
            await self._clock.sleep(CHUNK_SECONDS / 4)  # real voices also run ahead
        await send(Excitement(line.id, excitement))

        until = seconds if cut_after is None else cut_after
        while self._heard(line.id, began) < until and self._clock.now() - began < seconds + 2:
            await self._clock.sleep(0.1)
        await send(LineState(line.id, "done" if cut_after is None else "cut"))
        if cut_after is None:
            await self._clock.sleep(0.8)

    def _heard(self, line_id: int, began: float) -> float:
        position = self._hub.position(line_id)
        return self._clock.now() - began if position is None else position


def tone(seconds: float, pitch: float, rate: int) -> Iterator[bytes]:
    """A steady tone in short pieces. Any gap between pieces would be easy to hear."""
    total = round(seconds * rate)
    fade = rate // 50
    size = round(CHUNK_SECONDS * rate)
    for start in range(0, total, size):
        samples = array("h")
        for i in range(start, min(start + size, total)):
            loudness = 5000 * min(1, i / fade, (total - i) / fade)
            samples.append(round(loudness * math.sin(2 * math.pi * pitch * i / rate)))
        yield samples.tobytes()


async def main(port: int) -> None:
    hub = Hub()
    demo = Demo(hub, ScaledClock())
    print(f"Open http://127.0.0.1:{port} (Ctrl+C to stop)")
    try:
        await serve(create_app(hub, demo.list_games, demo.start, demo.stop), port)
    finally:
        await demo.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Try the page with an invented game.")
    parser.add_argument("--port", type=int, default=8123)
    with suppress(KeyboardInterrupt):
        asyncio.run(main(parser.parse_args().port))
