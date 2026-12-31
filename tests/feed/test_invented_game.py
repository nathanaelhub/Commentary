import itertools
from pathlib import Path

import pytest

from scripts.make_invented_game import FOLDER, PLAYERS, SCORE_BEFORE, write_game
from src.feed.match import compare
from src.feed.parse import parse_play
from src.feed.recording import load_game, read_polls


@pytest.fixture(scope="module")
def polls():
    return list(read_polls(FOLDER))


@pytest.fixture(scope="module")
def final(polls):
    return [parse_play(raw) for raw in polls[-1].plays]


@pytest.fixture(scope="module")
def changes(polls):
    lists = [[parse_play(r) for r in p.plays] for p in polls if p.plays]
    return [compare(a, b) for a, b in itertools.pairwise(lists)]


def test_committed_game_matches_the_script(tmp_path, polls):
    write_game(tmp_path / "again")
    assert list(read_polls(tmp_path / "again")) == polls
    assert load_game(tmp_path / "again") == load_game(FOLDER)


def test_invented_scores_add_up(final):
    home, away = SCORE_BEFORE[9001], SCORE_BEFORE[9002]
    for play in final:
        home += play.points if play.team_id == 9001 else 0
        away += play.points if play.team_id == 9002 else 0
        assert (play.home_score, play.away_score) == (home, away), play.text
        assert play.scoring == (play.points > 0)
    game = load_game(FOLDER)["game"]
    assert (game["home_team_score"], game["visitor_team_score"]) == (home, away) == (114, 112)


def test_length_is_about_twelve_minutes(polls, final):
    assert 11 * 60 < polls[-1].arrived_at - polls[0].arrived_at < 15 * 60
    assert 55 <= len(final) <= 75


def test_every_big_kind_of_play_is_there(final):
    baskets = [p for p in final if p.scoring]
    assert any("Dunk" in p.type for p in baskets)
    last_24 = [p for p in baskets if p.clock is not None and p.clock <= 24]
    assert [(p.home_score, p.away_score) for p in last_24] == [
        (108, 110),
        (111, 110),
        (111, 112),
        (114, 112),
    ]
    assert last_24[-1].clock <= 1.0


def test_invented_game_contains_every_awkward_case(polls, changes, final):
    new = [p for c in changes for p in c.new]
    edited = [pair for c in changes for pair in c.edited]
    removed = [p for c in changes for p in c.removed]

    lumps = [c.new for c in changes if len(c.new) == 5]
    assert len(lumps) == 1
    assert sum(p.scoring for p in lumps[0]) == 2

    assert [(a.player_ids, b.player_ids) for a, b in edited] == [
        ((900103, 900101), (900105, 900101))
    ]
    assert [p.text for p in removed] == ["Malik Thornbury makes driving layup"]
    # A score fixed late, with no play edited or removed in that poll.
    assert any(len(c.rescored) >= 3 and not (c.edited or c.removed) for c in changes)
    # A play that arrives late and renumbers the ones after it.
    assert any(c.new and len(c.shifted) >= 2 and not c.removed for c in changes)

    assert [p.text for p in final if p.clock is None] == ["Idris Quillfeather offensive rebound"]
    assert any(p.clock == 53.4 for p in new)
    assert sum(p.error is not None for p in polls) == 1
    assert sum(p.plays == [] for p in polls) == 1

    arrivals = {}
    for poll in polls:
        for raw in poll.plays or []:
            arrivals.setdefault(raw["wallclock"] + raw["text"], poll.arrived_at)
    times = sorted(set(arrivals.values()))
    assert max(b - a for a, b in itertools.pairwise(times)) > 10
    lateness = [
        arrivals[r["wallclock"] + r["text"]] - parse_play(r).wallclock for r in polls[-1].plays
    ]
    assert max(lateness) >= 40


def test_awkward_people_are_there(final):
    listed = load_game(FOLDER)["players"]
    surnames = [p["last_name"] for p in listed]
    assert surnames.count("Thornbury") == 2
    roster = {p["id"] for p in listed}
    unknown = {i for p in final for i in p.player_ids} - roster
    assert unknown == {PLAYERS["Lio Farrant"][0]}


def test_recording_is_small():
    assert sum(f.stat().st_size for f in Path(FOLDER).iterdir()) < 300_000
