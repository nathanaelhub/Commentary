import dataclasses
import inspect

import pytest

from src import types
from src.types import Play, Priority

PLAY = Play(
    order=1,
    type="Dunk",
    text="Ana Reyes makes dunk",
    period=4,
    clock=53.4,
    home_score=90,
    away_score=88,
    scoring=True,
    points=2,
    team_id=1,
    player_ids=(7,),
    wallclock=None,
)


def test_types_are_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        PLAY.home_score = 99
    shared = [c for _, c in inspect.getmembers(types, dataclasses.is_dataclass)]
    assert len(shared) == 12
    assert all(c.__dataclass_params__.frozen for c in shared)


def test_priorities_compare_in_order():
    assert Priority.FILLER < Priority.MINOR < Priority.NORMAL < Priority.BIG
