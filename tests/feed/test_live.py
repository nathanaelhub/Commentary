import itertools

import pytest

from scripts.make_invented_game import FOLDER
from src.clock import ManualClock
from src.feed.client import FeedError
from src.feed.live import LiveFeed
from src.feed.recording import RecordingWriter, load_game, read_polls
from src.feed.replay import ReplayFeed
from src.types import Batch, Status
from tests.feed.helpers import collect, raw_game, raw_play, raw_player

DOWN = FeedError("The feed had a problem (503).", code=503)


class FakeClient:
    """Answers from the clock. `fail` maps a request to when it fails and how."""

    def __init__(self, clock, *, state=lambda now: "in_progress", plays=None, fail=None):
        self.clock, self.state = clock, state
        self.list_plays = plays or (lambda now: [raw_play(n) for n in range(1, 2 + int(now // 10))])
        self.fail = fail or {}
        self.calls = {"game": [], "players": [], "lineups": [], "plays": []}

    def _asked(self, what):
        now = self.clock.now()
        self.calls[what].append(now)
        start, end, error = self.fail.get(what, (0, 0, None))
        if start <= now < end:
            raise error
        return now

    async def game(self, game_id):
        return raw_game(self.state(self._asked("game")))

    async def players(self, team_ids):
        assert team_ids == [1, 2]
        self._asked("players")
        return [raw_player(101, "Dario", "Velmont")]

    async def lineups(self, game_id):
        now = self._asked("lineups")
        return [{"player": raw_player(102, "Tobin", "Ashgrove")}] if now >= 60 else []

    async def plays(self, game_id):
        return self.list_plays(self._asked("plays"))


async def listen(seconds, **how):
    clock = ManualClock()
    client = FakeClient(clock, **how)
    feed = LiveFeed(client, 5, clock)
    heard, finished = await collect(feed, clock, seconds)
    return feed, client, heard, finished


def batches(heard):
    return [item for _, item in heard if isinstance(item, Batch)]


def statuses(heard):
    return [item for _, item in heard if isinstance(item, Status)]


class RecordedClient:
    """The invented game as the feed served it, also recording each answer we were given."""

    def __init__(self, clock, writer):
        self.clock, self.writer = clock, writer
        self.saved = load_game(FOLDER)
        writer.save_game(self.saved["game"], self.saved["players"], [])
        polls = list(read_polls(FOLDER))
        self.start = polls[0].arrived_at
        self.polls = {p.arrived_at - self.start: p for p in polls}
        self.last = max(self.polls)
        self.began = clock.now()

    async def game(self, game_id):
        over = self.clock.now() - self.began >= self.last
        return self.saved["game"] | {"status_state": "final" if over else "in_progress"}

    async def players(self, team_ids):
        return self.saved["players"]

    async def lineups(self, game_id):
        return []

    async def plays(self, game_id):
        now = self.clock.now()
        poll = self.polls[min(now - self.began, self.last)]
        self.writer.poll(now, poll.plays, poll.error)
        if poll.plays is None:
            raise FeedError(poll.error)
        return poll.plays


async def test_live_and_replay_give_identical_events(tmp_path):
    clock = ManualClock(start=1000.0)
    live = LiveFeed(RecordedClient(clock, RecordingWriter(tmp_path)), 9000001, clock)
    heard_live, finished = await collect(live, clock, 2000)
    assert finished

    clock = ManualClock(start=1000.0)
    heard_replay, _ = await collect(ReplayFeed(tmp_path, clock), clock, 2000)
    assert heard_live == heard_replay  # every item, at the same moment
    assert sum(len(b.events) for b in batches(heard_live)) > 56

    # The original recording gives the same events too, from another starting time.
    clock = ManualClock(start=5.0)
    heard_original, _ = await collect(ReplayFeed(FOLDER, clock), clock, 2000)
    assert [b.events for b in batches(heard_original)] == [b.events for b in batches(heard_live)]


async def test_polls_every_two_seconds_and_sends_only_news():
    _, client, heard, finished = await listen(21)
    assert client.calls["plays"] == list(range(0, 21, 2))
    assert [(b.arrived_at, b.snapshot, len(b.events)) for b in batches(heard)] == [
        (0, True, 1),
        (10, False, 1),
        (20, False, 1),
    ]
    assert not finished


async def test_failure_is_told_backed_off_and_recovered():
    _, client, heard, _ = await listen(150, fail={"plays": (10, 100, DOWN)})
    assert statuses(heard) == [
        Status("feed", False, "The feed had a problem (503)."),
        Status("feed", True, "The feed is back."),
    ]
    gaps = [b - a for a, b in itertools.pairwise(client.calls["plays"])]
    assert gaps[5:10] == [4, 8, 16, 30, 30]
    assert gaps[-1] == 2


async def test_rate_limit_waits_as_long_as_asked():
    limit = FeedError("The feed says we are asking too often.", code=429, retry_after=45)
    _, client, heard, _ = await listen(60, fail={"plays": (4, 5, limit)})
    assert client.calls["plays"][:4] == [0, 2, 4, 49]
    assert statuses(heard)[0].message == "The feed says we are asking too often."


async def test_a_refused_key_ends_the_feed_in_words():
    refused = FeedError("The feed refused the key (401).", code=401, fatal=True)
    _, _, heard, finished = await listen(60, fail={"plays": (10, 99, refused)})
    assert finished
    assert heard[-1] == (10, Status("feed", False, "The feed refused the key (401)."))


async def test_trouble_before_the_first_answer_is_told_and_survived():
    feed, _, heard, _ = await listen(30, fail={"game": (0, 5, DOWN)})
    assert [s.ok for s in statuses(heard)] == [False, True]
    assert batches(heard)[0].snapshot
    assert (await feed.info()).home.name == "Herons"


async def test_info_raises_in_words_when_the_feed_is_down():
    clock = ManualClock()
    feed = LiveFeed(FakeClient(clock, fail={"game": (0, 5, DOWN)}), 5, clock)
    with pytest.raises(FeedError, match="503"):
        await feed.info()


async def test_status_trouble_alone_does_not_stop_the_plays():
    _, client, heard, _ = await listen(100, fail={"game": (20, 80, DOWN)})
    assert client.calls["plays"] == list(range(0, 101, 2))
    assert statuses(heard) == []


async def test_ends_five_minutes_after_final_with_late_edits():
    def plays(now):
        fixed = {"participants": [102], "text": "Fixed"} if now >= 200 else {}
        return [raw_play(1), raw_play(2, **fixed)]

    feed, client, heard, finished = await listen(
        1000, state=lambda now: "final" if now >= 100 else "in_progress", plays=plays
    )
    assert finished
    assert batches(heard)[-1].events[0].kind == "changed"
    assert batches(heard)[-1].arrived_at == 200
    assert 400 <= client.calls["plays"][-1] <= 432  # final is noticed within 30 s
    assert (await feed.info()).state == "final"


async def test_final_taken_back_keeps_going():
    _, _, _, finished = await listen(
        1000, state=lambda now: "final" if 100 <= now < 200 else "in_progress"
    )
    assert not finished


async def test_a_game_already_over_is_one_snapshot():
    _, _, heard, finished = await listen(60, state=lambda now: "final")
    assert finished
    assert [b.snapshot for b in batches(heard)] == [True]
    assert heard[-1] == (0, Status("feed", True, "This game is already over."))


async def test_waits_for_tip_off_then_calls_from_the_first_play():
    missing = FeedError("The feed does not know that game (404).", code=404, fatal=True)
    feed, _, heard, finished = await listen(
        60,
        state=lambda now: "in_progress" if now >= 30 else "scheduled",
        fail={"plays": (0, 40, missing)},
        plays=lambda now: [raw_play(1)],
    )
    assert not finished
    assert statuses(heard) == [Status("feed", True, "The game has not started yet.")]
    assert [(b.arrived_at, b.snapshot) for b in batches(heard)] == [(40, False)]
    assert (await feed.info()).state == "live"


async def test_info_before_tip_off_says_so():
    clock = ManualClock()
    feed = LiveFeed(FakeClient(clock, state=lambda now: "scheduled"), 5, clock)
    assert (await feed.info()).state == "pre"


@pytest.mark.parametrize("state", ["postponed", "canceled", "abandoned"])
async def test_a_game_not_played_ends_with_a_reason(state):
    _, client, heard, finished = await listen(60, state=lambda now: state)
    assert finished
    assert statuses(heard) == [Status("feed", False, f"This game is {state}.")]
    assert client.calls["plays"] == []


async def test_lineups_join_the_roster_once_available():
    feed, client, _, _ = await listen(50)
    assert set((await feed.info()).players) == {101}
    feed, client, _, _ = await listen(200)
    assert set((await feed.info()).players) == {101, 102}
    assert client.calls["lineups"] == [0, 30, 60]  # then never again


async def test_a_plan_without_lineups_still_works():
    refused = FeedError("The feed refused the key (403).", code=403, fatal=True)
    _, client, heard, _ = await listen(100, fail={"lineups": (0, 999, refused)})
    assert client.calls["lineups"] == [0]
    assert statuses(heard) == []


async def test_asking_for_info_first_does_not_load_twice():
    clock = ManualClock()
    client = FakeClient(clock)
    feed = LiveFeed(client, 5, clock)
    await feed.info()
    await collect(feed, clock, 10)
    assert len(client.calls["game"]) == len(client.calls["players"]) == 1
