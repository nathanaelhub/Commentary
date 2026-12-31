from src.booth.state import GameState
from tests.booth.helpers import INFO, basket, batch, changed, new, play, removed

THREE = "Dario Velmont makes three point jumper"


def loaded(*plays, confirmed=True):
    state = GameState(INFO)
    state.apply(batch(*(new(i, p) for i, p in enumerate(plays, 1)), confirmed=confirmed))
    return state


def three_plays():
    return (
        basket(2, 0, clock=300.0),
        play("Dario Velmont defensive rebound", clock=290.0, home_score=2, order=2),
        basket(2, 3, 3, THREE, clock=280.0, order=3, team_id=2),
    )


def test_a_score_correction_reaches_every_later_play():
    first, second, third = three_plays()
    state = loaded(first, second, third)
    state.apply(batch(changed(1, basket(3, 0, 3, THREE), first)))
    assert [state.score_of(k) for k in (1, 2, 3)] == [(3, 0), (3, 0), (3, 3)]


def test_a_correction_the_later_plays_already_had_is_not_added_twice():
    first, second, third = three_plays()
    state = loaded(basket(1, 0, clock=300.0), second, third)
    state.apply(batch(changed(1, first, basket(1, 0))))
    assert state.score == (2, 3)


def test_removing_a_basket_takes_its_points_off_later_plays():
    first, second, third = three_plays()
    state = loaded(first, second, third)
    state.apply(batch(removed(1, first)))
    assert state.score == (0, 3)


def test_removal_and_score_change_together_count_once():
    first, second, third = three_plays()
    state = loaded(first, second, third)
    fixed = play("Dario Velmont defensive rebound", clock=290.0, home_score=0, order=1)
    state.apply(batch(removed(1, first), changed(2, fixed, second)))
    assert state.score == (0, 3)


def test_removal_after_the_scores_were_already_fixed_counts_once():
    first, second, third = three_plays()
    state = loaded(first, second, third)
    fixed = play("Dario Velmont defensive rebound", clock=290.0, home_score=0, order=1)
    state.apply(batch(changed(2, fixed, second)))
    state.apply(batch(removed(1, first)))
    assert state.score == (0, 3)


def test_a_late_play_does_not_become_the_current_score():
    first, second, third = three_plays()
    state = loaded(first, third)
    state.apply(batch(new(9, second)))
    assert state.score == (2, 3)
    assert state.latest_key == 2


def test_a_play_with_no_clock_is_placed_by_when_it_happened():
    a = basket(2, 0, clock=30.0, wallclock=100.0)
    b = play("Dario Velmont offensive rebound", clock=None, home_score=2, wallclock=110.0)
    c = basket(4, 0, clock=20.0, wallclock=120.0)
    state = loaded(a, c)
    state.apply(batch(new(9, b)))
    assert state.score == (4, 0)


def test_a_score_that_does_not_add_up_is_not_trusted():
    state = loaded(basket(2, 0), basket(2, 0, clock=280.0), basket(4, 0, clock=270.0))
    assert [state.adds_up(k) for k in (1, 2, 3)] == [True, False, True]


def test_points_on_the_wrong_side_are_not_trusted():
    state = loaded(basket(2, 0), basket(2, 2, clock=280.0, team_id=1))
    assert not state.adds_up(2)
