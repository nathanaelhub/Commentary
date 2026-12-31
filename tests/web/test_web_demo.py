import asyncio

from src.clock import ManualClock
from src.types import AudioChunk, Excitement, Line, LineState, Scoreboard, Status
from src.web.demo import Demo, tone
from src.web.hub import Hub


class RecordingHub(Hub):
    def __init__(self):
        super().__init__()
        self.sent = []

    async def send(self, item):
        self.sent.append(item)
        await super().send(item)


async def test_demo_shows_everything_the_page_can_show():
    hub, clock = RecordingHub(), ManualClock()
    demo = Demo(hub, clock)
    [game, *_] = await demo.list_games()
    hub.begin(game)
    await demo.start(game.game_id)
    await clock.run_for(180)

    assert not hub.running  # it ended by itself
    kinds = {type(item) for item in hub.sent}
    assert kinds == {AudioChunk, Excitement, Line, LineState, Scoreboard, Status}
    states = {item.state for item in hub.sent if isinstance(item, LineState)}
    assert states == {"queued", "speaking", "done", "cut", "dropped"}
    assert {i.confirmed for i in hub.sent if isinstance(i, Scoreboard)} == {True, False}
    failed = {item.part for item in hub.sent if isinstance(item, Status) and not item.ok}
    mended = {item.part for item in hub.sent if isinstance(item, Status) and item.ok}
    assert failed == mended == {"feed", "writer", "voice"}


async def test_demo_stops_at_once():
    hub, clock = RecordingHub(), ManualClock()
    demo = Demo(hub, clock)
    hub.begin((await demo.list_games())[0])
    await demo.start(1)
    await clock.run_for(3)
    await demo.stop()
    sent = len(hub.sent)
    await clock.run_for(60)
    assert len(hub.sent) == sent
    await asyncio.wait_for(demo.stop(), 1)  # harmless twice


def test_tone_is_the_right_length():
    assert len(b"".join(tone(1.5, 220, 24000))) == 1.5 * 24000 * 2
