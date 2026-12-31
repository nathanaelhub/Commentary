"""A whole invented game, with every line compared to what the feed said at the time.

The comparison reads the feed's own plays and never asks the booth, so a mistake in the
booth's view of the game can't hide itself.
"""

import random
import re

import pytest

from src.booth.booth import Booth
from src.booth.templates import sentences
from src.clock import ManualClock
from src.types import Priority, Status
from tests.booth.helpers import (
    FakeSink,
    FakeVoice,
    FakeWriter,
    NoWriter,
    ScriptedFeed,
    invented_game,
    invented_info,
    run,
)

INFO = invented_info()
ITEMS, TRUTH = invented_game()
START = TRUTH[0][0]
BIG_PLAYS = {
    "Kofi Larkspur makes running dunk",
    "Malik Thornbury makes alley oop dunk shot (Tobin Ashgrove assists)",
    "Tobin Ashgrove makes driving layup",
    "Elias Thornbury makes 26-foot three point jumper (Nico Vandermoor assists)",
    "Malik Thornbury makes driving layup",
    "Dario Velmont makes running dunk (Tobin Ashgrove assists)",
    "Elias Thornbury makes 26-foot three point jumper (Theo Castellane assists)",
    "Jonah Brightwater makes 15-foot pullup jump shot",
    "Soren Halloway makes 26-foot three point jumper (Dario Velmont assists)",
    "Elias Thornbury makes driving layup",
    "Dario Velmont makes 26-foot three point jumper (Malik Thornbury assists)",
}
SCORE = re.compile(r"(Herons|Comets) (\d+), (Herons|Comets) (\d+)")
CLOCK = re.compile(r"(?:(\d+) minutes? ?)?(?:(\d+) seconds?)?")


class ModelLike(FakeWriter):
    """Good lines, bad lines, slow lines and crashes, in a random but repeatable mix."""

    LINES = (
        "{scorer} with a beauty for the {team}, and it's good!",
        "Oh my, {scorer} gets it to go! {score}.",
        "{assister} finds {scorer}, and it falls!",
        "How about that, {assister} finds {scorer} for the bucket!",
        "{assister} scores off the feed from {scorer}!",
        "{assister} gets it to go! {score}.",
        "LeBron gets it to go for the {team}!",
        "Velmont gets it to go for the {team}!",
        "{scorer} makes it 99 to 98!",
        "{scorer} wins it for the {team}!",
        "{shooter} misses it.",
        "{shooter} buries it!",
        "{fouler} with the foul, and the whistle blows.",
        "{rebounder} on the glass for the {team}.",
        "{player_in} is in for {player_out}.",
        "{player_out} is in for {player_in}.",
        "{player} has {points} points {span}, and that's a fine night.",
        "{player} leads all scorers with {points} points.",
    )

    def __init__(self, seed, clock):
        super().__init__(self._line, clock)
        self._random = random.Random(seed)

    async def write(self, brief):
        self._delay = self._random.choice((0.3, 0.6, 1.2, 1.7))
        return await super().write(brief)

    def _line(self, brief):
        if self._random.random() < 0.05:
            return RuntimeError("busy")
        slots = [set(beat.slots) for beat in brief.beats]
        return tuple(
            self._random.choice(
                [x for x in self.LINES if set(re.findall(r"{(\w+)}", x)) <= known] or ["Nice."]
            )
            for known in slots
        )


async def call_game(writer=None, clock=None, voice=None):
    clock = clock or ManualClock(START)
    sink = FakeSink(clock)
    booth = Booth(
        ScriptedFeed(clock, ITEMS, INFO),
        writer(clock) if writer else NoWriter(),
        voice or FakeVoice(clock),
        sink,
        clock,
    )
    await run(clock, booth, 900)
    assert booth.scheduler.finished
    return booth, sink


def truth_at(moment):
    return next(plays for at, plays in reversed(TRUTH) if at <= moment)


def seen_before(moment):
    """Each play's texts so far. A line may be about a version the feed later changed."""
    texts = {}
    for at, plays in TRUTH:
        if at <= moment:
            for key, play in plays.items():
                texts.setdefault(key, []).append(play.text)
    return texts


def full_names(text):
    return {p.id for p in INFO.players.values() if f"{p.first} {p.last}" in text}


def spoken_people(text):
    """Who a line names. A bare "Thornbury" could be either man, so it is a failure."""
    assert not re.search(r"(?<!Malik )(?<!Elias )Thornbury", text), text
    people = {p.id for p in INFO.players.values() if p.last in text}
    return {i for i in people if INFO.players[i].last != "Thornbury" or i in full_names(text)}


def wrong_claims(at, line):
    """Reasons a spoken line does not match the feed at that moment."""
    plays, wrong = truth_at(at), []
    about = [plays[key] for key in line.play_keys]
    latest = max(plays.values(), key=lambda p: p.order)
    for one, a, two, b in SCORE.findall(line.text):
        said = {one: int(a), two: int(b)}
        real = [(p.home_score, p.away_score) for p in (*about, latest)]
        if (said["Herons"], said["Comets"]) not in real:
            wrong.append(f"score {said}")
    named = spoken_people(line.text)
    if line.play_keys:
        allowed = set().union(*(full_names(p.text) for p in about))
        wrong += [f"named {i}" for i in named - allowed]
        for play in about:
            doer = full_names(re.split(r" makes | misses ", play.text)[0])
            if play.scoring and not doer <= named:
                wrong.append(f"left out the scorer of {play.text}")
        assisters = {i for p in about for i in full_names(p.text.partition("(")[2])}
        for number in assisters & named if "steals" not in about[0].text else ():
            last = INFO.players[number].last
            if not re.search(rf"{last} finds|(?:from|by) (?:\w+ )?{last}", line.text):
                wrong.append(f"credited the passer {last}")
        for minutes, seconds in CLOCK.findall(line.text):
            if minutes or seconds:
                said = int(minutes or 0) * 60 + int(seconds or 0)
                if said not in [int(p.clock) for p in about if p.clock is not None]:
                    wrong.append(f"clock {said}")
    elif points := re.search(r"(\d+) points", line.text):
        if named:
            (player,) = named
            heard = [p for key, p in plays.items() if key not in TRUTH[0][1]]
            total = sum(p.points for p in heard if _scorer(p) == player)
        else:
            total = _unanswered(plays)
        if int(points[1]) != total:
            wrong.append(f"said {points[1]} points, not {total}")
    return wrong


def _scorer(play):
    return next(iter(full_names(play.text.partition(" makes ")[0])), None) if play.scoring else None


def _unanswered(plays):
    total, team = 0, None
    for play in sorted(plays.values(), key=lambda p: -p.order):
        if play.scoring:
            if team not in (None, play.team_id):
                break
            team, total = play.team_id, total + play.points
    return total


def assert_a_good_call(sink):
    aired = sink.aired()
    problems = [(line.text, w) for at, line in aired if (w := wrong_claims(at, line))]
    assert not problems

    for at, line in aired:
        assert line.expires_at is None or at < line.expires_at, line

    called = {
        text
        for at, line in aired
        for key in line.play_keys
        for text in seen_before(at)[key]
        if sink.states(line.id)[-1] == "done"
    }
    assert called >= BIG_PLAYS

    last_said = {}
    for at, line in aired:
        for sentence in sentences(line.text):
            assert at - last_said.get(sentence, -1e9) >= 300, sentence
            last_said[sentence] = at

    corrections = [line.text for _, line in aired if line.source == "correction"]
    assert any("Halloway" in t and "not Malik Thornbury" in t for t in corrections)
    assert any("Malik Thornbury" in t and "Comets 103, Herons 102" in t for t in corrections)


async def test_whole_game_from_templates():
    booth, sink = await call_game()
    assert_a_good_call(sink)
    assert booth.stats.template_share == 1.0
    corrections = [line.text for _, line in sink.aired() if line.source == "correction"]
    assert any("Herons 100, Comets 100" in text for text in corrections)
    scenes = [line for _, line in sink.aired()][:1]
    assert scenes[0].play_keys == () and "Comets 93, Herons 88" in scenes[0].text


@pytest.mark.parametrize("seed", range(8))
async def test_whole_game_with_an_unreliable_writer(seed):
    booth, sink = await call_game(lambda clock: ModelLike(seed, clock))
    assert_a_good_call(sink)
    assert booth.stats.model
    assert booth.stats.rejected
    assert "LeBron" not in " ".join(sink.said())


async def test_whole_game_with_a_slow_starting_voice():
    clock = ManualClock(START)
    _, sink = await call_game(clock=clock, voice=FakeVoice(clock, delay=0.8))
    assert_a_good_call(sink)


async def test_nothing_is_cut_that_was_big():
    _, sink = await call_game()
    for number, line in sink.lines.items():
        if line.priority == Priority.BIG:
            assert "cut" not in sink.states(number)


async def test_work_settles_before_the_clock_moves(monkeypatch):
    """ManualClock lets tasks take 50 turns at each instant. If the booth needed more, a
    larger allowance would give a different show."""
    _, usual = await call_game(lambda clock: ModelLike(3, clock))
    monkeypatch.setattr(ManualClock, "SETTLE_PASSES", 400)
    _, patient = await call_game(lambda clock: ModelLike(3, clock))
    assert usual.log == patient.log


async def test_feed_trouble_reaches_the_page():
    _, sink = await call_game()
    assert [s.message for s in sink.of(Status) if s.part == "feed"] == [
        "The feed took too long to answer.",
        "The feed sent nothing.",
    ]
