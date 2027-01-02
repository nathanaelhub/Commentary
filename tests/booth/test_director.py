from dataclasses import replace

import pytest

from src.booth.beats import clock_words
from src.booth.booth import Booth
from src.booth.check import out_of_date
from src.booth.director import Director
from src.booth.plays import classify
from src.booth.state import GameState
from src.clock import ManualClock
from src.types import Batch, Priority
from tests.booth.helpers import (
    INFO,
    FakeSink,
    FakeVoice,
    NoWriter,
    ScriptedFeed,
    basket,
    batch,
    changed,
    dunk,
    invented_game,
    invented_info,
    listed,
    new,
    play,
    removed,
    run,
)

BIG, NORMAL, MINOR, FILLER = Priority.BIG, Priority.NORMAL, Priority.MINOR, Priority.FILLER
THREE = "Dario Velmont makes three point jumper"


def priority(what, *earlier, confirmed=True):
    state = GameState(INFO)
    events = [new(i, p) for i, p in enumerate([*earlier, what], 1)]
    state.apply(listed(state, batch(*events, confirmed=confirmed)))
    return classify(events[-1], state)


@pytest.mark.parametrize(
    ("expected", "what"),
    [
        (BIG, dunk(2, 0)),
        (BIG, basket(2, 0, clock=0.4)),
        (NORMAL, basket(2, 0)),
        (NORMAL, basket(1, 0, 1, "Dario Velmont makes free throw 1 of 2", clock=0.5)),
        (NORMAL, play("Dario Velmont traveling", "Traveling")),
        (NORMAL, play("Dario Velmont personal foul", "Personal Foul")),
        (NORMAL, play("Dario Velmont blocks Kofi Larkspur's layup", "Layup Shot")),
        (NORMAL, play("End of the 1st Quarter", "End Period", team_id=None)),
        (MINOR, play("Dario Velmont misses dunk", "Dunk Shot")),
        (MINOR, play("Dario Velmont defensive rebound", "Defensive Rebound")),
        (MINOR, play("Herons Full timeout", "Full Timeout")),
        (MINOR, play("Something nobody expected", "Mystery")),
    ],
)
def test_priorities(expected, what):
    assert priority(what) == expected


def test_lead_change_is_big_but_a_first_basket_is_not():
    behind = basket(0, 2, team_id=2, text="Kofi Larkspur makes layup")
    assert priority(basket(3, 2, 3, THREE, clock=280.0), behind) == BIG
    assert priority(basket(2, 2, clock=280.0), behind) == NORMAL
    assert priority(basket(2, 0)) == NORMAL


def test_breaking_a_tie_is_big_only_late_or_if_the_lead_changes_hands():
    tied = (basket(2, 0), basket(2, 2, clock=290.0, team_id=2, text="Kofi Larkspur makes layup"))
    assert priority(basket(4, 2, clock=280.0), *tied) == NORMAL
    late = [replace(p, period=4) for p in tied]
    assert priority(basket(4, 2, clock=23.0, period=4), *late) == BIG
    assert priority(basket(2, 4, clock=280.0, team_id=2, text="Kofi Larkspur makes layup"), *tied)
    other = basket(2, 4, clock=280.0, team_id=2, text="Kofi Larkspur makes layup")
    assert priority(other, *tied) == BIG


def test_no_lead_change_is_claimed_while_the_score_is_unconfirmed():
    behind = basket(0, 2, team_id=2)
    assert priority(basket(3, 2, 3, THREE, clock=280.0), behind, confirmed=False) == NORMAL


def test_one_line_per_batch_naming_every_big_play():
    director = Director(INFO)
    events = [
        new(1, play("Dario Velmont misses layup", "Layup Shot", order=1, clock=300.0)),
        new(2, dunk(2, 0, order=2, clock=290.0)),
        new(3, play("Tobin Ashgrove personal foul", "Personal Foul", order=3, clock=280.0)),
        new(4, dunk(4, 0, text="Tobin Ashgrove makes dunk", order=4, clock=270.0)),
    ]
    (brief,) = director.next(listed(director.state, batch(*events, at=100.0)))
    assert brief.play_keys == (2, 4)
    assert (brief.priority, brief.expires_at) == (BIG, 108.0)


def test_without_a_big_play_the_last_basket_leads():
    director = Director(INFO)
    events = [
        new(1, basket(2, 0, order=1, clock=300.0)),
        new(2, play("Tobin Ashgrove personal foul", "Personal Foul", order=2, clock=280.0)),
        new(3, play("Dario Velmont defensive rebound", "Defensive Rebound", order=3, clock=270.0)),
    ]
    (brief,) = director.next(listed(director.state, batch(*events, at=100.0)))
    assert (brief.play_keys, brief.expires_at) == ((1,), 105.0)


def test_joining_sets_the_scene_and_calls_nothing():
    director = Director(INFO)
    (brief,) = director.next(listed(director.state, batch(new(1, dunk(2, 0)), snapshot=True)))
    assert brief.play_keys == ()
    assert [b.kind for b in brief.beats] == ["scene"]


def test_an_unknown_play_is_met_with_silence():
    assert (
        Director(INFO).next(
            listed(GameState(INFO), batch(new(1, play("Something odd", "Mystery"))))
        )
        == []
    )


def test_a_score_fix_never_calls_an_old_play_again():
    director = Director(INFO)
    first = basket(2, 0)
    director.next(listed(director.state, batch(new(1, first))))
    assert director.next(listed(director.state, batch(changed(1, basket(1, 0, 2), first)))) == []
    assert director.next(listed(director.state, batch(removed(1, first)))) == []


def test_a_miss_that_becomes_a_dunk_is_called():
    director = Director(INFO)
    miss = play("Dario Velmont misses dunk", "Dunk Shot")
    director.next(listed(director.state, batch(new(1, miss))))
    (brief,) = director.next(listed(director.state, batch(changed(1, dunk(2, 0), miss), at=9.0)))
    assert (brief.play_keys, brief.priority, brief.expires_at) == ((1,), BIG, 17.0)


def test_game_winner_only_after_final():
    director = Director(INFO)
    level = basket(100, 100, team_id=2, period=4, clock=20.0, order=1)
    shot = basket(103, 100, 3, THREE, period=4, clock=0.4, order=2)
    (called,) = director.next(listed(director.state, batch(new(1, level), new(2, shot))))
    assert not called.beats[-1].claims & {"final", "game_winner"}
    end = play(
        "End of Game", "End Game", period=4, clock=0.0, home_score=103, away_score=100, order=3,
        team_id=None,
    )  # fmt: skip
    (final,) = director.next(listed(director.state, batch(new(3, end))))
    beat = final.beats[-1]
    assert {"final", "game_winner"} <= beat.claims
    assert (beat.slots["winner"], beat.slots["hero"]) == ("Herons", "Velmont")


def test_filler_moves_on_to_a_fresh_fact():
    director = Director(INFO)
    plays = [basket(2 * i, 0, clock=600.0 - 20 * i, order=i) for i in range(1, 5)]
    director.next(listed(director.state, batch(*(new(i, p) for i, p in enumerate(plays, 1)))))
    seen = []
    while brief := director.filler(now=10.0):
        assert (brief.priority, brief.speaker) == (FILLER, "colour")
        seen.append(brief.facts[0].id)
    assert len(seen) == len(set(seen)) >= 3


def test_no_filler_while_the_score_is_unconfirmed():
    director = Director(INFO)
    director.next(listed(director.state, batch(new(1, basket(20, 0)), confirmed=False)))
    assert director.filler(now=10.0) is None


@pytest.mark.parametrize(
    ("seconds", "words"),
    [
        (0.4, "less than a second"),
        (1.0, "1 second"),
        (53.4, "53 seconds"),
        (60.0, "1 minute"),
        (185.0, "3 minutes 5 seconds"),
    ],
)
def test_clock_is_put_into_words(seconds, words):
    assert clock_words(seconds) == words


async def test_joining_a_finished_game_gives_the_result():
    final = play("End of Game", "End Game", order=2, period=4, clock=0.0, team_id=None)
    final = replace(final, home_score=100, away_score=98)
    sink = FakeSink(clock := ManualClock(0.0))
    feed = ScriptedFeed(clock, [batch(new(1, final), snapshot=True)])
    await run(clock, Booth(feed, NoWriter(), FakeVoice(clock), sink, clock), 30)
    assert "The Herons beat the Comets" in sink.said()[0]


def test_a_rebuilt_brief_is_never_out_of_date():
    """The booth rebuilds a brief until it is up to date, so it would otherwise hang."""
    items, _ = invented_game()
    director, briefs = Director(invented_info()), []
    for item in items:
        if isinstance(item, Batch):
            briefs += director.next(item)
            for rebuilt in filter(None, map(director.rebrief, briefs)):
                assert out_of_date(rebuilt, director.state) is None
    assert len(briefs) > 20
