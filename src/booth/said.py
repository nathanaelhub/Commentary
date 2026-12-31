"""What listeners have been told, so it can be put right if the feed changes its mind."""

from dataclasses import dataclass, field, replace

from src.booth.beats import score_words
from src.booth.brief import SLOT, Beat, Brief, Draft
from src.booth.people import cast, spoken_name
from src.booth.state import GameState, Score
from src.types import Play


@dataclass(frozen=True, slots=True)
class Told:
    """The parts of a play that are worth a correction."""

    scoring: bool
    points: int
    team_id: int | None
    scorer_id: int | None  # None if it was called by team
    scorer: str = ""


@dataclass(frozen=True, slots=True)
class Said:
    plays: dict[int, Told] = field(default_factory=dict)
    score: tuple[int, Score] | None = None  # the last score spoken, and the play it followed

    def after(self, brief: Brief, draft: Draft, state: GameState) -> "Said":
        """This record once a line has gone out."""
        told = {key: _told(state.play(key), state) for key in brief.play_keys if state.play(key)}
        said = replace(self, plays=self.plays | told)
        for text, beat in zip(draft.texts, brief.beats, strict=True):
            if "score" in SLOT.findall(text):
                key = beat.key if beat.key is not None else state.latest_key
                said = replace(said, score=(key, state.score_of(key)))
        return said

    def wrong_plays(self, state: GameState) -> list[int]:
        return [k for k, told in self.plays.items() if _differs(told, state.play(k), state)]

    def score_is_wrong(self, state: GameState) -> bool:
        if self.score is None or not state.confirmed:
            return False
        key, score = self.score
        return state.score_of(key) not in (None, score)

    def corrected(self, state: GameState) -> "Said":
        """This record once everything wrong in it has been put right aloud."""
        plays = {k: _told(p, state) for k in self.plays if (p := state.play(k))}
        score = (state.latest_key, state.score) if self.score and state.score else None
        return Said(plays, score)


def correction_options(said: Said, state: GameState) -> list[tuple[Beat, list[str]]]:
    """What to say for each thing that needs putting right. Empty if nothing does."""
    wrong = said.wrong_plays(state)
    parts = [_play_correction(said.plays[key], state.play(key), state) for key in wrong]
    if (parts or said.score_is_wrong(state)) and state.confirmed and state.score:
        slots = {"score": score_words(state.score, state.info)}
        texts = ["The score is {score}.", "That leaves it {score}.", "The score stands at {score}."]
        if not parts:
            texts = ["Correction on the score, {score}.", "A correction, the score is {score}."]
        parts.append((_beat(slots), texts))
    return parts


def _told(play: Play, state: GameState) -> Told:
    scorer = cast(play, state.info).get("scorer") if play.scoring else None
    return Told(
        play.scoring,
        play.points,
        play.team_id,
        scorer.id if scorer else None,
        spoken_name(scorer, state.info) if scorer else "",
    )


def _differs(told: Told, play: Play | None, state: GameState) -> bool:
    if play is None:
        return told.scoring
    now = _told(play, state)
    if not told.scoring and not now.scoring:
        return False
    named_wrongly = told.scorer_id is not None and told.scorer_id != now.scorer_id
    other = (told.scoring, told.points, told.team_id) != (now.scoring, now.points, now.team_id)
    return named_wrongly or other


def _play_correction(told: Told, play: Play | None, state: GameState) -> tuple[Beat, list[str]]:
    teams = {t.id: t.name for t in (state.info.home, state.info.away)}
    slots = {"old": told.scorer} if told.scorer else {}
    if told.team_id in teams:
        slots["old_team"] = teams[told.team_id]
    if play is None or not play.scoring:
        return _beat(slots), [
            "Correction, the earlier basket by {old} does not count.",
            "A correction, the earlier score by {old} has been taken off the board.",
            "Correction, an earlier basket by the {old_team} does not count.",
            "A correction, an earlier score by the {old_team} has been taken off the board.",
        ]
    now = _told(play, state)
    if now.scorer:
        slots["scorer"] = now.scorer
    if now.team_id in teams:
        slots["team"] = teams[now.team_id]
    if told.scoring and told.scorer_id not in (None, now.scorer_id):
        texts = [
            "Correction, the earlier score belongs to {scorer}, not {old}.",
            "A correction, {scorer} made that earlier score, not {old}.",
            "Correction, the earlier score belongs to the {team}, but not to {old}.",
        ]
    elif told.scoring and told.points != now.points:
        slots["worth"] = f"{now.points} point{'' if now.points == 1 else 's'}"
        texts = [
            "Correction, the earlier basket by {scorer} counts for {worth}.",
            "Correction, the earlier basket by the {team} counts for {worth}.",
        ]
    else:
        texts = [
            "Correction, the earlier shot by {scorer} counts.",
            "A correction, {scorer} did score on that earlier shot.",
            "Correction, an earlier score belongs to the {team}.",
            "A correction, an earlier score goes to the {team}.",
        ]
    return _beat(slots), texts


def _beat(slots: dict[str, str]) -> Beat:
    return Beat("correction", slots, claims=frozenset({"correction", "recap"}))
