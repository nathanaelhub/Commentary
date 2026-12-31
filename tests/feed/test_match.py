import pytest

from src.feed.match import PollFilter, compare
from src.feed.parse import parse_play
from tests.feed.helpers import raw_play


def plays(*raws):
    return [parse_play(r) for r in raws]


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("4:45", 285.0), ("53.4", 53.4), ("0.0", 0.0), ("12:00", 720.0), (None, None)],
)
def test_clock_formats(text, seconds):
    assert parse_play(raw_play(1, clock=text)).clock == seconds


def test_empty_fields_are_accepted():
    play = parse_play(raw_play(1, team=None, participants=None, wallclock=None, score_value=None))
    assert (play.team_id, play.player_ids, play.wallclock, play.points) == (None, (), None, 0)


@pytest.mark.parametrize("change", [{"home_score": None}, {"clock": "soon"}, {"order": "x"}])
def test_unreadable_play_is_an_error_not_a_guess(change):
    with pytest.raises(ValueError):
        parse_play(raw_play(1) | change)


def test_renumbering_is_only_a_shift():
    late = raw_play(9, text="Late rebound", wallclock="2026-01-15T03:30:01.500Z", clock="11:58")
    before = plays(raw_play(1), raw_play(2), raw_play(3))
    after = plays(
        raw_play(1), late | {"order": 2}, raw_play(2) | {"order": 3}, raw_play(3) | {"order": 4}
    )
    diff = compare(before, after)
    assert [p.text for p in diff.new] == ["Late rebound"]
    assert (diff.removed, diff.edited) == ([], [])
    assert len(diff.shifted) == 2


def test_two_identical_free_throws_stay_separate():
    shot = {"type": "Free Throw", "clock": "2:00", "wallclock": None, "text": "makes free throw"}
    before = plays(raw_play(1, **shot))
    after = plays(raw_play(1, **shot), raw_play(2, **shot))
    diff = compare(before, after)
    assert [p.order for p in diff.new] == [2]
    assert diff.edited == []


def test_changed_scorer_is_an_edit():
    diff = compare(plays(raw_play(1)), plays(raw_play(1, participants=[102], text="Other man")))
    assert [(a.player_ids, b.player_ids) for a, b in diff.edited] == [((101,), (102,))]
    assert (diff.new, diff.removed) == ([], [])


def test_running_score_change_is_kept_apart_from_edits():
    before = plays(raw_play(1), raw_play(2))
    after = plays(raw_play(1, home_score=2), raw_play(2, home_score=2))
    diff = compare(before, after)
    assert diff.edited == []
    assert len(diff.rescored) == 2


def test_a_new_play_taking_a_removed_plays_number_is_not_an_edit():
    before = plays(raw_play(1), raw_play(2, text="Basket"))
    after = plays(
        raw_play(1), raw_play(2, text="Timeout", clock="9:00", wallclock="2026-01-15T03:33:00Z")
    )
    diff = compare(before, after)
    assert [p.text for p in diff.removed] == ["Basket"]
    assert [p.text for p in diff.new] == ["Timeout"]


def test_sudden_shrinking_is_distrusted_until_the_third_time():
    poll_filter = PollFilter()
    assert poll_filter.accept(20)
    assert not poll_filter.accept(0)
    assert poll_filter.accept(20)
    assert poll_filter.accept(15)  # five fewer is believable
    assert [poll_filter.accept(3) for _ in range(3)] == [False, False, True]
    assert poll_filter.accept(3)


def test_an_empty_list_before_the_game_is_fine():
    poll_filter = PollFilter()
    assert poll_filter.accept(0)
    assert poll_filter.accept(1)
    assert not poll_filter.accept(0)
