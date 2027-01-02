import asyncio
from datetime import date, datetime

import numpy as np
import pytest

from src.app import INVENTED, Games, NoWriter, Station, make_writer, parse, voice_maker
from src.clock import ManualClock
from src.feed.client import FeedError
from src.feed.live import LiveFeed
from src.feed.recording import load_game
from src.feed.replay import FinishedGameFeed, ReplayFeed
from src.session import Monitor, SessionLog
from src.types import AudioChunk, Excitement, Line, Priority, Status
from src.voice.errors import VoiceError
from src.voice.fake import FakeVoice
from src.web.hub import Hub
from tests.booth.helpers import FakeSink

RAW = load_game(INVENTED)["game"]


class FakeClient:
    def __init__(self, *games, error=None):
        self._games, self._error, self.days = games, error, []

    async def games(self, day):
        self.days.append(day)
        if self._error:
            raise self._error
        return list(self._games)


def raw(number, status):
    return RAW | {"id": number, "status_state": status}


async def test_the_list_picks_the_right_feed_for_each_game():
    client = FakeClient(raw(1, "final"), raw(2, "in_progress"), raw(3, "postponed"))
    games = Games(client, lambda: [INVENTED], today=lambda: datetime(2027, 1, 5, 20))
    listed = {g.game_id: g for g in await games.current()}
    assert set(listed) == {1, 2, RAW["id"]}
    clock = ManualClock()
    assert isinstance(games.feed(1, clock), FinishedGameFeed)
    assert isinstance(games.feed(2, clock), LiveFeed)
    assert isinstance(games.feed(RAW["id"], clock), ReplayFeed)
    assert listed[1].paced_by == "wallclock"
    assert client.days == [date(2027, 1, 5)]


async def test_after_midnight_last_nights_games_are_still_listed():
    client = FakeClient()
    await Games(client, list, today=lambda: datetime(2027, 1, 6, 1)).current()
    assert client.days == [date(2027, 1, 5), date(2027, 1, 6)]


async def test_a_recording_beats_fetching_the_same_finished_game():
    games = Games(FakeClient(raw(RAW["id"], "final")), lambda: [INVENTED])
    assert len(await games.current()) == 1
    assert isinstance(games.feed(RAW["id"], ManualClock()), ReplayFeed)


def station(hub, games, tmp_path):
    clock = ManualClock()
    return Station(hub, games, NoWriter(), FakeVoice, lambda: clock, logs=tmp_path)


async def test_a_refused_key_is_explained_and_recordings_still_listed(tmp_path):
    hub = Hub()
    games = Games(FakeClient(error=FeedError("The feed refused the key.")), lambda: [INVENTED])
    assert len(await station(hub, games, tmp_path).list_games()) == 1
    assert hub._statuses["feed"]["message"] == "The feed refused the key."


async def test_a_damaged_recording_is_skipped(tmp_path):
    (tmp_path / "game.json").write_text("{")
    assert len(await Games(None, lambda: [tmp_path, INVENTED]).current()) == 1


async def test_stop_leaves_nothing_running(tmp_path):
    hub = Hub()
    booth = station(hub, Games(None, lambda: [INVENTED]), tmp_path)
    (game,) = await booth.list_games()
    before = asyncio.all_tasks()
    for _ in range(2):  # and it can be started again
        hub.begin(game)
        await booth.start(game.game_id)
        await asyncio.sleep(0)
        await booth.stop()
        hub.finish(silence=True)
        for _ in range(5):  # the feed's generator closes in the background
            await asyncio.sleep(0)
        assert asyncio.all_tasks() == before


def test_a_voice_without_a_key_is_refused_before_the_page_opens():
    with pytest.raises(VoiceError, match="INWORLD_API_KEY"):
        voice_maker("inworld", {}, None)


@pytest.mark.parametrize(
    "wrong", (["--rate", "10"], ["--rate", "0", "--replay", "x"], ["--live", "1", "--replay", "x"])
)
def test_options_that_make_no_sense_are_refused(wrong):
    with pytest.raises(SystemExit):
        parse(wrong)


def test_a_fast_replay_never_pays_for_a_voice():
    assert parse(["--replay", "x", "--rate", "10", "--voice", "inworld"]).voice == "silent"


def test_the_shell_cannot_send_the_key_elsewhere(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://elsewhere.example")
    writer = make_writer({"ANTHROPIC_API_KEY": "made-up"})
    assert writer._client.base_url.host == "api.anthropic.com"


# Excitement


def spoken(seconds, pitch, loudness, rate=24000):
    """A buzz that swells four times a second, a little like speech."""
    t = np.arange(round(seconds * rate)) / rate
    wave = sum(np.sin(2 * np.pi * pitch * n * t) / n for n in (1, 2, 3))
    wave *= loudness * (0.55 - 0.45 * np.cos(2 * np.pi * 4 * t))
    return (wave * 8000).astype("<i2").tobytes()


def line(number, priority=Priority.NORMAL):
    return Line(number, "play_by_play", "x", priority, (), 0, None, "model", (), "")


async def test_excitement_is_measured_against_the_voices_own_calm_lines(tmp_path):
    clock = ManualClock()
    page = FakeSink(clock)
    monitor = Monitor(page, SessionLog(tmp_path / "log", clock))

    async def say(what, pcm):
        await monitor.send(what)
        await monitor.send(AudioChunk(what.id, pcm, 24000, last=False))
        await monitor.send(AudioChunk(what.id, b"", 24000, last=True))
        await asyncio.gather(*monitor._measuring)

    await say(line(1, Priority.BIG), spoken(3, 220, 1.5))
    assert not page.of(Excitement)  # nothing to compare it with yet
    await say(line(2), spoken(5, 110, 0.5))
    await say(line(3), spoken(5, 110, 0.5))
    await say(line(4, Priority.BIG), spoken(3, 190, 1.5))
    calm, big = page.of(Excitement)
    assert (calm.line_id, big.line_id) == (3, 4)
    assert calm.value < 0.1 < 0.4 < big.value


async def test_without_sound_nothing_is_played_or_waited_for(tmp_path):
    clock = ManualClock()
    page = FakeSink(clock)
    page.positions[1] = 0.0
    monitor = Monitor(page, SessionLog(tmp_path / "log", clock), sound=False)
    await monitor.send(AudioChunk(1, b"\0\0", 24000, last=True))
    await monitor.send(Status("feed", True, ""))
    assert monitor.position(1) is None
    assert not page.of(AudioChunk)
