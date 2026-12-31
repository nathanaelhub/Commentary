import asyncio
import time

import pytest

from src.clock import ManualClock, ScaledClock


async def test_scaled_clock_runs_ten_times_faster():
    clock = ScaledClock(rate=10, start=1000.0)
    began = time.monotonic()
    await clock.sleep(1.0)
    real_seconds = time.monotonic() - began
    assert 0.09 <= real_seconds < 0.5
    assert clock.now() == pytest.approx(1000.0 + real_seconds * 10, abs=0.2)


def test_scaled_clock_defaults_to_the_real_time():
    assert ScaledClock().now() == pytest.approx(time.time(), abs=0.1)


@pytest.mark.parametrize("rate", [0, -1])
def test_scaled_clock_refuses_a_rate_that_stops_time(rate):
    with pytest.raises(ValueError):
        ScaledClock(rate=rate)


async def test_manual_clock_wakes_sleepers_in_time_order():
    clock = ManualClock(start=100.0)
    woken = []

    async def sleeper(name, seconds):
        await clock.sleep(seconds)
        woken.append((name, clock.now()))

    tasks = [asyncio.create_task(sleeper(n, s)) for n, s in [("late", 3), ("early", 1), ("mid", 2)]]
    await clock.run_for(2.5)
    assert woken == [("early", 101.0), ("mid", 102.0)]
    assert clock.now() == 102.5
    await clock.run_for(1)
    assert woken[-1] == ("late", 103.0)
    await asyncio.gather(*tasks)


async def test_manual_clock_runs_sleepers_added_while_running():
    clock = ManualClock(start=0.0)
    ticks = []

    async def ticker():
        while True:
            await clock.sleep(1)
            ticks.append(clock.now())

    task = asyncio.create_task(ticker())
    await clock.run_for(5)
    assert ticks == [1.0, 2.0, 3.0, 4.0, 5.0]
    task.cancel()


async def test_manual_clock_ignores_a_cancelled_sleeper():
    clock = ManualClock(start=0.0)
    task = asyncio.create_task(clock.sleep(1))
    await clock.run_for(0)
    task.cancel()
    await clock.run_for(2)
    assert task.cancelled()
    assert clock.now() == 2.0


async def test_manual_clock_lets_work_pass_through_queues_before_time_moves():
    clock = ManualClock(start=0.0)
    first, second = asyncio.Queue(), asyncio.Queue()
    seen = []

    async def relay():
        while True:
            await second.put(await first.get())

    async def reader():
        while True:
            await second.get()
            seen.append(clock.now())

    async def source():
        for _ in range(3):
            await clock.sleep(1)
            await first.put("play")

    tasks = [asyncio.create_task(c()) for c in (relay, reader, source)]
    await clock.run_for(10)
    assert seen == [1.0, 2.0, 3.0]
    for task in tasks:
        task.cancel()
