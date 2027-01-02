"""Ready-made lines, for when the writer is slow, down or rejected.

They go through the same check as the writer's lines, so a template that does not suit
a play (a "from downtown" for a layup, say) is simply skipped.
"""

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace

from src.booth.beats import play_beat
from src.booth.brief import SLOT, Beat, Brief, Draft
from src.booth.check import check
from src.booth.plays import SCORES
from src.booth.state import GameState
from src.types import Priority

NO_REPEAT_SECONDS = 300.0
LONG_AGO_SECONDS = 45.0
MOST_IN_A_RECAP = 3

_ANY_BASKET = (
    "{scorer} hits it at the buzzer!",
    "{scorer} beats the clock, and it's good!",
    "{scorer} scores with {clock} left in the {period}!",
    "{scorer} gets it to go with {clock} left!",
    "The {team} score with {clock} left in the {period}!",
    "{scorer} scores in the {period}.",
    "The {team} score in the {period}.",
)
TEMPLATES = {
    "dunk": (
        "Throwdown! {scorer} slams it home!",
        "{scorer} throws it down off the feed from {assister}!",
        "{assister} finds {scorer}, and it's a big slam!",
        "{scorer} hammers it home for the {team}!",
        "What a dunk by {scorer}!",
        "The {team} throw it down!",
        "A big dunk for the {team}!",
        *_ANY_BASKET,
    ),
    "three": (
        "From downtown! {scorer} drains the triple!",
        "{scorer} from deep... bang!",
        "{assister} finds {scorer}, and the triple is good!",
        "{scorer} buries it from long range!",
        "The {team} hit from downtown!",
        "A triple for the {team}!",
        *_ANY_BASKET,
    ),
    "layup": (
        "{scorer} lays it in for the {team}.",
        "{scorer} gets the layup to go.",
        "{scorer} with the layup, set up by {assister}.",
        "The layup is good for {scorer}.",
        "The {team} lay it in.",
        "A layup for the {team}, and it's good.",
        *_ANY_BASKET,
    ),
    "jumper": (
        "{scorer} knocks down the jumper.",
        "The jumper is good from {scorer}.",
        "{scorer} hits the jumper off the pass from {assister}.",
        "{scorer} with the jumper for the {team}, good.",
        "The {team} hit the jumper.",
        "A jumper for the {team}, and it's good.",
        *_ANY_BASKET,
    ),
    "basket": (
        "{scorer} with the bucket for the {team}.",
        "{scorer} scores for the {team}.",
        "{scorer} gets it to go.",
        "The {team} get a basket.",
        "A bucket for the {team}.",
        *_ANY_BASKET,
    ),
    "free_throw": (
        "{scorer} makes the free throw.",
        "The free throw is good from {scorer}.",
        "{scorer} at the line, and it's good.",
        "{scorer} knocks it down from the line.",
        "The {team} make the free throw.",
        "The free throw is good for the {team}.",
        "{scorer} makes a free throw in the {period}.",
        "The {team} make a free throw in the {period}.",
        "{scorer} hits the free throw with {clock} left.",
    ),
    "miss": (
        "{shooter} misses.",
        "{shooter} can't get it to go.",
        "No good from {shooter}.",
        "{shooter} misses the jumper.",
        "{shooter} misses from downtown.",
        "{shooter} misses at the rim.",
        "The {team} miss.",
        "No good for the {team}.",
        "The {team} can't get it to go.",
        "{shooter} misses with {clock} left.",
        "The {team} miss with {clock} left.",
    ),
    "missed_free_throw": (
        "{shooter} misses the free throw.",
        "The free throw is off the mark from {shooter}.",
        "{shooter} at the line, no good.",
        "The {team} miss the free throw.",
        "The free throw is no good for the {team}.",
        "The {team} can't get the free throw to go.",
        "{shooter} misses the free throw with {clock} left.",
        "The {team} miss a free throw with {clock} left.",
    ),
    "block": (
        "Rejected! {blocker} blocks {shooter}!",
        "{blocker} with the block for the {team}!",
        "{blocker} swats it away!",
        "The {team} block the shot!",
        "Blocked! The {team} send it back!",
        "A block for the {team}!",
        "Rejected!",
        "Blocked with {clock} left!",
        "The shot is blocked.",
        "{blocker} with a block in the {period}!",
    ),
    "turnover": (
        "Picked off! {stealer} takes it from {loser}!",
        "{stealer} with the steal!",
        "{stealer} comes up with the takeaway.",
        "{loser} turns it over.",
        "{loser} gives it away.",
        "{loser} is called for the travel.",
        "The {team} turn it over.",
        "A turnover by the {team}.",
        "The {team} give it away.",
        "{stealer} with the steal, {clock} left in the {period}.",
        "{loser} turns it over with {clock} left.",
        "The {team} turn it over with {clock} left.",
    ),
    "foul": (
        "The whistle blows, foul on {fouler}.",
        "Foul called on {fouler}.",
        "{fouler} is called for the foul.",
        "A foul on the {team}.",
        "The whistle blows, and the foul is on the {team}.",
        "The {team} are called for the foul.",
        "Foul on {fouler} with {clock} left.",
        "Foul on the {team} with {clock} left.",
    ),
    "rebound": (
        "{rebounder} with the rebound.",
        "{rebounder} pulls it off the glass.",
        "Rebound, {rebounder}.",
        "{rebounder} grabs the board for the {team}.",
        "{rebounder} on the offensive glass.",
        "The {team} get the rebound.",
        "Rebound, {team}.",
        "The {team} pull it off the glass.",
    ),
    "substitution": (
        "{player_in} checks in for {player_out}.",
        "{player_in} comes in for the {team}.",
        "Substitution, {player_in} for {player_out}.",
        "{player_in} is in for {player_out}.",
        "{player_out} checks out for the {team}.",
        "{player_out} takes a seat.",
        "{player_out} heads to the bench.",
        "A change for the {team}.",
        "Substitution for the {team}.",
        "The {team} go to the bench.",
    ),
    "timeout": (
        "Timeout, {team}.",
        "The {team} call a timeout.",
        "The {team} want to talk it over.",
        "Timeout on the floor.",
        "We have a timeout.",
        "Time is called.",
        "The {team} take a timeout with {clock} left.",
    ),
    "period_end": (
        "That's the end of the {period}.",
        "The {period} comes to an end.",
        "The horn sounds on the {period}.",
        "And that's the half.",
    ),
    "game_end": (
        "That's the final! The {winner} beat the {beaten}, and {hero} has the game winner!",
        "It's over! The {winner} win it on the game winner from {hero}!",
        "That's the final! The {winner} beat the {beaten}.",
        "It's over! The {winner} win it.",
        "And that's the end of the game.",
        "That's the final whistle.",
    ),
    "scene": (
        "Welcome in. It's the {away} and the {home}, {clock} to go in the {period}.",
        "Welcome in. It's the {away} and the {home} in the {period}.",
    ),
    "fact_lead": (
        "The {leader} lead it. {score}.",
        "The {leader} are in front. It's {score}.",
        "It's {score}, and the {leader} have the edge.",
        "The {leader} are on top at {score}.",
    ),
    "fact_tied": (
        "We're tied. {score}.",
        "All square, {score}.",
        "It's a tied game, {score}.",
    ),
    "fact_clock": (
        "{clock} to go in the {period}.",
        "We have {clock} left in the {period}.",
    ),
    "fact_points": (
        "{player} has {points} points {span}.",
        "That's {points} points {span} for {player}.",
        "{points} points for {player} {span}.",
    ),
    "fact_fouls": (
        "{player} has {fouls} fouls.",
        "{player} is up to {fouls} fouls.",
    ),
    "fact_run": (
        "The {team} have scored the last {points} points.",
        "That's a {points} to nothing run for the {team}.",
    ),
    "fact_drought": (
        "The {team} have not scored for {drought}.",
        "It has been {drought} without a point for the {team}.",
    ),
    "fact_lead_changes": (
        "That's {changes} lead changes {span}.",
        "We have had {changes} lead changes {span}.",
    ),
}

RECAPS = {
    "dunk": (
        "{scorer} threw it down for the {team}",
        "{scorer} dunked it",
        "the {team} threw it down",
        "the {team} dunked it",
    ),
    "three": (
        "{scorer} hit a triple for the {team}",
        "{scorer} hit from downtown",
        "the {team} hit a triple",
        "the {team} hit from downtown",
    ),
    "layup": ("{scorer} made a layup for the {team}", "the {team} made a layup"),
    "jumper": ("{scorer} hit a jumper for the {team}", "the {team} hit a jumper"),
    "basket": ("{scorer} scored for the {team}", "the {team} scored"),
    "free_throw": ("{scorer} made a free throw", "the {team} made a free throw"),
    "period_end": ("we came to the end of the {period}",),
    "game_end": (
        "the {winner} won it, {score}",
        "we came to the end of the game",
    ),
}
_RECAP_ENDINGS = (
    " to take the lead.",
    " to tie the game.",
    ".",
    " with {clock} left in the {period}.",
)
_FIRST = ("Moments ago, ", "Moments ago in the {period}, ")
_FIRST_LONG_AGO = ("Earlier, ", "Earlier in the {period}, ")
_THEN = ("Then ", "And then ")


@dataclass(frozen=True, slots=True)
class Phrase:
    """A checked line, ready to speak."""

    text: str
    reason: str
    draft: Draft
    brief: Brief


class Phrasebook:
    """Picks templates, and remembers every sentence so none comes round too soon."""

    def __init__(self) -> None:
        self._said: dict[str, float] = {}
        self._turns: Counter[str] = Counter()

    def repeats(self, text: str, now: float) -> bool:
        return any(now - self._said.get(s, -1e18) < NO_REPEAT_SECONDS for s in sentences(text))

    def remember(self, text: str, now: float) -> None:
        self._said |= dict.fromkeys(sentences(text), now)

    def compose(self, brief: Brief, state: GameState, now: float) -> Phrase | None:
        """None if nothing fits. A big play may repeat a sentence rather than be lost."""
        return self.pick(brief, state, now, [self._live(beat) for beat in brief.beats])

    def recap(
        self, keys: list[int], state: GameState, now: float, happened_at: float
    ) -> Phrase | None:
        """One line in the past tense for big plays that waited too long."""
        wanted = set(keys)
        beats = [
            replace(beat, claims=beat.claims | {"recap"})
            for key, _ in state.plays()
            if key in wanted and (beat := play_beat(state, key, current=False))
        ]
        beats = [b for b in beats if b.kind in RECAPS][-MOST_IN_A_RECAP:]
        if not beats:
            return None
        first = _FIRST if now - happened_at < LONG_AGO_SECONDS else _FIRST_LONG_AGO
        options = [_past(beat, _THEN if i else first) for i, beat in enumerate(beats)]
        brief = Brief(tuple(beats), Priority.BIG, "play_by_play", happened_at, None)
        return self.pick(brief, state, now, options)

    def pick(
        self, brief: Brief, state: GameState, now: float, options: list[list[str]]
    ) -> Phrase | None:
        """The first option for each beat that passes the check and is not a repeat."""
        chosen: list[str] = []
        used: set[str] = set()
        for beat, texts in zip(brief.beats, options, strict=True):
            alone = replace(brief, beats=(beat,))
            ids = (beat.fact_id,) if beat.fact_id else ()
            spare = None
            for text in texts:
                result = check(Draft((text,), ids), alone, state)
                if not result.ok:
                    continue
                spare = spare or text
                if not self.repeats(result.text, now) and not used & set(sentences(result.text)):
                    used |= set(sentences(result.text))
                    break
            else:
                must_say = brief.priority == Priority.BIG or beat.kind == "game_end"
                if spare is None or not must_say:
                    return None
                text = spare
            chosen.append(text)
            self._turns[beat.kind] += 1
        fact_ids = tuple(b.fact_id for b in brief.beats if b.fact_id)
        draft = Draft(tuple(chosen), fact_ids)
        result = check(draft, brief, state)
        if not result.ok:
            return None
        self.remember(result.text, now)
        return Phrase(result.text, result.reason, draft, brief)

    def _live(self, beat: Beat) -> list[str]:
        """Best ending first, and a different opening each time."""
        heads = [t for t in TEMPLATES[beat.kind] if _fits(t, beat)]
        turn = self._turns[beat.kind] % len(heads) if heads else 0
        if beat.kind not in ("scene", "game_end"):  # those are written best first
            heads = heads[turn:] + heads[:turn]
        return [head + tail for tail in _tails(beat) if _fits(tail, beat) for head in heads]


def sentences(text: str) -> list[str]:
    return [s.lower() for s in re.split(r"[.!?]+(?:\s+|$)", text) if s]


def _fits(text: str, beat: Beat) -> bool:
    return set(SLOT.findall(text)) <= beat.slots.keys()


def _tails(beat: Beat) -> Iterator[str]:
    if "takes_lead" in beat.claims:
        yield from (" The {team} take the lead! {score}.", " The {team} go ahead, {score}!")
        yield from (" And the {team} are in front, {score}!", " The {team} take the lead!")
        yield " And that puts the {team} in front!"
    if "ties" in beat.claims and beat.kind in SCORES:
        yield from (" We're all tied up! {score}.", " That ties it, {score}!")
        yield " And that ties it!"
    if beat.kind == "game_end" and "score" in beat.slots:
        yield " The final score, {score}."
    if "score" in beat.slots and beat.kind != "fact_lead" and beat.kind != "fact_tied":
        yield from (" {score}.", " It's {score}.", " That makes it {score}.")
    yield ""


def _past(beat: Beat, openings: tuple[str, ...]) -> list[str]:
    return [
        opening + body + ending
        for ending in _RECAP_ENDINGS
        for opening in openings
        for body in RECAPS[beat.kind]
        if _fits(opening + body + ending, beat)
    ]
