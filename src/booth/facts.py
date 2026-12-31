"""The colour announcer's fact sheet: only things this game's plays prove.

If the plays don't add up to the score, some are missing, and counts are given as
"since we joined" instead of for the whole game.
"""

from collections import Counter

from src.booth.beats import clock_words, period_name, score_words
from src.booth.brief import Beat, Fact
from src.booth.people import cast, spoken_name
from src.booth.plays import is_lead_change, kind_of
from src.booth.state import GameState
from src.types import Play

MOST_FACTS = 8
LEAST_POINTS = 5
LEAST_RUN = 7
LEAST_FOULS = 4
LEAST_LEAD_CHANGES = 3
LEAST_DROUGHT = 90.0


def fact_sheet(state: GameState) -> list[Fact]:
    """Most telling first. Empty until the feed's score can be trusted."""
    if not state.confirmed or state.score is None:
        return []
    facts = [
        *_run(state),
        *_drought(state),
        *_points(state),
        *_fouls(state),
        *_lead_changes(state),
        _score(state),
        *_time_left(state),
    ]
    return facts[:MOST_FACTS]


def fact_beat(fact: Fact) -> Beat:
    needed = frozenset(fact.slots)
    return Beat(fact.kind, fact.slots, needed, fact.claims, fact_id=fact.id)


def is_whole_game(state: GameState) -> bool:
    totals = [0, 0]
    for _, play in state.plays():
        side = state.side(play)
        if play.scoring and side is not None:
            totals[side] += play.points
    return tuple(totals) == state.score


def _span(state: GameState) -> tuple[str, list[tuple[int, Play]]]:
    """What a count covers, in words, and the plays to count."""
    if is_whole_game(state):
        return "tonight", list(state.plays())
    heard = [(key, play) for key, play in state.plays() if key not in state.before_we_joined]
    return "since we joined", heard


def _score(state: GameState) -> Fact:
    home, away = state.score
    slots = {"score": score_words(state.score, state.info)}
    if home == away:
        return Fact("score", "fact_tied", slots, frozenset({"ties", "tied"}))
    info = state.info
    leader = info.home if home > away else info.away
    return Fact("score", "fact_lead", slots | {"leader": leader.name}, frozenset({"leads"}))


def _time_left(state: GameState) -> list[Fact]:
    play = state.play(state.latest_key)
    if not play.clock:
        return []
    slots = {"clock": clock_words(play.clock), "period": period_name(play.period)}
    return [Fact("clock", "fact_clock", slots)]


def _points(state: GameState) -> list[Fact]:
    """Skips a player who may have a basket we could not put a name to."""
    points, doubtful = Counter(), set()
    span, plays = _span(state)
    for _, play in plays:
        if play.scoring:
            scorer = cast(play, state.info).get("scorer")
            if scorer:
                points[scorer.id] += play.points
            else:
                doubtful |= set(play.player_ids) or {
                    p.id for p in state.info.players.values() if p.team_id == play.team_id
                }
    return [
        Fact(
            f"points:{number}",
            "fact_points",
            {
                "player": spoken_name(state.info.players[number], state.info),
                "points": str(total),
                "span": span,
            },
            frozenset({"made"}),
        )
        for number, total in points.most_common(3)
        if total >= LEAST_POINTS and number not in doubtful
    ]


def _fouls(state: GameState) -> list[Fact]:
    if not is_whole_game(state):
        return []
    fouls, unnamed = Counter(), False
    for _, play in state.plays():
        if kind_of(play) == "foul" and "technical" not in play.type.casefold():
            fouler = cast(play, state.info).get("fouler")
            if fouler:
                fouls[fouler.id] += 1
            unnamed = unnamed or not fouler
    if unnamed:
        return []
    return [
        Fact(
            f"fouls:{number}",
            "fact_fouls",
            {
                "player": spoken_name(state.info.players[number], state.info),
                "fouls": str(count),
            },
            frozenset({"foul"}),
        )
        for number, count in fouls.most_common(1)
        if count >= LEAST_FOULS
    ]


def _run(state: GameState) -> list[Fact]:
    """Points one team has scored since the other last did."""
    team, points = None, 0
    for key, play in reversed(list(state.plays())):
        if play.scoring:
            if not state.adds_up(key) or team not in (None, play.team_id):
                break
            team, points = play.team_id, points + play.points
    if points < LEAST_RUN:
        return []
    name = next(t.name for t in (state.info.home, state.info.away) if t.id == team)
    slots = {"team": name, "points": str(points)}
    return [Fact("run", "fact_run", slots, frozenset({"run", "made"}))]


def _drought(state: GameState) -> list[Fact]:
    """How long a team has gone without scoring, within one period."""
    now = state.play(state.latest_key)
    if now.clock is None:
        return []
    longest = None
    for team in (state.info.home, state.info.away):
        last = next(
            (p for _, p in reversed(list(state.plays())) if p.scoring and p.team_id == team.id),
            None,
        )
        if last and last.period == now.period and last.clock is not None:
            gap = last.clock - now.clock
            if gap >= LEAST_DROUGHT and (longest is None or gap > longest[0]):
                longest = (gap, team.name)
    if not longest:
        return []
    slots = {"team": longest[1], "drought": clock_words(longest[0])}
    return [Fact("drought", "fact_drought", slots, frozenset({"made", "missed"}))]


def _lead_changes(state: GameState) -> list[Fact]:
    span, plays = _span(state)
    baskets = [key for key, play in plays if play.scoring]
    count = sum(is_lead_change(key, state) for key in baskets)
    if count < LEAST_LEAD_CHANGES or not all(state.adds_up(key) for key in baskets):
        return []
    slots = {"changes": str(count), "span": span}
    return [Fact("lead_changes", "fact_lead_changes", slots, frozenset({"lead_changes"}))]
