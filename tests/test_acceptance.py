"""The design's acceptance checks that need no real game, on every real part but the voice.

The invented game goes through the real feed, booth, session and page hub. What was said
is compared with the feed by the same independent checks as in tests/booth.
"""

import json

import pytest

from src.app import INVENTED, Games, Station
from src.booth.writer import WriterError
from src.clock import ManualClock
from src.types import LineState, Status
from src.voice.fake import FakeVoice
from src.web.hub import Hub
from tests.booth.helpers import FakeSink, NoWriter
from tests.booth.test_invented_game import START, ModelLike, assert_a_good_call

WHOLE_GAME = 1500


class RecordingHub(Hub):
    """The real hub, which also notes what it was sent and when."""

    def __init__(self, clock):
        super().__init__(now=clock.now)
        self.seen = FakeSink(clock)

    async def send(self, item):
        await self.seen.send(item)
        await super().send(item)


async def call(tmp_path, writer=None, voice=None):
    clock = ManualClock(START)
    hub = RecordingHub(clock)
    games = Games(None, lambda: [INVENTED])
    station = Station(
        hub,
        games,
        writer(clock) if writer else NoWriter(),
        voice or FakeVoice,
        lambda: clock,
        logs=tmp_path,
    )
    (game,) = await station.list_games()
    hub.begin(game)
    await station.start(game.game_id)
    await clock.run_for(WHOLE_GAME)
    assert not hub.running, "the game did not end by itself"
    return station, hub.seen, hub


async def test_a2_a4_whole_game_is_called_on_time_and_corrected(tmp_path):
    _, seen, hub = await call(tmp_path)
    assert_a_good_call(seen)
    board = json.loads(hub.join().drain()[0])["scoreboard"]
    assert (board["home"], board["away"]) == (114, 112)


@pytest.mark.parametrize("seed", (20, 21))
async def test_a5_wrong_names_scores_and_swapped_scorers_are_blocked(tmp_path, seed):
    station, seen, _ = await call(tmp_path, lambda clock: ModelLike(seed, clock))
    assert_a_good_call(seen)
    assert station.booth.stats.model and station.booth.stats.rejected


class SometimesBroken(FakeVoice):
    """Fails for a minute in the middle of the game."""

    async def _pcm(self, line):
        if 200 < self._clock.now() - START < 260:
            raise RuntimeError("secret-key-123")
        async for piece in super()._pcm(line):
            yield piece


class SometimesDown(ModelLike):
    async def write(self, brief):
        if 300 < self._clock.now() - START < 360:
            raise WriterError("secret-key-123")
        return await super().write(brief)


async def test_a7_each_part_fails_and_recovers_in_words(tmp_path):
    _, seen, hub = await call(tmp_path, lambda c: SometimesDown(3, c), SometimesBroken)
    for part in ("feed", "writer", "voice"):
        told = [s for s in seen.of(Status) if s.part == part and (s.message or not s.ok)]
        assert not told[0].ok and told[0].message, part
        assert told[-1].ok, part
    assert "secret" not in repr(seen.log)
    assert all(s["ok"] for s in json.loads(hub.join().drain()[0])["statuses"])
    assert seen.of(LineState)[-1].state == "done"


async def test_the_page_gets_the_feeds_words_and_the_log_gets_everything(tmp_path):
    _, seen, _ = await call(tmp_path)
    lines = list(seen.lines.values())
    assert any("Dario Velmont makes" in " ".join(line.play_texts) for line in lines)
    assert any(line.facts for line in lines)
    (path,) = tmp_path.glob("session-*.jsonl")
    kinds = {json.loads(text)["kind"] for text in path.read_text().splitlines()}
    assert {"feed", "line", "linestate", "scoreboard", "status", "summary"} <= kinds
    assert "audiochunk" not in kinds
