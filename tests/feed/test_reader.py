from src.feed.reader import PollReader
from src.feed.recording import Poll
from src.types import Batch, Status
from tests.feed.helpers import AWAY, HOME, raw_play

BACK = Status("feed", True, "The feed is back.")


def reader():
    return PollReader(home_id=HOME["id"])


def basket(order, home, away, team=HOME):
    return raw_play(
        order, home_score=home, away_score=away, scoring_play=True, score_value=2, team=team
    )


def many(count):
    return [raw_play(n) for n in range(1, count + 1)]


def read_all(reader, *lists):
    """Read one poll a second; `None` is a failed one."""
    found = []
    for second, plays in enumerate(lists):
        error = "The feed took too long to answer." if plays is None else None
        found.append(reader.read(Poll(float(second), plays, error=error)))
    return found


def test_joining_midgame_is_one_snapshot():
    first, second = read_all(reader(), many(40), many(41))
    assert [(b.snapshot, len(b.events), b.arrived_at) for b in first] == [(True, 40, 0.0)]
    assert [(b.snapshot, len(b.events), b.arrived_at) for b in second] == [(False, 1, 1.0)]


def test_waiting_since_before_tip_off_is_not_a_snapshot():
    before, first = read_all(reader(), [], many(2))
    assert before == []
    assert [b.snapshot for b in first] == [False]


def test_a_false_empty_start_does_not_call_forty_old_plays():
    _, first = read_all(reader(), [], many(40))
    assert [b.snapshot for b in first] == [True]


def test_a_poll_with_nothing_new_says_nothing():
    assert read_all(reader(), many(1), many(1))[1] == []


def test_empty_poll_removes_nothing():
    _, empty, back, after = read_all(reader(), many(3), [], many(3), many(3))
    assert [(s.part, s.ok) for s in empty] == [("feed", False)]
    assert "no plays" in empty[0].message
    assert back == [BACK]
    assert after == []


def test_a_much_shorter_list_is_believed_after_three_in_a_row():
    found = read_all(reader(), many(10), many(1), many(1), many(1), many(1))
    assert [s.ok for s in found[1]] == [False]
    assert found[2] == []  # the same trouble is not repeated
    assert found[3] == [BACK]
    assert [e.kind for e in found[4][0].events] == ["removed"] * 9


def test_failure_is_told_once_then_recovery_comes_before_the_plays():
    found = read_all(reader(), many(1), None, None, many(2))
    assert found[1] == [Status("feed", False, "The feed took too long to answer.")]
    assert found[2] == []
    recovered, batch = found[3]
    assert recovered == BACK
    assert [e.play.text for e in batch.events] == ["Play 2"]


def test_unreadable_play_is_skipped_and_told_once():
    plays = [raw_play(1), raw_play(2, clock="halftime"), "nonsense"]
    first, second = read_all(reader(), plays, [*plays, raw_play(4)])
    status, batch = first
    assert status.ok  # the feed as a whole still works
    assert status.message == "Skipped 2 plays that could not be read, such as: Play 2"
    assert [e.play.text for e in batch.events] == ["Play 1"]
    assert [e.play.text for e in second[0].events] == ["Play 4"]


def test_a_known_play_that_turns_unreadable_is_kept():
    bad = [raw_play(1), raw_play(2, home_score=None)]
    found = read_all(reader(), many(2), bad, bad, bad)
    assert not any(isinstance(item, Batch) for poll in found[1:] for item in poll)


def test_nothing_readable_is_a_failure_and_removes_nothing():
    bad = [raw_play(1, clock="?"), raw_play(2, clock="?")]
    found = read_all(reader(), many(2), bad, bad, bad)
    assert [s.ok for s in found[1]] == [False]
    assert found[2:] == [[], []]


def confirmed(polls):
    return [i.score_confirmed for poll in polls for i in poll if isinstance(i, Batch)]


def growing(plays):
    return [plays[:n] for n in range(1, len(plays) + 1)]


def test_scores_are_confirmed_after_three_baskets_agree():
    plays = [raw_play(1), basket(2, 2, 0), basket(3, 2, 2, AWAY), basket(4, 4, 2)]
    assert confirmed(read_all(reader(), *growing(plays))) == [False, False, False, True]


def test_swapped_score_sides_are_corrected():
    # Each basket lifts the wrong side.
    plays = [raw_play(1), basket(2, 0, 2), basket(3, 2, 2, AWAY), basket(4, 2, 4)]
    plays.append(raw_play(5, home_score=2, away_score=4))
    found = read_all(reader(), *growing(plays))
    assert confirmed(found) == [False, False, False, True, True]
    decided = found[3][0].events
    assert [(e.kind, e.play.order) for e in decided] == [("changed", 2), ("new", 4)]
    assert (decided[1].play.home_score, decided[1].play.away_score) == (4, 2)
    [newest] = found[4][0].events
    assert (newest.play.home_score, newest.play.away_score) == (4, 2)

    [[snapshot]] = read_all(reader(), plays)
    assert snapshot.score_confirmed
    assert (snapshot.events[-1].play.home_score, snapshot.events[-1].play.away_score) == (4, 2)


def test_mixed_score_sides_stay_unconfirmed():
    mixed = [raw_play(1), basket(2, 2, 0), basket(3, 4, 0, AWAY), basket(4, 6, 0)]
    later = [basket(n, 2 * n - 2, 0) for n in range(5, 12)]
    found = read_all(reader(), *growing(mixed + later))
    assert not any(confirmed(found))
    assert found[-1][0].events[0].play.home_score == 20  # left as the feed gave it


def test_sides_are_confirmed_once_the_feed_fixes_the_odd_one_out():
    wrong = [raw_play(1), basket(2, 2, 0), basket(3, 4, 0, AWAY), basket(4, 6, 0)]
    fixed = [raw_play(1), basket(2, 2, 0), basket(3, 4, 0), basket(4, 6, 0)]
    assert confirmed(read_all(reader(), wrong, fixed)) == [False, True]


def test_no_scores_are_confirmed_before_the_home_team_is_known():
    plays = [raw_play(1), basket(2, 2, 0), basket(3, 4, 0), basket(4, 6, 0)]
    assert confirmed(read_all(PollReader(), plays)) == [False]
