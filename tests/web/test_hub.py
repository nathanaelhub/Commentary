import json

import pytest

from src.types import Excitement, LineState, Scoreboard, Status
from src.web.hub import Hub, TooSlowError
from tests.web.helpers import GAME, chunk, kinds, line, say, waiting


class Now:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value


@pytest.fixture
def now():
    return Now()


@pytest.fixture
def hub(now):
    hub = Hub(now=now)
    hub.begin(GAME)
    return hub


def listener(hub):
    """A tab with its sound on and nothing left unread."""
    tab = hub.join()
    say(hub, tab, type="listen", on=True)
    waiting(tab)
    return tab


def run_id(hub):
    snapshot, _sound = waiting(hub.join())
    return snapshot["run"]


def report(hub, tab, line_id, seconds):
    say(hub, tab, type="position", run=run_id(hub), line_id=line_id, seconds=seconds)


async def test_late_joiner_gets_transcript_not_old_audio(hub):
    listener(hub)
    await hub.send(line(1))
    await hub.send(LineState(1, "speaking"))
    await hub.send(chunk(1))
    await hub.send(Excitement(1, 0.6))
    await hub.send(Scoreboard(10, 8, 1, 285.0, confirmed=False))
    await hub.send(Status("feed", False, "The play feed is not answering."))

    late = hub.join()
    say(hub, late, type="listen", on=True)
    messages = waiting(late)

    assert "audio" not in kinds(messages)
    snapshot = messages[0]
    assert snapshot["type"] == "snapshot"
    assert snapshot["running"] is True
    assert snapshot["game"]["home"]["name"] == "Herons"
    [entry] = snapshot["lines"]
    assert (entry["text"], entry["state"], entry["excitement"]) == (
        "Velmont scores.",
        "speaking",
        0.6,
    )
    assert snapshot["scoreboard"]["confirmed"] is False
    assert snapshot["statuses"][0]["message"] == "The play feed is not answering."

    # The rest of a line that began before they joined would start mid-sentence.
    await hub.send(chunk(1, last=True))
    assert waiting(late) == []
    await hub.send(chunk(2))
    assert kinds(waiting(late)) == ["audio_start", "audio"]


async def test_audio_says_its_rate_first_and_its_end_last(hub):
    tab = listener(hub)
    await hub.send(chunk(258, b"\x01\x00\x02\x00", 24000))
    await hub.send(chunk(258, b"\x03\x00", 24000, last=True))
    assert waiting(tab) == [
        {"type": "audio_start", "line_id": 258, "sample_rate": 24000},
        b"\x02\x01\x00\x00\x01\x00\x02\x00",
        b"\x02\x01\x00\x00\x03\x00",
        {"type": "audio_end", "line_id": 258},
    ]


async def test_empty_last_chunk_only_ends_the_line(hub):
    tab = listener(hub)
    await hub.send(chunk(1))
    await hub.send(chunk(1, b"", last=True))
    assert kinds(waiting(tab)) == ["audio_start", "audio", "audio_end"]


async def test_cut_reaches_browser_before_next_line(hub):
    tab = listener(hub)
    await hub.send(line(1))
    await hub.send(chunk(1))
    await hub.send(chunk(1))
    await hub.send(LineState(1, "cut"))
    await hub.send(chunk(1))  # the voice may still be finishing a chunk
    await hub.send(line(2))
    await hub.send(chunk(2))

    messages = waiting(tab)
    # Audio of the cut line that had not left yet is not sent at all.
    assert kinds(messages) == ["line", "audio_start", "line_state", "line", "audio_start", "audio"]
    assert messages[2] == {"type": "line_state", "line_id": 1, "state": "cut"}


async def test_line_cut_before_its_first_sound_stays_silent(hub):
    tab = listener(hub)
    await hub.send(LineState(1, "cut"))
    await hub.send(chunk(1))
    assert "audio" not in kinds(waiting(tab))


async def test_position_is_none_without_listeners(hub):
    assert hub.position(1) is None
    reader = hub.join()  # connected, but its sound was never turned on
    assert hub.position(1) is None

    say(hub, reader, type="listen", on=True)
    assert hub.position(1) == 0.0
    await hub.send(chunk(1, bytes(96_000)))
    report(hub, reader, 1, 1.25)
    assert hub.position(1) == 1.25

    say(hub, reader, type="listen", on=False)
    assert hub.position(1) is None


async def test_closed_tab_is_not_a_listener(hub):
    tab = listener(hub)
    await hub.send(chunk(1))
    report(hub, tab, 1, 1.0)
    hub.leave(tab)
    assert hub.position(1) is None


async def test_silent_tab_stops_counting_until_it_speaks_again(hub, now):
    tab = listener(hub)
    await hub.send(chunk(1))
    now.value = 10.0
    assert hub.position(1) is None
    await hub.send(chunk(2))  # a laptop waking later must not hear this
    assert kinds(waiting(tab)) == ["audio_start", "audio"]

    say(hub, tab, type="alive")
    assert hub.position(3) == 0.0
    await hub.send(chunk(3))
    assert kinds(waiting(tab)) == ["audio_start", "audio"]


async def test_only_the_newest_listening_tab_gets_sound(hub):
    first = listener(hub)
    await hub.send(chunk(1))
    report(hub, first, 1, 0.5)
    waiting(first)
    second = listener(hub)

    assert waiting(first) == [{"type": "sound", "on": False, "elsewhere": True}]
    assert hub.position(1) is None  # nobody is hearing the rest of line 1
    await hub.send(chunk(1))
    await hub.send(chunk(2))
    assert waiting(first) == []
    assert kinds(waiting(second)) == ["audio_start", "audio"]
    report(hub, first, 2, 9.0)
    assert hub.position(2) == 0.0

    hub.leave(second)
    assert waiting(first) == [{"type": "sound", "on": False, "elsewhere": False}]


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        "3",
        "{}",
        '{"type": "position"}',
        '{"type": "position", "run": "RUN", "line_id": 1, "seconds": NaN}',
        '{"type": "position", "run": "RUN", "line_id": 1, "seconds": -1}',
        '{"type": "position", "run": "RUN", "line_id": 1, "seconds": "2"}',
        '{"type": "position", "run": "RUN", "line_id": [], "seconds": 2}',
        '{"type": "position", "run": "older", "line_id": 1, "seconds": 2}',
        "[" * 100_000,
    ],
)
async def test_nonsense_from_a_browser_is_ignored(hub, text):
    tab = listener(hub)
    await hub.send(chunk(1))
    hub.receive(tab, text.replace("RUN", run_id(hub)))
    assert hub.position(1) == 0.0


async def test_position_never_passes_the_sound_that_was_sent(hub):
    tab = listener(hub)
    await hub.send(chunk(1, bytes(96_000), 24000))
    report(hub, tab, 1, 10**400)
    assert hub.position(1) == 2.0


async def test_slow_browser_is_dropped_without_blocking_the_rest(hub):
    slow = listener(hub)
    for _ in range(200):
        await hub.send(chunk(1, bytes(100_000)))
    assert slow.too_slow.is_set()
    assert slow.waiting_bytes == 0
    assert hub.position(1) is None
    with pytest.raises(TooSlowError):
        await slow.next_message()

    other = listener(hub)
    await hub.send(chunk(2))
    assert kinds(waiting(other)) == ["audio_start", "audio"]


async def test_transcript_does_not_grow_without_limit(hub):
    for number in range(3000):
        await hub.send(line(number))
    snapshot = waiting(hub.join())[0]
    assert len(snapshot["lines"]) == 2000
    assert snapshot["lines"][-1]["id"] == 2999


async def test_rewritten_line_replaces_the_first_version(hub):
    await hub.send(line(1, "Velmont scores."))
    await hub.send(LineState(1, "queued"))
    await hub.send(line(1, "Herons basket."))
    [entry] = waiting(hub.join())[0]["lines"]
    assert (entry["text"], entry["state"]) == ("Herons basket.", "queued")


async def test_line_dropped_before_airing_leaves_the_transcript(hub):
    await hub.send(line(1))
    await hub.send(LineState(1, "dropped"))
    assert waiting(hub.join())[0]["lines"] == []


async def test_recovered_part_is_no_longer_a_problem(hub):
    tab = hub.join()
    waiting(tab)
    await hub.send(Status("voice", False, "The voice stopped."))
    await hub.send(Status("voice", True, "The voice is back."))
    assert [m["ok"] for m in waiting(tab)] == [False, True]
    assert [s["ok"] for s in waiting(hub.join())[0]["statuses"]] == [True]


async def test_new_game_starts_clean_and_keeps_the_listener(hub):
    tab = listener(hub)
    await hub.send(line(1))
    await hub.send(chunk(1))
    old_run = run_id(hub)
    hub.finish(silence=True)
    hub.begin(GAME)

    messages = waiting(tab)
    assert "audio" not in kinds(messages)
    assert messages[-1]["lines"] == []
    assert messages[-1]["run"] != old_run
    await hub.send(chunk(1))
    assert kinds(waiting(tab)) == ["audio_start", "audio"]
    say(hub, tab, type="position", run=old_run, line_id=1, seconds=3.0)
    assert hub.position(1) == 0.0


async def test_stop_silences_but_a_natural_end_lets_the_last_line_play(hub):
    tab = listener(hub)
    await hub.send(line(1))
    await hub.send(LineState(1, "speaking"))
    await hub.send(line(2))
    await hub.send(chunk(1))
    hub.finish()
    assert kinds(waiting(tab))[-2:] == ["audio", "ended"]
    assert hub.running is False

    hub.begin(GAME)
    await hub.send(line(1))
    await hub.send(LineState(1, "speaking"))
    await hub.send(line(2))
    await hub.send(chunk(1))
    hub.finish(silence=True)
    messages = waiting(tab)
    assert "audio" not in kinds(messages)
    assert messages[-1]["running"] is False
    assert [(e["id"], e["state"]) for e in messages[-1]["lines"]] == [(1, "cut")]
    await hub.send(chunk(1))
    assert waiting(tab) == []


async def test_messages_are_plain_json(hub):
    tab = hub.join()
    waiting(tab)
    await hub.send(line(1, source="recap", fact_ids=("run-8-0",)))
    [message] = waiting(tab)
    assert message == {
        "type": "line",
        "id": 1,
        "speaker": "play_by_play",
        "text": "Velmont scores.",
        "priority": 2,
        "play_keys": [12],
        "arrived_at": 100.0,
        "expires_at": 105.0,
        "source": "recap",
        "fact_ids": ["run-8-0"],
        "check": "Names and score match the play.",
        "play_texts": [],
        "facts": [],
        "state": "queued",
        "excitement": None,
    }
    assert json.dumps(message)
