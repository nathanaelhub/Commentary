"""The feed stays open for minutes after the final, in case of late edits."""

from dataclasses import replace

from src.booth.booth import Booth
from src.clock import ManualClock
from tests.booth.helpers import (
    INFO,
    VELMONT,
    FakeSink,
    FakeVoice,
    NoWriter,
    ScriptedFeed,
    batch,
    dunk,
    invented_game,
    invented_info,
    new,
    run,
)


async def test_no_filler_after_the_final():
    items, truth = invented_game()
    clock = ManualClock(truth[0][0])
    sink = FakeSink(clock)
    feed = ScriptedFeed(clock, items, invented_info(), stay_open=300)
    await run(clock, Booth(feed, NoWriter(), FakeVoice(clock), sink, clock), 1500)
    said = sink.said()
    final = next(i for i, text in enumerate(said) if "final" in text.lower())
    assert said[final + 1 :] == []


async def test_names_from_a_late_lineup_are_used():
    clock = ManualClock(0.0)
    sink = FakeSink(clock)
    feed = ScriptedFeed(clock, [batch(new(1, dunk(2, 0)))], replace(INFO, players={}))
    start = feed.info

    async def info():
        try:
            return await start()
        finally:
            feed._info = replace(INFO, players={VELMONT.id: VELMONT})

    feed.info = info
    await run(clock, Booth(feed, NoWriter(), FakeVoice(clock), sink, clock), 30)
    assert "Velmont" in sink.said()[0]
