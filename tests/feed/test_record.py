import asyncio

from src.clock import ManualClock
from src.feed.client import FeedError
from src.feed.record import record
from src.feed.recording import RecordingWriter, load_game, read_polls
from tests.feed.helpers import raw_game, raw_play, raw_player


class FakeClient:
    """Answers from the clock: what the feed would say at this moment."""

    def __init__(self, clock, *, final_at=None, fail=None, state="in_progress", no_lineups=False):
        self.clock, self.final_at, self.fail, self.state = clock, final_at, fail or {}, state
        self.no_lineups = no_lineups
        self.play_calls = []
        self.lineup_calls = 0

    async def game(self, game_id):
        final = self.final_at is not None and self.clock.now() >= self.final_at
        return raw_game("final" if final else self.state)

    async def players(self, team_ids):
        assert team_ids == [1, 2]
        return [raw_player(101, "Dario", "Velmont")]

    async def lineups(self, game_id):
        self.lineup_calls += 1
        if self.no_lineups:
            raise FeedError("The feed refused the key", fatal=True, code=403)
        return [{"id": 1}] if self.clock.now() >= 60 else []

    async def plays(self, game_id):
        now = self.clock.now()
        self.play_calls.append(now)
        for (start, end), error in self.fail.items():
            if start <= now < end:
                raise error
        return [raw_play(n) for n in range(1, 2 + int(now // 10))]


async def run(clock, client, folder, seconds):
    said = []
    task = asyncio.create_task(record(client, 5, RecordingWriter(folder), clock, say=said.append))
    await clock.run_for(seconds)
    finished = task.done()
    if finished:
        task.result()
    task.cancel()
    return finished, said


async def test_polls_every_two_seconds(tmp_path):
    clock = ManualClock()
    client = FakeClient(clock)
    await run(clock, client, tmp_path, 10)
    assert client.play_calls == [0, 2, 4, 6, 8, 10]
    assert [p.arrived_at for p in read_polls(tmp_path)] == client.play_calls


async def test_recorder_stops_five_minutes_after_final(tmp_path):
    clock = ManualClock()
    client = FakeClient(clock, final_at=100)
    finished, _ = await run(clock, client, tmp_path, 1000)
    assert finished
    assert 400 <= client.play_calls[-1] <= 432  # final is noticed within 30 s
    assert load_game(tmp_path)["game"]["status_state"] == "final"


async def test_rate_limit_waits_retry_after(tmp_path):
    clock = ManualClock()
    client = FakeClient(clock, fail={(4, 5): FeedError("rate limited", retry_after=45)})
    await run(clock, client, tmp_path, 60)
    assert client.play_calls[:5] == [0, 2, 4, 49, 51]


async def test_errors_back_off_to_thirty_seconds_then_recover(tmp_path):
    clock = ManualClock()
    client = FakeClient(clock, fail={(2, 100): FeedError("the feed is down")})
    await run(clock, client, tmp_path, 200)
    gaps = [b - a for a, b in zip(client.play_calls, client.play_calls[1:], strict=False)]
    assert gaps[:7] == [2, 4, 8, 16, 30, 30, 30]
    assert gaps[-1] == 2
    assert any(p.error == "the feed is down" for p in read_polls(tmp_path))


async def test_a_refused_key_stops_at_once(tmp_path):
    clock = ManualClock()
    client = FakeClient(clock, fail={(0, 99): FeedError("The feed refused the key", fatal=True)})
    finished, said = await run(clock, client, tmp_path, 60)
    assert finished
    assert client.play_calls == [0]
    assert "refused the key" in said[-1]


async def test_postponed_game_stops_with_a_reason(tmp_path):
    clock = ManualClock()
    finished, said = await run(clock, FakeClient(clock, state="postponed"), tmp_path, 60)
    assert finished
    assert "postponed" in said[-1]


async def test_lineups_are_added_once_the_game_has_them(tmp_path):
    clock = ManualClock()
    client = FakeClient(clock)
    await run(clock, client, tmp_path, 200)
    assert load_game(tmp_path)["lineups"] == [{"id": 1}]
    assert client.lineup_calls == 3  # at 0, 30 and 60 seconds, then never again


async def test_a_plan_without_lineups_still_records(tmp_path):
    clock = ManualClock()
    client = FakeClient(clock, no_lineups=True)
    finished, said = await run(clock, client, tmp_path, 100)
    assert not finished
    assert len(client.play_calls) == 51
    assert client.lineup_calls == 1
    assert sum(line.startswith("Lineups") for line in said) == 1


async def test_plays_not_found_before_tip_off_keeps_waiting(tmp_path):
    clock = ManualClock()
    missing = FeedError("The feed does not know that game", fatal=True, code=404)
    client = FakeClient(clock, state="scheduled", fail={(0, 20): missing})
    finished, _ = await run(clock, client, tmp_path, 30)
    assert not finished
    assert client.play_calls[:4] == [0, 2, 4, 6]  # no back-off: tip-off could be any moment
    assert [p.plays for p in read_polls(tmp_path)][:2] == [[], []]
