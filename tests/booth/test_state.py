from src.booth.state import GameState
from tests.booth.helpers import INFO, basket, batch, listed, new

THREE = "Dario Velmont makes three point jumper"


def loaded(*plays, confirmed=True):
    state = GameState(INFO)
    state.apply(
        listed(state, batch(*(new(i, p) for i, p in enumerate(plays, 1)), confirmed=confirmed))
    )
    return state


def test_a_score_that_does_not_add_up_is_not_trusted():
    state = loaded(basket(2, 0), basket(2, 0, clock=280.0), basket(4, 0, clock=270.0))
    assert [state.adds_up(k) for k in (1, 2, 3)] == [True, False, True]


def test_points_on_the_wrong_side_are_not_trusted():
    state = loaded(basket(2, 0), basket(2, 2, clock=280.0, team_id=1))
    assert not state.adds_up(2)
