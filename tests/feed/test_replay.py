import asyncio
import itertools

import pytest

from scripts.make_invented_game import FOLDER, PLAYERS
from src.clock import ManualClock, ScaledClock
from src.feed.client import FeedError
from src.feed.recording import RecordingError, RecordingWriter, read_polls
from src.feed.replay import FinishedGameFeed, ReplayFeed
from src.types import Batch, Player, Status, Team
from tests.feed.helpers import AWAY, collect, raw_game, raw_play, raw_player


@pytest.fixture(scope="module")
def invented():
    """The invented game, heard from start to finish."""

    async def listen():
        clock = ManualClock(start=5000.0)
        heard, finished = await collect(ReplayFeed(FOLDER, clock), clock, 2000)
        assert finished
        return heard

    return asyncio.run(listen())


def batches(heard):
    return [item for _, item in heard if isinstance(item, Batch)]


def events(heard, kind):
    return [event for batch in batches(heard) for event in batch.events if event.kind == kind]


def record(folder, *polls, game=None, players=(), lineups=()):
    writer = RecordingWriter(folder)
    writer.save_game(game or raw_game(), list(players), list(lineups))
    for arrived_at, plays in polls:
        writer.poll(arrived_at, plays)


def test_invented_game_is_heard_as_it_ended(invented):
    final = list(read_polls(FOLDER))[-1].plays
    board = {}
    for event in (e for b in batches(invented) for e in b.events):
        if event.kind == "removed":
            del board[event.key]
        else:
            assert (event.key in board) == (event.kind == "changed")
            board[event.key] = event.play
    assert sorted(p.text for p in board.values()) == sorted(raw["text"] for raw in final)


def test_invented_game_awkward_cases(invented):
    all_batches = batches(invented)
    assert [b.snapshot for b in all_batches] == [True] + [False] * (len(all_batches) - 1)
    assert max(len(b.events) for b in all_batches[1:]) == 5
    assert all_batches[-1].score_confirmed

    changes = events(invented, "changed")
    scorer = [e for e in changes if e.previous.player_ids != e.play.player_ids]
    assert [e.play.text for e in scorer] == [
        "Soren Halloway makes 26-foot three point jumper (Dario Velmont assists)"
    ]
    # The missed free throw is one correction. The overturned basket is the other.
    rescored = [e for e in changes if e not in scorer]
    assert rescored[0].play.text == "Cass Pemberwick makes free throw 1 of 2"
    assert len(rescored) == 2
    [removed] = events(invented, "removed")
    assert removed.play.text == "Malik Thornbury makes driving layup"
    [together] = [b for b in all_batches if removed in b.events]
    assert rescored[1] in together.events

    statuses = [item for _, item in invented if isinstance(item, Status)]
    assert [s.ok for s in statuses] == [False, True, False, True]
    assert statuses[0].message == "The feed took too long to answer."


def test_replay_keeps_the_real_gaps_on_the_clocks_timeline(invented):
    polls = list(read_polls(FOLDER))
    offset = 5000.0 - polls[0].arrived_at
    recorded = {p.arrived_at + offset for p in polls}
    for heard_at, item in invented:
        if isinstance(item, Batch):
            assert item.arrived_at == pytest.approx(heard_at)
            assert any(item.arrived_at == pytest.approx(moment) for moment in recorded)
    assert batches(invented)[0].arrived_at == 5000.0
    times = [b.arrived_at for b in batches(invented)]
    assert max(b - a for a, b in itertools.pairwise(times)) > 10


async def test_uneven_gaps_survive_a_slow_listener(tmp_path):
    record(
        tmp_path,
        *(
            (at, [raw_play(n) for n in range(1, i + 2)])
            for i, at in enumerate((100, 107, 107.5, 160))
        ),
    )
    clock = ManualClock(start=9.0)
    arrived = []

    async def listen():
        async for batch in ReplayFeed(tmp_path, clock).batches():
            arrived.append(batch.arrived_at)
            await clock.sleep(3)

    task = asyncio.create_task(listen())
    await clock.run_for(100)
    await task
    assert arrived == [9.0, 16.0, 16.5, 69.0]


async def test_ten_times_speed_keeps_game_time(tmp_path):
    record(tmp_path, (100.0, [raw_play(1)]), (100.5, [raw_play(1), raw_play(2)]))
    clock = ScaledClock(rate=10, start=0.0)
    arrived = [b.arrived_at async for b in ReplayFeed(tmp_path, clock).batches()]
    assert arrived[1] - arrived[0] == pytest.approx(0.5)


async def test_replay_can_be_heard_twice(tmp_path):
    record(tmp_path, (100.0, [raw_play(1)]))
    clock = ManualClock()
    feed = ReplayFeed(tmp_path, clock)
    first, _ = await collect(feed, clock, 5)
    second, _ = await collect(feed, clock, 5)
    assert [b.events for b in batches(first)] == [b.events for b in batches(second)]


async def test_unknown_player_keeps_id_without_name(invented):
    info = await ReplayFeed(FOLDER, ManualClock()).info()
    unknown = PLAYERS["Lio Farrant"][0]
    assert unknown not in info.players
    assert any(unknown in e.play.player_ids for e in events(invented, "new"))


async def test_info_describes_the_teams_and_roster(tmp_path):
    traded = raw_player(103, "Kofi", "Larkspur", AWAY)
    lineups = [
        {
            "id": 1,
            "player": {"id": 102, "first_name": "Tobin", "last_name": "Ashgrove"},
            "team": AWAY,
        },
        {"id": 2, "player": traded | {"team": None}, "team": raw_game()["home_team"]},
        {"id": 3, "player": None},
    ]
    record(
        tmp_path,
        (1.0, [raw_play(1)]),
        players=[raw_player(101, "Dario", "Velmont"), traded, {"id": 7}],
        lineups=lineups,
    )
    info = await ReplayFeed(tmp_path, ManualClock()).info()
    assert info.home == Team(1, "Harbor City", "Herons", "HCH")
    assert info.away == Team(2, "Mesa Ridge", "Comets", "MRC")
    assert info.players == {
        101: Player(101, "Dario", "Velmont", 1),
        102: Player(102, "Tobin", "Ashgrove", 2),
        103: Player(103, "Kofi", "Larkspur", 1),  # the lineup knows who they played for that night
    }
    assert info.paced_by == "arrival"


async def test_replay_state_follows_the_replay_not_the_saved_result(tmp_path):
    record(
        tmp_path, (1.0, []), (11.0, [raw_play(1)]), (21.0, [raw_play(1)]), game=raw_game("final")
    )
    clock = ManualClock()
    feed = ReplayFeed(tmp_path, clock)
    states = [(await feed.info()).state]
    task = asyncio.create_task(collect_only(feed))
    for _ in range(2):
        await clock.run_for(12)
        states.append((await feed.info()).state)
    await task
    assert states == ["pre", "live", "final"]


async def collect_only(feed):
    return [item async for item in feed.batches()]


async def test_state_is_live_from_the_start_when_joined_midgame():
    assert (await ReplayFeed(FOLDER, ManualClock()).info()).state == "live"


def test_missing_recording_is_refused_at_once(tmp_path):
    with pytest.raises(RecordingError, match="No recording"):
        ReplayFeed(tmp_path / "nothing", ManualClock())
    RecordingWriter(tmp_path).save_game(raw_game(), [], [])
    with pytest.raises(RecordingError, match="No recording"):
        ReplayFeed(tmp_path, ManualClock())


def test_recording_with_a_broken_game_file_is_refused(tmp_path):
    record(tmp_path, (1.0, []), game={"id": 5})
    with pytest.raises(RecordingError, match="teams"):
        ReplayFeed(tmp_path, ManualClock())
    (tmp_path / "game.json").write_text("{half a fi")
    with pytest.raises(RecordingError, match="damaged"):
        ReplayFeed(tmp_path, ManualClock())


async def test_damage_part_way_ends_the_replay_in_words(tmp_path):
    record(tmp_path, *((float(n), [raw_play(i) for i in range(1, n + 1)]) for n in range(1, 6)))
    path = tmp_path / "polls.jsonl.gz"
    data = bytearray(path.read_bytes())
    data[len(data) // 2 : len(data) // 2 + 20] = b"\x00" * 20
    path.write_bytes(bytes(data))
    clock = ManualClock()
    heard, finished = await collect(ReplayFeed(tmp_path, clock), clock, 60)
    assert finished
    assert isinstance(heard[0][1], Batch)
    assert heard[-1][1] == Status(
        "feed", False, "The recording is damaged from here on, so the replay stops."
    )


class FinishedClient:
    """A finished game that nobody recorded."""

    def __init__(self, plays, *, state="final", fail=None, no_lineups=False):
        self._plays, self.state, self.fail, self.no_lineups = plays, state, fail, no_lineups
        self.calls = 0

    async def game(self, game_id):
        self.calls += 1
        if self.fail:
            raise self.fail
        return raw_game(self.state)

    async def players(self, team_ids):
        self.calls += 1
        return [raw_player(101, "Dario", "Velmont")]

    async def lineups(self, game_id):
        self.calls += 1
        if self.no_lineups:
            raise FeedError("The feed refused the key", fatal=True, code=403)
        return []

    async def plays(self, game_id):
        self.calls += 1
        return self._plays


def at(order, second, **changes):
    return raw_play(
        order,
        wallclock=second and f"2026-01-15T03:{30 + second // 60}:{second % 60:02d}Z",
        **changes,
    )


async def finished_game(plays, **how):
    clock = ManualClock(start=700.0)
    client = FinishedClient(plays, **how)
    feed = FinishedGameFeed(client, 5, clock)
    heard, finished = await collect(feed, clock, 1000)
    return feed, client, heard, finished


async def test_unrecorded_game_is_paced_by_wallclock():
    plays = [at(1, 10), at(2, 14), at(3, 14), at(4, 95)]
    feed, client, heard, finished = await finished_game(plays)
    assert finished
    assert [(b.arrived_at, [e.play.order for e in b.events]) for b in batches(heard)] == [
        (700.0, [1]),
        (704.0, [2, 3]),
        (785.0, [4]),
    ]
    assert not any(b.snapshot for b in batches(heard))
    info = await feed.info()
    assert (info.paced_by, info.state) == ("wallclock", "final")
    assert client.calls == 4  # fetched once


async def test_plays_without_a_time_or_out_of_order_stay_in_game_order():
    plays = [at(5, 60), at(1, None), at(2, 10), at(3, None), at(4, 7)]
    _, _, heard, _ = await finished_game(plays)
    assert [[e.play.order for e in b.events] for b in batches(heard)] == [[1, 2, 3, 4], [5]]


async def test_unreadable_play_does_not_stop_a_finished_game():
    _, _, heard, finished = await finished_game(
        [at(1, 10), "nonsense", at(2, 12, clock="?"), at(3, 14)]
    )
    assert finished
    assert [e.play.order for e in events(heard, "new")] == [1, 3]


async def test_finished_game_plays_without_lineups():
    _, _, heard, _ = await finished_game([at(1, 10)], no_lineups=True)
    assert len(batches(heard)) == 1


@pytest.mark.parametrize(
    ("plays", "how", "words"),
    [
        ([at(1, 10)], {"state": "in_progress"}, "not over"),
        ([], {}, "no plays"),
        ([at(1, None)], {}, "when its plays happened"),
        ([at(1, 10)], {"fail": FeedError("The feed had a problem (503).")}, "503"),
    ],
)
async def test_a_game_that_cannot_be_replayed_says_why(plays, how, words):
    feed, _, heard, finished = await finished_game(plays, **how)
    assert finished
    [(_, status)] = heard
    assert not status.ok
    assert words in status.message
    with pytest.raises(FeedError, match=words):
        await feed.info()
