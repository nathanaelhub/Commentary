"""Stands between the booth and the page: measures excitement and keeps a record."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path

from src.ports import Clock, Feed, Sink
from src.types import (
    AudioChunk,
    Batch,
    Excitement,
    GameInfo,
    Line,
    LineState,
    Outgoing,
    Priority,
    Status,
)
from src.voice.excitement import Baseline, measure

CALM_SECONDS = 8.0  # of ordinary lines, to learn how an announcer usually sounds


class SessionLog:
    """One JSON object a line: what the feed said, and what was said about it. No sound."""

    def __init__(self, path: Path, clock: Clock):
        self._path, self._clock = path, clock
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, kind: str, data: dict) -> None:
        entry = {"at": round(self._clock.now(), 3), "kind": kind, **data}
        with self._path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")


class LoggedFeed:
    """A feed that notes everything it passes on, spoken about or not."""

    def __init__(self, feed: Feed, log: SessionLog):
        self._feed, self._log = feed, log

    async def info(self) -> GameInfo:
        return await self._feed.info()

    async def batches(self) -> AsyncIterator[Batch | Status]:
        async for item in self._feed.batches():
            if isinstance(item, Batch):
                self._log.write("feed", asdict(item))
            yield item


class Monitor:
    """The booth's `Sink`. Passes everything to the page, unless `sound` is off."""

    def __init__(self, page: Sink, log: SessionLog, sound: bool = True):
        self._page, self._log, self._sound = page, log, sound
        self._lines: dict[int, Line] = {}
        self._heard: dict[int, bytearray] = {}
        self._calm: dict[str, bytearray] = {}
        self._baselines: dict[str, Baseline] = {}
        self._measuring: set[asyncio.Task] = set()

    def position(self, line_id: int) -> float | None:
        return self._page.position(line_id) if self._sound else None

    async def send(self, item: Outgoing) -> None:
        if isinstance(item, AudioChunk):
            if self._sound:
                await self._page.send(item)
                self._listen(item)
            return
        self._log.write(type(item).__name__.lower(), asdict(item))
        if isinstance(item, Line):
            self._lines[item.id] = item
        elif isinstance(item, LineState) and item.state in ("done", "cut", "dropped"):
            self._lines.pop(item.line_id, None)
            self._heard.pop(item.line_id, None)
        await self._page.send(item)

    def close(self) -> None:
        for task in self._measuring:
            task.cancel()

    def _listen(self, chunk: AudioChunk) -> None:
        line = self._lines.get(chunk.line_id)
        if line is None:
            return
        self._heard.setdefault(line.id, bytearray()).extend(chunk.pcm)
        if chunk.last:
            pcm = bytes(self._heard.pop(line.id))
            task = asyncio.create_task(self._measure(line, pcm, chunk.sample_rate))
            self._measuring.add(task)
            task.add_done_callback(self._measuring.discard)

    async def _measure(self, line: Line, pcm: bytes, rate: int) -> None:
        """Each voice is compared with its own ordinary lines, so the first few go unmeasured."""
        baseline = self._baselines.get(line.speaker)
        if baseline is None:
            if line.priority == Priority.BIG:
                return
            calm = self._calm.setdefault(line.speaker, bytearray())
            calm.extend(pcm)
            if len(calm) / 2 / rate < CALM_SECONDS:
                return
            sample = bytes(calm)
            calm.clear()
            try:
                baseline = await asyncio.to_thread(Baseline.from_calm, sample, rate)
            except ValueError:  # a silent voice
                return
            self._baselines[line.speaker] = baseline
        value = await asyncio.to_thread(measure, pcm, rate, baseline)
        await self.send(Excitement(line.id, value))
