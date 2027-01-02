"""The booth as a whole, on a clock that moves only when told."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from src.booth.booth import Booth
from src.booth.brief import Draft
from src.clock import ManualClock
from src.types import LineState, Priority, Scoreboard, Status
from tests.booth.helpers import (
    INFO,
    FakeSink,
    FakeVoice,
    FakeWriter,
    NoWriter,
    ScriptedFeed,
    basket,
    batch,
    changed,
    dunk,
    new,
    play,
    removed,
    run,
)

THREE = "Dario Velmont makes three point jumper"
TOBIN_THREE = "Tobin Ashgrove makes three point jumper"


class Show:
    def __init__(self, *items, writer=None, info=None, voice=None, stay_open=0.0):
        self.clock = ManualClock()
        self.sink = FakeSink(self.clock)
        self.voice = voice or FakeVoice(self.clock)
        options = {"info": info} if info else {}
        feed = ScriptedFeed(self.clock, items, stay_open=stay_open, **options)
        self.writer = writer or NoWriter()
        self.booth = Booth(feed, self.writer, self.voice, self.sink, self.clock)

    async def go(self, length=60.0):
        await run(self.clock, self.booth, length)
        return self.sink.said()

    def sources(self):
        return [line.source for _, line in self.sink.aired()]


async def test_a_checked_line_from_the_writer_is_spoken():
    show = Show(batch(new(1, dunk(2, 0)), at=1.0), writer=FakeWriter("{scorer} slams it home!"))
    assert await show.go() == ["Velmont slams it home!"]
    ((_, line),) = show.sink.aired()
    assert (line.source, line.priority, line.play_keys) == ("model", Priority.BIG, (1,))
    assert (line.arrived_at, line.expires_at) == (1.0, 9.0)
    assert show.booth.stats.template_share == 0.0


@pytest.mark.parametrize("bad", ["LeBron slams it home!", "{scorer} slams it, up by twelve!", ""])
async def test_a_rejected_line_becomes_a_template(bad):
    show = Show(batch(new(1, dunk(2, 0))), writer=FakeWriter(bad))
    (said,) = await show.go()
    assert "Velmont" in said and "LeBron" not in said and "twelve" not in said
    assert show.sources() == ["template"]
    assert show.booth.stats.template_share == 1.0
    assert sum(show.booth.stats.rejected.values()) == 1
    assert not show.sink.of(Status)  # a rejected line is not a failure


async def test_slow_writer_uses_template():
    show = Show(batch(new(1, dunk(2, 0))))
    show.booth.writer = FakeWriter("{scorer} slams it home!", show.clock, delay=1.6)
    await show.go()
    ((at, line),) = show.sink.aired()
    assert (at, line.source) == (1.5, "template")
    assert [(s.part, s.ok) for s in show.sink.of(Status)] == [("writer", False)]


async def test_writer_failure_and_recovery_are_both_told():
    answers = iter([RuntimeError("sk-ant-secret"), "Oh my, {scorer} jams it!"])
    show = Show(
        batch(new(1, dunk(2, 0)), at=0.0),
        batch(new(2, dunk(4, 0, clock=200.0)), at=9.0),
        writer=FakeWriter(lambda brief: next(answers)),
    )
    await show.go(15.0)
    told = show.sink.of(Status)
    assert [(s.part, s.ok) for s in told] == [("writer", False), ("writer", True)]
    assert "secret" not in told[0].message
    assert show.sources() == ["template", "model"]


async def test_expired_big_play_becomes_recap():
    events = [
        batch(new(1, dunk(2, 0)), at=0.0),
        batch(new(2, dunk(4, 0, text="Tobin Ashgrove makes dunk", clock=290.0)), at=0.5),
        batch(new(3, dunk(6, 0, text="Malik Thornbury makes dunk", clock=280.0)), at=1.0),
    ]
    show = Show(*events)
    show.voice = show.booth.scheduler.voice = SlowVoice(show.clock, 9.0)
    said = await show.go()
    assert len(said) == 2
    assert said[1].startswith("Moments ago")
    assert "Ashgrove" in said[1] and "Malik Thornbury" in said[1]
    line = show.sink.aired()[1][1]
    assert (line.source, line.play_keys, line.expires_at) == ("recap", (2, 3), None)


class SlowVoice(FakeVoice):
    """Every line lasts as long as it is told to."""

    def __init__(self, clock, length):
        super().__init__(clock)
        self._length = length

    async def stream(self, line):
        async for chunk in super().stream(line):
            size = 0 if chunk.last else int(self._length * chunk.sample_rate)
            yield type(chunk)(chunk.line_id, bytes(size), chunk.sample_rate, chunk.last)


async def test_batch_line_names_every_big_play():
    events = [
        new(1, dunk(2, 0, order=1, clock=300.0)),
        new(2, play("Tobin Ashgrove personal foul", "Personal Foul", order=2, clock=290.0)),
        new(3, dunk(4, 0, text="Malik Thornbury makes dunk", order=3, clock=280.0)),
    ]
    (said,) = await Show(batch(*events)).go()
    assert "Velmont" in said and "Malik Thornbury" in said


async def test_changed_play_rewrites_unspoken_line():
    first = basket(5, 0, 3, THREE, clock=280.0)
    fixed = basket(5, 0, 3, TOBIN_THREE, clock=280.0)
    show = Show(
        batch(new(1, dunk(2, 0)), at=0.0),
        batch(new(2, first), at=0.2),
        batch(changed(2, fixed, first), at=1.0),
        writer=FakeWriter(lambda b: "{scorer} drains the triple!" if b.play_keys == (2,) else LONG),
    )
    said = await show.go(20.0)
    assert said[1:] == ["Ashgrove drains the triple!"]
    states = [s for s in show.sink.of(LineState) if s.state == "dropped"]
    assert len(states) == 1


LONG = "{scorer} throws it down, oh my, what a big slam!"


async def test_a_play_removed_before_it_airs_is_never_mentioned():
    gone = basket(5, 0, 3, TOBIN_THREE, clock=280.0)
    show = Show(
        batch(new(1, dunk(2, 0)), at=0.0),
        batch(new(2, gone), at=0.2),
        batch(removed(2, gone), at=1.0),
        writer=FakeWriter(lambda b: LONG if b.play_keys == (1,) else "{scorer} from downtown!"),
    )
    assert len(await show.go(6.0)) == 1


async def test_a_play_changed_while_the_writer_works_is_called_right():
    first, fixed = basket(3, 0, 3, THREE), basket(3, 0, 3, TOBIN_THREE)
    show = Show(batch(new(1, first), at=0.0), batch(changed(1, fixed, first), at=0.5))
    show.booth.writer = FakeWriter("{scorer} drains the triple!", show.clock, delay=1.0)
    (said,) = await show.go(5.0)
    assert "Ashgrove" in said and "Velmont" not in said


async def test_changed_scorer_after_airing_is_corrected_aloud():
    first, fixed = basket(3, 0, 3, THREE), basket(3, 0, 3, TOBIN_THREE)
    show = Show(batch(new(1, first), at=0.0), batch(changed(1, fixed, first), at=20.0))
    said = await show.go(30.0)
    corrections = [line for _, line in show.sink.aired() if line.source == "correction"]
    assert len(corrections) == 1
    assert "Ashgrove, not Velmont" in corrections[0].text
    assert said[-1] == corrections[0].text


async def test_changed_assist_after_airing_is_not_spoken():
    first = dunk(2, 0, text="Dario Velmont makes dunk (Tobin Ashgrove assists)")
    fixed = dunk(2, 0, text="Dario Velmont makes dunk (Malik Thornbury assists)")
    show = Show(batch(new(1, first), at=0.0), batch(changed(1, fixed, first), at=5.0))
    await show.go(10.0)
    assert "correction" not in show.sources()


async def test_overturned_basket_is_corrected_with_the_score():
    first = basket(2, 0)
    second = basket(5, 0, 3, TOBIN_THREE, clock=280.0)
    show = Show(
        batch(new(1, first), at=0.0),
        batch(new(2, second), at=6.0),
        batch(removed(2, second), at=20.0),
    )
    await show.go(30.0)
    (correction,) = [line.text for _, line in show.sink.aired() if line.source == "correction"]
    assert "Ashgrove" in correction and "Herons 2, Comets 0" in correction


async def test_a_corrected_score_is_said_once():
    first, second = basket(1, 0, 2), basket(3, 0, clock=280.0)
    fixed = basket(2, 0)
    show = Show(
        batch(new(1, first), at=0.0),
        batch(new(2, second), at=6.0),
        # The feed only reports the first play affected, but its list has every new score.
        replace(
            batch(changed(1, fixed, first), at=20.0),
            plays=((1, fixed), (2, basket(4, 0, clock=280.0))),
        ),
    )
    await show.go(60.0)
    corrections = [line.text for _, line in show.sink.aired() if line.source == "correction"]
    assert len(corrections) == 1
    assert "Herons 4, Comets 0" in corrections[0]


async def test_a_wrong_scorer_put_right_before_the_correction_airs_is_left_alone():
    first, wrong = basket(3, 0, 3, THREE), basket(3, 0, 3, TOBIN_THREE)
    show = Show(
        batch(new(1, first), at=0.0),
        batch(new(2, dunk(5, 0, clock=280.0)), at=9.0),
        batch(changed(1, wrong, first), at=10.0),
        batch(changed(1, first, wrong), at=11.0),
        writer=FakeWriter(lambda b: LONG if b.play_keys == (2,) else "{scorer} hits the triple!"),
    )
    await show.go(20.0)
    assert "correction" not in show.sources()


async def test_unconfirmed_score_is_not_spoken():
    plays = [basket(2 * i, 0, order=i, clock=600.0 - i) for i in range(1, 9)]
    items = [batch(new(i, p), at=i * 9.0, confirmed=False) for i, p in enumerate(plays, 1)]
    show = Show(*items, stay_open=30.0)
    said = await show.go(120.0)
    assert len(said) == 8
    assert not [text for text in said if "Herons 1" in text or "Comets 0" in text]
    boards = show.sink.of(Scoreboard)
    assert boards[-1].home == 16 and not any(b.confirmed for b in boards)


async def test_scoreboard_follows_the_feed():
    show = Show(batch(new(1, basket(2, 0))), batch(new(2, basket(4, 0, clock=280.0)), at=3.0))
    await show.go()
    assert show.sink.of(Scoreboard) == [
        Scoreboard(2, 0, 1, 300.0, True),
        Scoreboard(4, 0, 1, 280.0, True),
    ]


async def test_filler_after_six_seconds_of_silence():
    plays = [basket(2 * i, 0, order=i, clock=600.0 - i) for i in range(1, 5)]
    events = [new(i, p) for i, p in enumerate(plays, 1)]
    show = Show(batch(*events), stay_open=20.0)
    await show.go(20.0)
    first, second = show.sink.aired()[:2]
    ended = next(at for at, i in show.sink.log if i == LineState(first[1].id, "done"))
    assert second[0] == pytest.approx(ended + 6.0, abs=0.01)
    assert (second[1].speaker, second[1].priority) == ("colour", Priority.FILLER)
    assert second[1].fact_ids


async def test_filler_not_yet_spoken_is_dropped_when_a_play_arrives():
    plays = [basket(2 * i, 0, order=i, clock=600.0 - i) for i in range(1, 5)]
    events = [new(i, p) for i, p in enumerate(plays, 1)]
    quiet = Show(batch(*events), stay_open=20.0)
    await quiet.go(20.0)
    filler_at = quiet.sink.aired()[1][0]

    late = batch(new(9, dunk(10, 0, clock=500.0)), at=filler_at + 0.5)
    show = Show(batch(*events), late, stay_open=2.0)
    # The filler is still being written when the dunk arrives.
    slow = FakeWriter("Nice.", show.clock, delay=1.0)
    fast = NoWriter()
    show.booth.writer = SimpleNamespace(
        write=lambda b: (slow if b.priority == Priority.FILLER else fast).write(b)
    )
    await show.go(filler_at + 8.0)
    assert [line.priority for _, line in show.sink.aired()] == [Priority.NORMAL, Priority.BIG]


async def test_snapshot_is_one_scene_setting_line():
    events = [new(i, dunk(2 * i, 0, order=i, clock=600.0 - i)) for i in range(1, 9)]
    show = Show(batch(*events, snapshot=True), stay_open=3.0)
    (said,) = await show.go(5.0)
    assert "Comets" in said and "Herons 16, Comets 0" in said and "Velmont" not in said


async def test_pregame_notes_are_checked_and_stop_when_play_begins():
    notes = [
        Draft(("Tonight the {away} visit the {home}.",), ("matchup",)),
        Draft(("The {home} have not lost in 9 games.",), ("matchup",)),
        Draft(("The {home} host the {away}, and we're glad to have you.",), ("matchup",)),
    ]
    show = Show(
        batch(new(1, dunk(2, 0)), at=1.0),
        info=replace(INFO, state="pre"),
        writer=FakeWriter("{scorer} slams it home!", notes=notes),
    )
    said = await show.go(20.0)
    assert said == ["Tonight the Comets visit the Herons.", "Velmont slams it home!"]


async def test_failed_pregame_notes_do_not_block_start():
    writer = FakeWriter("{scorer} slams it home!", notes=RuntimeError("down"))
    show = Show(batch(new(1, dunk(2, 0)), at=5.0), info=replace(INFO, state="pre"), writer=writer)
    assert await show.go(20.0) == ["Velmont slams it home!"]


async def test_feed_trouble_is_passed_on_and_a_crash_ends_the_show_in_words():
    trouble = Status("feed", False, "The feed is slow.")
    show = Show((1.0, trouble), (2.0, RuntimeError("key=secret")))
    await show.go(10.0)
    told = show.sink.of(Status)
    assert told[0] == trouble
    assert (told[1].part, told[1].ok) == ("feed", False)
    assert "secret" not in told[1].message


async def test_a_big_play_survives_a_broken_voice():
    show = Show(
        batch(new(1, dunk(2, 0)), at=0.0),
        batch(new(2, play("Dario Velmont traveling", "Traveling", clock=200.0)), at=15.0),
        stay_open=20.0,
    )
    show.voice.broken = True

    async def mend():
        await show.clock.sleep(12.0)
        show.voice.broken = False

    task = asyncio.create_task(mend())
    await show.go(40.0)
    await task
    finished = [i for i, line in show.sink.lines.items() if show.sink.states(i)[-1] == "done"]
    assert any(1 in show.sink.lines[i].play_keys for i in finished)
    assert [s.ok for s in show.sink.of(Status) if s.part == "voice"] == [False, True]


async def test_the_show_ends_even_if_the_voice_never_comes_back():
    show = Show(batch(new(1, dunk(2, 0))))
    show.voice.broken = True
    task_done = await show.go(60.0)
    assert task_done is not None
    assert show.booth.scheduler.finished
