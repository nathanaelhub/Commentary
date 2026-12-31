import gzip

import pytest

from src.feed.recording import RecordingError, RecordingWriter, load_game, read_polls
from tests.feed.helpers import raw_game, raw_play, raw_player


def test_unchanged_poll_is_stored_as_same(tmp_path):
    writer = RecordingWriter(tmp_path)
    plays = [raw_play(n) for n in range(1, 40)]
    writer.poll(10.0, plays)
    size = (tmp_path / "polls.jsonl.gz").stat().st_size
    writer.poll(12.0, [dict(p) for p in plays])
    assert (tmp_path / "polls.jsonl.gz").stat().st_size - size < 100

    first, second = read_polls(tmp_path)
    assert (first.same, second.same) == (False, True)
    assert second.plays == plays
    assert second.arrived_at == 12.0


def test_an_error_is_kept_and_does_not_forget_the_plays(tmp_path):
    writer = RecordingWriter(tmp_path)
    writer.poll(10.0, [raw_play(1)])
    writer.poll(12.0, None, "the feed timed out")
    writer.poll(14.0, [raw_play(1)])
    polls = list(read_polls(tmp_path))
    assert polls[1].plays is None
    assert polls[1].error == "the feed timed out"
    assert polls[2].same
    assert polls[2].plays == [raw_play(1)]


def test_half_written_last_poll_is_ignored(tmp_path):
    writer = RecordingWriter(tmp_path)
    writer.poll(10.0, [raw_play(1)])
    writer.poll(12.0, [raw_play(1), raw_play(2)])
    path = tmp_path / "polls.jsonl.gz"
    path.write_bytes(path.read_bytes()[:-9])
    assert [p.arrived_at for p in read_polls(tmp_path)] == [10.0]


def test_recording_continues_cleanly_after_a_crash(tmp_path):
    RecordingWriter(tmp_path).poll(10.0, [raw_play(1)])
    path = tmp_path / "polls.jsonl.gz"
    path.write_bytes(path.read_bytes() + gzip.compress(b'{"arrived_at": 12')[:15])
    RecordingWriter(tmp_path).poll(14.0, [raw_play(1), raw_play(2)])
    assert [p.arrived_at for p in read_polls(tmp_path)] == [10.0, 14.0]


def test_damage_in_the_middle_is_reported_not_hidden(tmp_path):
    writer = RecordingWriter(tmp_path)
    for n in range(1, 6):
        writer.poll(float(n), [raw_play(n)])
    path = tmp_path / "polls.jsonl.gz"
    data = bytearray(path.read_bytes())
    data[len(data) // 2 : len(data) // 2 + 20] = b"\x00" * 20
    path.write_bytes(bytes(data))
    with pytest.raises(RecordingError):
        list(read_polls(tmp_path))


def test_game_file_round_trips(tmp_path):
    players = [raw_player(101, "Dario", "Velmont")]
    RecordingWriter(tmp_path).save_game(raw_game(), players, [])
    saved = load_game(tmp_path)
    assert saved["game"]["id"] == 5
    assert saved["players"] == players
    assert saved["lineups"] == []


def test_missing_recording_says_so(tmp_path):
    with pytest.raises(RecordingError, match="No recording"):
        list(read_polls(tmp_path / "nothing"))
