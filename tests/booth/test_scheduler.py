import asyncio

import pytest

from src.booth.scheduler import Scheduler
from src.clock import ManualClock
from src.types import AudioChunk, Line, LineState, Priority, Status
from tests.booth.helpers import RATE, FakeSink, FakeVoice, seconds

BIG, NORMAL, MINOR, FILLER = Priority.BIG, Priority.NORMAL, Priority.MINOR, Priority.FILLER
TEN_WORDS = "so here is a line that has exactly ten words"  # 3.7 seconds
LONG = f"{TEN_WORDS} {TEN_WORDS}"


def line(number, priority, text=TEN_WORDS, at=0.0, lasts=8.0):
    expires = None if lasts is None else at + lasts
    return Line(
        number, "play_by_play", text, priority, (number,), at, expires, "template", (), "ok"
    )


class Stage:
    """A scheduler running on its own, with lines added at set times."""

    def __init__(self, **voice):
        self.clock = ManualClock()
        self.sink = FakeSink(self.clock)
        self.voice = FakeVoice(self.clock, **voice)
        self.scheduler = Scheduler(self.voice, self.sink, self.clock)

    async def play(self, *timed_lines, length=30.0):
        task = asyncio.create_task(self.scheduler.run())
        now = self.clock.now()
        for at, item in timed_lines:
            await self.clock.run_for(at - now)
            now = at
            await self.scheduler.add(item)
        await self.clock.run_for(length - now)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    def started(self):
        return [(round(at, 2), item.id) for at, item in self.sink.aired()]


async def test_one_line_at_a_time_most_important_first():
    stage = Stage()
    await stage.play(
        (0, line(1, NORMAL)), (0.1, line(2, MINOR)), (0.2, line(3, NORMAL)), length=20.0
    )
    order = [number for _, number in stage.started()]
    assert order == [1, 3, 2]
    assert stage.sink.states(1) == ["queued", "speaking", "done"]


@pytest.mark.parametrize("weaker", [FILLER, MINOR])
async def test_big_play_cuts_filler(weaker):
    stage = Stage()
    await stage.play((0, line(1, weaker)), (1.0, line(2, BIG, at=1.0)))
    assert stage.started() == [(0.0, 1), (1.0, 2)]
    assert stage.voice.cancelled == [1]
    assert stage.sink.states(1) == ["queued", "speaking", "cut"]


async def test_cut_is_sent_before_the_next_line_starts():
    stage = Stage()
    await stage.play((0, line(1, FILLER)), (1.0, line(2, BIG, at=1.0)))
    log = [item for _, item in stage.sink.log]
    cut = log.index(LineState(1, "cut"))
    assert cut < log.index(LineState(2, "speaking"))
    assert not [i for i in log[cut:] if isinstance(i, AudioChunk) and i.line_id == 1]


async def test_big_play_waits_when_normal_has_under_0_7s_left():
    stage = Stage()
    await stage.play((0, line(1, NORMAL)), (3.1, line(2, BIG, at=3.1)))
    assert stage.sink.states(1)[-1] == "done"
    assert stage.started()[1] == (pytest.approx(seconds(TEN_WORDS), abs=0.05), 2)


async def test_big_play_cuts_normal_with_more_left():
    stage = Stage()
    await stage.play((0, line(1, NORMAL)), (2.0, line(2, BIG, at=2.0)))
    assert stage.started()[1] == (2.0, 2)


async def test_big_play_never_cut():
    stage = Stage()
    await stage.play((0, line(1, BIG)), (0.5, line(2, BIG, at=0.5)))
    assert stage.sink.states(1)[-1] == "done"
    assert stage.voice.cancelled == []


async def test_a_line_past_its_time_is_dropped():
    stage = Stage()
    await stage.play((0, line(1, BIG, LONG)), (1.0, line(2, NORMAL, at=1.0, lasts=5.0)))
    assert stage.sink.states(2) == ["queued", "dropped"]


async def test_the_listeners_position_decides_when_a_line_ends():
    """The browser is a second behind, so the next line waits for it."""
    stage = Stage()
    stage.sink.positions[1] = lambda: max(0.0, stage.clock.now() - 1.0)
    await stage.play((0, line(1, NORMAL)), (0.1, line(2, NORMAL, at=0.1)))
    assert stage.started()[1][0] == pytest.approx(seconds(TEN_WORDS) + 1.0, abs=0.1)


async def test_the_listeners_position_decides_whether_to_cut():
    stage = Stage()
    stage.sink.positions[1] = lambda: max(0.0, stage.clock.now() - 1.0)
    await stage.play((0, line(1, NORMAL)), (3.1, line(2, BIG, at=3.1)))
    assert stage.sink.states(1)[-1] == "cut"


async def test_a_listener_who_stops_reporting_does_not_stall_the_show():
    stage = Stage()
    stage.sink.positions[1] = 0.4
    await stage.play((0, line(1, NORMAL)), (0.1, line(2, NORMAL, lasts=None)))
    assert [n for _, n in stage.started()] == [1, 2]


async def test_voice_failure_is_told_and_so_is_recovery():
    stage = Stage()
    stage.voice.broken = True
    task = asyncio.create_task(stage.scheduler.run())
    await stage.scheduler.add(line(1, NORMAL))
    await stage.clock.run_for(4)
    stage.voice.broken = False
    await stage.scheduler.add(line(2, NORMAL, at=4.0))
    await stage.clock.run_for(10)
    told = stage.sink.of(Status)
    assert [(s.part, s.ok) for s in told] == [("voice", False), ("voice", True)]
    assert "secret" not in told[0].message
    assert stage.sink.states(1)[-1] == "dropped"
    assert stage.sink.states(2)[-1] == "done"
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_a_voice_that_never_answers_does_not_hang_the_show():
    stage = Stage(delay=1000.0)
    await stage.play((0, line(1, NORMAL)), length=20.0)
    assert [s.ok for s in stage.sink.of(Status)] == [False]


async def test_slow_first_sound_is_not_counted_as_played():
    stage = Stage(delay=1.0)
    await stage.play((0, line(1, NORMAL)), (0.1, line(2, NORMAL, lasts=None)))
    assert stage.started()[1][0] == pytest.approx(1.0 + seconds(TEN_WORDS), abs=0.05)


async def test_run_ends_once_told_to_finish_and_everything_is_said():
    stage = Stage()
    task = asyncio.create_task(stage.scheduler.run())
    await stage.scheduler.add(line(1, NORMAL))
    await stage.clock.run_for(0.5)
    stage.scheduler.finish()
    await stage.clock.run_for(0.5)
    assert not task.done()
    await stage.clock.run_for(5)
    assert task.done() and stage.sink.states(1)[-1] == "done"


def test_rate_is_small_so_tests_stay_fast():
    assert RATE <= 1000
