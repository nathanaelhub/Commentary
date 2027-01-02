import itertools
from dataclasses import replace

import pytest

from src.booth.beats import play_beat
from src.booth.brief import SLOT, Brief, Draft
from src.booth.check import check
from src.booth.director import Director
from src.booth.templates import RECAPS, TEMPLATES, Phrasebook, sentences
from src.types import Priority
from tests.booth.helpers import INFO, basket, batch, dunk, listed, new, play
from tests.booth.test_check import (
    ASSISTED_DUNK,
    BEHIND,
    BLOCK,
    FOUL,
    FREE_THROW,
    LEAD_THREE,
    MISS,
    REBOUND,
    STEAL,
    SWAP,
    TIMEOUT,
    situation,
)

RARER = (
    play("Dario Velmont misses three point jumper", "Jump Shot"),
    play("Dario Velmont misses layup", "Layup Shot"),
    play("Dario Velmont offensive rebound", "Offensive Rebound"),
    play("Dario Velmont bad pass", "Bad Pass Turnover"),
    basket(3, 0, 3, "Dario Velmont makes three point jumper (Tobin Ashgrove assists)"),
    basket(2, 0, text="Dario Velmont makes jumper (Tobin Ashgrove assists)", type="Jump Shot"),
)
NOBODY = {"player_ids": (99,)}
PLAYS = {
    "dunk": ASSISTED_DUNK,
    "three": LEAD_THREE,
    "layup": basket(2, 0, text="Dario Velmont makes layup (Tobin Ashgrove assists)"),
    "jumper": basket(2, 0, text="Dario Velmont makes 15-foot jumper", type="Jump Shot"),
    "basket": basket(2, 0, text="Dario Velmont makes shot", type="Shot"),
    "free_throw": FREE_THROW,
    "miss": MISS,
    "missed_free_throw": play("Dario Velmont misses free throw 1 of 2", "Free Throw - 1 of 2"),
    "block": BLOCK,
    "turnover": STEAL,
    "travel": play("Dario Velmont traveling", "Traveling"),
    "foul": FOUL,
    "rebound": REBOUND,
    "substitution": SWAP,
    "timeout": TIMEOUT,
    "period_end": play("End of the 1st Quarter", "End Period", team_id=None, player_ids=()),
    "nobody dunks": dunk(2, 0, text="Lio Farrant makes dunk", **NOBODY),
    "nobody hits a three": basket(3, 0, 3, "Lio Farrant makes three point jumper", **NOBODY),
    "nobody lays it in": basket(2, 0, text="Lio Farrant makes layup", **NOBODY),
    "nobody hits a jumper": basket(2, 0, text="Lio Farrant makes jumper", type="Jump", **NOBODY),
    "nobody scores": basket(2, 0, text="Lio Farrant makes shot", type="Shot", **NOBODY),
    "nobody at the line": basket(1, 0, 1, "Lio Farrant makes free throw 1 of 1", **NOBODY),
    "nobody misses": play("Lio Farrant misses jumper", "Jump Shot", **NOBODY),
    "nobody misses at the line": play("Lio Farrant misses free throw", "Free Throw", **NOBODY),
    "nobody blocks": play("Lio Farrant blocks Dario Velmont's layup", "Layup Shot"),
    "nobody blocks nobody": play("Lio Farrant blocks Al Foo's layup", "Layup Shot", **NOBODY),
    "nobody travels": play("Lio Farrant traveling", "Traveling", **NOBODY),
    "nobody fouls": play("Lio Farrant personal foul", "Personal Foul", **NOBODY),
    "nobody rebounds": play("Lio Farrant defensive rebound", "Defensive Rebound", **NOBODY),
    "nobody comes in": play("Lio Farrant enters the game for Dario Velmont", "Substitution"),
    "nobody swaps": play("Lio Farrant enters the game for Al Foo", "Substitution", **NOBODY),
    "nobody's timeout": play("Official timeout", "Official Timeout", team_id=None, player_ids=()),
}


@pytest.mark.parametrize("name", PLAYS)
@pytest.mark.parametrize("confirmed", [True, False])
def test_every_kind_of_play_has_several_templates_that_pass(name, confirmed):
    earlier = [BEHIND] if name == "three" else []
    brief, state = situation(PLAYS[name], *earlier, confirmed=confirmed)
    book = Phrasebook()
    lines = [book.compose(brief, state, now=float(i)) for i in range(3)]
    assert all(lines), lines
    assert len({line.text for line in lines}) == 3


def test_every_template_can_be_used():
    """A template no play can pass with is dead weight, and hides a mistake."""
    dead = set()
    for kind, templates in TEMPLATES.items():
        if kind.startswith("fact") or kind in ("scene", "game_end"):
            continue
        situations = [situation(p, *e) for p in PLAYS.values() for e in ([], [BEHIND])]
        situations += [situation(replace(p, clock=0.5)) for p in PLAYS.values()]
        situations.append(
            situation(play("End of the 2nd Quarter", "End Period", period=2, team_id=None))
        )
        situations += [situation(p) for p in RARER]
        for template in templates:
            uses = set(SLOT.findall(template))
            fits = [
                check(Draft((template,)), b, s).ok
                for b, s in situations
                if b.beats[0].kind == kind and uses <= b.beats[0].slots.keys()
            ]
            if not any(fits):
                dead.add(template)
    assert not dead


@pytest.mark.parametrize("kind", [k for k in RECAPS if k != "game_end"])
def test_recaps_are_in_the_past_tense_and_pass(kind):
    for name in [n for n in PLAYS if situation(PLAYS[n])[0].beats[0].kind == kind]:
        _, state = situation(PLAYS[name])
        line = Phrasebook().recap([1], state, now=0.0, happened_at=0.0)
        assert line.text.startswith("Moments ago"), name


def test_a_missed_final_whistle_is_recapped():
    end = play("End of Game", "End Game", period=4, clock=0.0, home_score=2, order=2)
    _, state = situation(end, dunk(2, 0))
    line = Phrasebook().recap([2], state, now=0.0, happened_at=0.0)
    assert line.text == "Moments ago, the Herons won it, Herons 2, Comets 0."


def test_two_recaps_become_one_line():
    _, state = situation(dunk(4, 0, text="Tobin Ashgrove makes dunk", clock=280.0), dunk(2, 0))
    line = Phrasebook().recap([2, 1], state, now=0.0, happened_at=0.0)
    assert line.text.index("Velmont") < line.text.index("Ashgrove")
    assert line.text.count("Moments ago") == 1


def test_no_sentence_repeats_within_five_minutes():
    brief, state = situation(ASSISTED_DUNK)
    book = Phrasebook()
    said = [book.compose(brief, state, now=0.0).text for _ in range(5)]
    parts = list(itertools.chain.from_iterable(map(sentences, said)))
    assert len(parts) == len(set(parts))
    assert book.repeats(said[0], now=299.0)
    assert not book.repeats(said[0], now=301.0)


def test_a_small_play_is_dropped_rather_than_repeated_but_a_big_one_is_not():
    for priority, always in ((Priority.MINOR, False), (Priority.BIG, True)):
        brief, state = situation(REBOUND)
        brief = Brief(brief.beats, priority, "play_by_play", 0.0, 3.0)
        book = Phrasebook()
        lines = [book.compose(brief, state, now=0.0) for _ in range(80)]
        assert (lines[-1] is not None) is always


def test_facts_and_scene_and_final_have_templates():
    director = Director(INFO)
    plays = [basket(2 * i, 0, clock=600.0 - 20 * i, order=i) for i in range(1, 9)]
    events = [new(i, p) for i, p in enumerate(plays, 1)]
    (scene,) = director.next(listed(director.state, batch(*events, snapshot=True)))
    book = Phrasebook()
    assert "Herons 16, Comets 0" in book.compose(scene, director.state, now=0.0).text
    while brief := director.filler(now=0.0):
        assert book.compose(brief, director.state, now=0.0), brief.facts
    end = play("End of Game", "End Game", period=4, clock=0.0, home_score=16, order=99)
    (final,) = director.next(listed(director.state, batch(new(99, end))))
    assert "Herons" in book.compose(final, director.state, now=0.0).text


def test_block_by_a_stranger_names_the_right_team():
    _, state = situation(PLAYS["nobody blocks"])
    assert play_beat(state, 1).slots["team"] == "Comets"
