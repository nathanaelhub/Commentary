from dataclasses import replace

import pytest

from src.booth.people import cast, spoken_name
from src.types import Player
from tests.booth.helpers import ELIAS, INFO, LARKSPUR, MALIK, PLAYERS, VELMONT, basket, play


def names(what, info=INFO):
    return {role: person.id for role, person in cast(what, info).items()}


def test_scorer_and_assister_come_from_the_text_not_the_order_of_ids():
    what = basket(
        2, 0, text="Dario Velmont makes layup (Tobin Ashgrove assists)", player_ids=(12, 11)
    )
    assert names(what) == {"scorer": 11, "assister": 12}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Dario Velmont blocks Kofi Larkspur's layup", {"blocker": 11, "shooter": 22}),
        ("Dario Velmont bad pass (Kofi Larkspur steals)", {"loser": 11, "stealer": 22}),
        ("Dario Velmont traveling", {"loser": 11}),
        ("Tobin Ashgrove enters the game for Dario Velmont", {"player_in": 12, "player_out": 11}),
        ("Dario Velmont misses 18-foot jumper", {"shooter": 11}),
        ("Dario Velmont defensive rebound", {"rebounder": 11}),
        ("Dario Velmont shooting foul (Kofi Larkspur draws the foul)", {"fouler": 11}),
    ],
)
def test_roles_of_other_plays(text, expected):
    types = {"traveling": "Traveling", "rebound": "Defensive Rebound", "pass": "Bad Pass Turnover"}
    kind = next((t for word, t in types.items() if word in text), "Shooting Foul")
    kind = "Jump Shot" if "blocks" in text or "misses" in text else kind
    kind = "Substitution" if "enters" in text else kind
    assert names(play(text, kind)) == expected


def test_a_player_missing_from_the_roster_has_no_role():
    assert names(basket(0, 2, text="Lio Farrant makes layup", team_id=2, player_ids=(99,))) == {}
    swap = play("Lio Farrant enters the game for Kofi Larkspur", "Substitution", team_id=2)
    assert names(swap) == {"player_out": 22}


def test_a_known_name_inside_an_unknown_one_is_not_a_match():
    for text in ("Dario Velmont Jr. makes layup", "Dario Velmont-Reyes makes layup"):
        assert names(basket(2, 0, text=text)) == {}


def test_accents_and_suffixes_match():
    people = PLAYERS | {31: Player(31, "Luko", "Dončar", 1), 32: Player(32, "Ty", "Penn Jr.", 1)}
    info = replace(INFO, players=people)
    assert names(basket(2, 0, text="Luko Doncar makes layup", player_ids=(31,)), info) == {
        "scorer": 31
    }
    assert names(basket(2, 0, text="Ty Penn makes layup", player_ids=(32,)), info) == {"scorer": 32}


def test_a_scorer_the_feed_contradicts_is_not_named():
    wrong_team = basket(0, 2, team_id=2)
    not_listed = basket(2, 0, player_ids=(12,))
    assert names(wrong_team) == names(not_listed) == {}


def test_two_people_with_one_full_name_are_not_named():
    info = replace(INFO, players=PLAYERS | {33: Player(33, "Dario", "Velmont", 2)})
    assert names(basket(2, 0), info) == {}


def test_shared_surname_uses_full_names():
    assert spoken_name(MALIK, INFO) == "Malik Thornbury"
    assert spoken_name(ELIAS, INFO) == "Elias Thornbury"
    assert spoken_name(VELMONT, INFO) == "Velmont"
    assert spoken_name(LARKSPUR, INFO) == "Larkspur"
