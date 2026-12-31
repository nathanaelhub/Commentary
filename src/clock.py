"""One source of time for every part, so a game can run fast or be tested exactly."""

import asyncio
import heapq
import itertools
import time


class ScaledClock:
    """Real time, optionally sped up. `start` sets the time it shows at first."""

    def __init__(self, rate: float = 1.0, start: float | None = None):
        if rate <= 0:
            raise ValueError("rate must be above 0")
        self._rate = rate
        self._start = time.time() if start is None else start
        self._began = time.monotonic()

    def now(self) -> float:
        return self._start + (time.monotonic() - self._began) * self._rate

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds / self._rate)


class ManualClock:
    """Time that moves only when a test says so."""

    # Passes of the event loop given to waiting tasks before time moves on. Work that
    # hops through more queues than this in one instant would see time move too early.
    SETTLE_PASSES = 50

    def __init__(self, start: float = 0.0):
        self._now = start
        self._sleepers: list[tuple[float, int, asyncio.Future[None]]] = []
        self._ticket = itertools.count()

    def now(self) -> float:
        return self._now

    async def sleep(self, seconds: float) -> None:
        if seconds <= 0:
            await asyncio.sleep(0)
            return
        waiting = asyncio.get_running_loop().create_future()
        heapq.heappush(self._sleepers, (self._now + seconds, next(self._ticket), waiting))
        await waiting

    async def run_for(self, seconds: float) -> None:
        """Move time forward, waking each sleeper at its own moment."""
        end = self._now + seconds
        await self._settle()
        while self._sleepers and self._sleepers[0][0] <= end:
            wake_at, _, waiting = heapq.heappop(self._sleepers)
            if waiting.done():  # cancelled
                continue
            self._now = wake_at
            waiting.set_result(None)
            await self._settle()
        self._now = end

    async def _settle(self) -> None:
        for _ in range(self.SETTLE_PASSES):
            await asyncio.sleep(0)
