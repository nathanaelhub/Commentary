"""Awkward things a feed can do, from its raw polls to what is said aloud.

Each of these once put something wrong on air.
"""

from datetime import UTC, datetime

import pytest

from src.booth.booth import Booth
from src.booth.plays import kind_of
from src.clock import ManualClock
from src.feed.reader import PollReader
from src.feed.recording import Poll
from src.types import Scoreboard
from tests.booth.helpers import INFO, PLAYERS, FakeSink, FakeVoice, NoWriter, play, run

V, A, L, E = "Dario Velmont", "Tobin Ashgrove", "Kofi Larkspur", "Elias Thornbury"
START = 1768447800.0


def raw(order, text, type, home, away, clock, points=0, team=1, period=1, wall=None):
    moment = datetime.fromtimestamp(START + (order * 10 if wall is None else wall), UTC)
    return {
        "order": order,
        "type": type,
        "text": text,
        "period": period,
        "clock": clock,
        "home_score": home,
        "away_score": away,
        "scoring_play": points > 0,
        "score_value": points or None,
        "team": {"id": team},
        "participants": [p.id for p in PLAYERS.values() if f"{p.first} {p.last}" in text],
        "wallclock": moment.isoformat(),
    }


def opening(period=1, home=0, away=0):
    """Comets by one, 5-4, on top of any earlier score."""
    shots = [
        (f"{V} makes jumper", "Jump Shot", 2, 0, "11:40", 2, 1),
        (f"{L} makes jumper", "Jump Shot", 2, 2, "11:20", 2, 2),
        (f"{V} makes layup", "Layup", 4, 2, "11:00", 2, 1),
        (f"{L} makes three point jumper", "Jump Shot", 4, 5, "10:40", 3, 2),
    ]
    return [
        raw(i, text, type, home + h, away + a, clock, points, team, period)
        for i, (text, type, h, a, clock, points, team) in enumerate(shots, 1)
    ]


class PolledFeed:
    """Sends (time, raw plays or None) through the app's own reader."""

    def __init__(self, clock, polls):
        self._clock, self._polls = clock, polls

    async def info(self):
        return INFO

    async def batches(self):
        reader = PollReader(INFO.home.id)
        for at, plays in self._polls:
            await self._clock.sleep(at - self._clock.now())
            for item in reader.read(Poll(self._clock.now(), plays)):
                yield item
        await self._clock.sleep(30)


async def call(polls, voice=None):
    clock = ManualClock()
    sink = FakeSink(clock)
    feed = PolledFeed(clock, polls)
    await run(clock, Booth(feed, NoWriter(), (voice or FakeVoice)(clock), sink, clock), 300)
    return sink


async def test_a_play_arriving_as_a_basket_is_overturned_keeps_the_right_score():
    first = opening()
    basket = raw(5, f"{A} makes layup", "Layup", 6, 5, "10:20", 2)
    timeout = raw(6, "Comets Full timeout", "Full Timeout", 6, 5, "10:18", team=2)
    sub = f"{V} enters the game for {A}"
    fixed = [
        *first,
        raw(5, "Comets Full timeout", "Full Timeout", 4, 5, "10:18", team=2, wall=60),
        raw(6, sub, "Substitution", 4, 5, "10:18", wall=70),
    ]
    sink = await call(
        [
            (0, first),
            (12, [*first, basket]),
            (20, [*first, basket, timeout]),
            (30, fixed),
            (32, fixed),
        ]
    )
    assert (sink.of(Scoreboard)[-1].home, sink.of(Scoreboard)[-1].away) == (4, 5)
    assert any("correction" in text and "Comets 5, Herons 4" in text for text in sink.said())
    assert "Herons 2" not in " ".join(sink.said())


async def test_time_put_back_on_the_clock_does_not_hide_the_new_score():
    first = opening(period=4, home=90, away=90)
    miss = raw(5, f"{A} misses jumper", "Jump Shot", 94, 95, "10.2", period=4)
    shot = raw(6, f"{V} makes jumper", "Jump Shot", 96, 95, "12.0", 2, period=4)
    sink = await call([(0, first), (12, [*first, miss]), (20, [*first, miss, shot])])
    assert (sink.of(Scoreboard)[-1].home, sink.of(Scoreboard)[-1].away) == (96, 95)
    after = [line.text for at, line in sink.aired() if at >= 20]
    assert "Herons 96, Comets 95" in after[0]
    assert not any("Comets 95, Herons 94" in text for text in after)


async def test_nothing_is_said_about_the_score_while_the_feed_is_down():
    first = opening()
    sink = await call([(0, first), (10, None), (70, first)])
    started = [at for at, _ in sink.aired()]
    assert not [at for at in started if 10 <= at < 70]
    assert [at for at in started if at >= 70], "filler should return with the feed"


async def test_a_relabelled_and_renumbered_basket_is_called_once():
    first = opening()
    basket = raw(5, f"{A} makes jumper", "Jump Shot", 6, 5, "10:20", 2)
    extra = raw(5, f"{L} personal foul", "Personal Foul", 4, 5, "10:30", team=2, wall=45)
    layup = raw(6, f"{A} makes layup", "Layup", 6, 5, "10:20", 2, wall=50)
    both = [*first, extra, layup]
    sink = await call([(0, first), (12, [*first, basket]), (20, both), (22, both)])
    assert len([t for t in sink.said() if "Ashgrove" in t]) == 1
    assert not any("orrection" in t for t in sink.said())


async def test_a_backlog_of_big_plays_is_not_one_endless_line():
    first = opening()
    backlog = list(first)
    for i in range(10):
        home = i % 2 == 0
        h, a = 4 + 2 * (i // 2 + 1), 5 + 2 * ((i + 1) // 2)
        text = f"{V if home else L} makes running dunk"
        clock = f"{9 - i // 2}:{10 if i % 2 else 40}"
        backlog.append(raw(5 + i, text, "Dunk Shot", h, a, clock, 2, 1 if home else 2))
    sink = await call([(0, first), (10, None), (100, backlog)])
    spoken = [line for _, line in sink.aired() if line.play_keys]
    assert len(spoken[-1].play_keys) == 3
    assert max(spoken[-1].play_keys) == 14


@pytest.mark.parametrize("wps", (2.7, 3.5))
@pytest.mark.parametrize("gap", (0.5, 1.0, 2.0, 2.3, 3.0))
async def test_scores_never_run_backwards(wps, gap):
    first = opening()
    plays = [
        raw(5, f"{E} makes layup", "Layup", 4, 7, "10:20", 2, 2),
        raw(6, f"{L} makes free throw 1 of 1", "Free Throw", 4, 8, "10:20", 1, 2),
        raw(7, f"{V} makes running dunk", "Dunk Shot", 6, 8, "10:10", 2),
    ]

    class Brisk(FakeVoice):
        async def stream(self, line):
            async for chunk in super().stream(line):
                yield type(chunk)(
                    line.id, chunk.pcm, int(chunk.sample_rate * wps / 2.7), chunk.last
                )

    polls = [(0, first)] + [(20 + gap * i, first + plays[: i + 1]) for i in range(3)]
    sink = await call(polls, Brisk)
    called = [max(i.play_keys) for _, i in sink.aired() if i.play_keys and i.source != "recap"]
    assert called == sorted(called)


@pytest.mark.parametrize(
    ("type", "kind"),
    (
        ("Kicked Ball Violation", "unknown"),
        ("Delay of Game Violation", "unknown"),
        ("Shot Clock Violation", "turnover"),
        ("Traveling", "turnover"),
    ),
)
def test_only_violations_that_lose_the_ball_are_turnovers(type, kind):
    assert kind_of(play(f"{L} {type.lower()}", type)) == kind


def test_reversed_sides_are_put_right_in_every_play():
    swapped = [
        r | {"home_score": r["away_score"], "away_score": r["home_score"]} for r in opening()
    ]
    reader, plays = PollReader(INFO.home.id), ()
    for count in range(1, 5):
        for item in reader.read(Poll(float(count), swapped[:count])):
            plays = item.plays
    assert [(p.home_score, p.away_score) for _, p in plays] == [(2, 0), (2, 2), (4, 2), (4, 5)]
