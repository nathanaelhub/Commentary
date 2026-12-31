from src.feed.differ import Differ
from src.feed.parse import parse_play
from tests.feed.helpers import raw_play


def plays(*raws):
    return [parse_play(r) for r in raws]


def told(events):
    return [(e.kind, e.key, e.play.text) for e in events]


BASKET = {"scoring_play": True, "score_value": 2}


def test_new_plays_get_lasting_keys_in_game_order():
    differ = Differ()
    assert told(differ.update(plays(raw_play(2), raw_play(1)))) == [
        ("new", 1, "Play 1"),
        ("new", 2, "Play 2"),
    ]
    assert differ.update(plays(raw_play(1), raw_play(2))) == []
    assert told(differ.update(plays(raw_play(1), raw_play(2), raw_play(3)))) == [
        ("new", 3, "Play 3")
    ]


def test_renumbering_gives_no_events():
    differ = Differ()
    differ.update(plays(raw_play(1), raw_play(2), raw_play(3)))
    late = raw_play(2, text="Late", clock="11:30", wallclock="2026-01-15T03:30:01.500Z")
    after = plays(raw_play(1), late, raw_play(2) | {"order": 3}, raw_play(3) | {"order": 4})
    assert told(differ.update(after)) == [("new", 4, "Late")]

    # The keys followed their plays, not their numbers.
    after = plays(
        raw_play(1), late, raw_play(2, text="Fixed") | {"order": 3}, raw_play(3) | {"order": 4}
    )
    assert told(differ.update(after)) == [("changed", 2, "Fixed")]


def test_two_identical_free_throws_stay_separate():
    shot = {"type": "Free Throw", "clock": "2:00", "wallclock": None, "text": "makes free throw"}
    differ = Differ()
    differ.update(plays(raw_play(1, **shot)))
    both = plays(raw_play(1, **shot), raw_play(2, **shot))
    assert told(differ.update(both)) == [("new", 2, "makes free throw")]
    assert differ.update(both) == []


def test_changed_scorer_carries_the_play_before_and_after():
    differ = Differ()
    differ.update(plays(raw_play(1)))
    [event] = differ.update(plays(raw_play(1, participants=[102], text="Other man")))
    assert (event.kind, event.key) == ("changed", 1)
    assert event.previous.player_ids == (101,)
    assert event.play.player_ids == (102,)


def test_scorer_changed_and_renumbered_at_once_is_still_one_change():
    differ = Differ()
    differ.update(plays(raw_play(1), raw_play(2)))
    late = raw_play(2, type="Rebound", text="Late", wallclock=None, clock="11:30")
    fixed = raw_play(2, participants=[102], text="Other man") | {"order": 3}
    events = differ.update(plays(raw_play(1), late, fixed))
    assert told(events) == [("changed", 2, "Other man"), ("new", 3, "Late")]


def test_early_score_correction_gives_one_event():
    differ = Differ()
    differ.update(plays(*(raw_play(n) for n in range(1, 30))))
    events = differ.update(
        plays(*(raw_play(n, home_score=1 if n > 3 else 0) for n in range(1, 30)))
    )
    assert told(events) == [("changed", 4, "Play 4")]
    assert (events[0].previous.home_score, events[0].play.home_score) == (0, 1)


def test_a_basket_revalued_does_not_also_report_the_later_scores():
    three = raw_play(2, home_score=3, scoring_play=True, score_value=3)
    differ = Differ()
    differ.update(plays(raw_play(1), three, raw_play(3, home_score=3)))
    two = raw_play(2, home_score=2, scoring_play=True, score_value=2)
    events = differ.update(plays(raw_play(1), two, raw_play(3, home_score=2)))
    assert told(events) == [("changed", 2, "Play 2")]


def test_overturned_basket_is_removed_after_two_polls():
    differ = Differ()
    differ.update(
        plays(raw_play(1), raw_play(2, home_score=2, **BASKET), raw_play(3, home_score=2))
    )
    after = plays(raw_play(1), raw_play(3) | {"order": 2})
    # Nothing yet, not even the lower score: the basket may be back in the next poll.
    assert differ.update(after) == []
    assert told(differ.update(after)) == [("removed", 2, "Play 2"), ("changed", 3, "Play 3")]
    assert differ.update(after) == []


def test_a_play_missing_from_one_poll_gives_no_events():
    everything = plays(raw_play(1), raw_play(2, home_score=2, **BASKET), raw_play(3, home_score=2))
    differ = Differ()
    differ.update(everything)
    without = plays(raw_play(1), raw_play(3) | {"order": 2})
    for _ in range(3):  # missing polls that are not in a row never add up
        assert differ.update(without) == []
        assert differ.update(everything) == []


def test_a_play_that_became_unreadable_is_not_removed():
    differ = Differ()
    differ.update(plays(raw_play(1), raw_play(2)))
    for _ in range(3):
        assert differ.update(plays(raw_play(1)), unreadable={2}) == []
    assert differ.update(plays(raw_play(1), raw_play(2))) == []
