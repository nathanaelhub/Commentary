import pytest

from scripts.make_invented_game import FOLDER
from src.clock import ManualClock
from src.feed.mark import mark
from src.feed.recording import RecordingWriter
from src.feed.report import summarise, to_text
from tests.feed.helpers import AWAY, raw_game, raw_play, raw_player


@pytest.fixture(scope="module")
def invented():
    return summarise(FOLDER)


def test_report_counts_match_invented_game(invented):
    assert (invented.failed_polls, invented.distrusted_polls) == (1, 1)
    assert invented.edits == 1
    assert invented.removals == 1
    assert invented.empty_clocks == 1
    assert invented.unknown_players == {900299}
    assert invented.unreadable == []
    assert invented.most_new_in_a_poll == 5
    assert invented.median_new_per_poll == 1
    assert 8 <= invented.median_delay <= 10
    assert invented.worst_delay >= 40
    assert invented.play_types["Alley Oop Dunk Shot"] == 1
    assert (invented.sides_agree, invented.sides_reversed) == (21, 0)
    assert (invented.scorer_listed_first, invented.scorer_listed_later) == (10, 0)
    assert invented.behind_broadcast is None


def test_plays_already_there_when_joining_do_not_count_as_late(tmp_path):
    writer = RecordingWriter(tmp_path)
    writer.save_game(raw_game(), [], [])
    start = 1768447800.0  # 2026-01-15T03:30:00Z
    writer.poll(start + 600, [raw_play(1), raw_play(2)])
    writer.poll(start + 602, [raw_play(1), raw_play(2), raw_play(3)])
    report = summarise(tmp_path)
    assert report.median_delay == report.worst_delay == 599.0


def test_swapped_sides_and_assister_first_are_noticed(tmp_path):
    writer = RecordingWriter(tmp_path)
    players = [raw_player(101, "Dario", "Velmont"), raw_player(102, "Tobin", "Ashgrove")]
    writer.save_game(raw_game(), players, [])
    basket = raw_play(
        2,
        text="Dario Velmont makes layup (Tobin Ashgrove assists)",
        scoring_play=True,
        score_value=2,
        away_score=2,  # a home basket that lifts the away side
        participants=[102, 101],
    )
    writer.poll(1.0, [raw_play(1), basket])
    report = summarise(tmp_path)
    assert (report.sides_agree, report.sides_reversed) == (0, 1)
    assert (report.scorer_listed_first, report.scorer_listed_later) == (0, 1)
    assert "REVERSED" in to_text(report)


def test_strange_plays_are_reported_not_fatal(tmp_path):
    writer = RecordingWriter(tmp_path)
    writer.save_game(raw_game(), [], [])
    writer.poll(1.0, [raw_play(1), raw_play(2, clock="halftime")])
    report = summarise(tmp_path)
    assert len(report.unreadable) == 1
    assert "halftime" in report.unreadable[0]


def test_an_empty_recording_still_reports(tmp_path):
    writer = RecordingWriter(tmp_path)
    writer.save_game(raw_game("scheduled"), [], [])
    writer.poll(1.0, [])
    report = summarise(tmp_path)
    assert report.median_delay is None
    assert "No new plays" in to_text(report)


def test_mark_matches_by_score(tmp_path):
    clock = ManualClock(start=1000.0)
    writer = RecordingWriter(tmp_path)
    writer.save_game(raw_game(), [], [])
    basket = {"scoring_play": True, "score_value": 2}
    first = raw_play(1, home_score=2, **basket)
    second = raw_play(2, home_score=2, away_score=2, team=AWAY, **basket)
    writer.poll(990.0, [])
    writer.poll(1012.0, [first])
    writer.poll(1050.0, [first, second])

    # Enter, score; Enter, a typing slip then the score; a score never in the feed; quit.
    answers = iter(["", "0-2", "", "two all", "2 2", "", "9-9", "q"])

    def ask(prompt):
        answer = next(answers)
        if answer == "":
            clock._now += 1  # each basket is seen a second after the last answer
        return answer

    mark(tmp_path, clock, ask, say=lambda _: None)
    report = summarise(tmp_path)
    # Seen at 1001 and 1002; the feed had them at 1012 and 1050.
    assert report.behind_broadcast == pytest.approx((11 + 48) / 2)
    assert (report.marks_matched, report.marks_unmatched) == (2, 1)
    assert "behind your broadcast" in to_text(report)


def test_decision_points_are_called_out(tmp_path):
    writer = RecordingWriter(tmp_path)
    writer.save_game(raw_game(), [], [])
    plays = [raw_play(n) for n in range(1, 9)]
    writer.poll(1.0, [])
    writer.poll(2.0, plays[:4])
    writer.poll(3.0, plays[:8])
    text = to_text(summarise(tmp_path))
    assert "STOP AND DECIDE" in text
