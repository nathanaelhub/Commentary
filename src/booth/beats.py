"""Turn plays into beats: which names and numbers may be said, and what may be claimed."""

import math

from src.booth.brief import Beat
from src.booth.people import cast, spoken_name
from src.booth.plays import (
    BASKETS,
    LAST_SECONDS,
    SCORES,
    is_at_buzzer,
    kind_of,
    takes_lead,
    ties_game,
)
from src.booth.state import GameState, Score
from src.booth.words import DETAILS
from src.types import GameInfo, Play, Team

LATE_SECONDS = 120.0
_MAIN_ROLE = {  # who a play is about; everyone else is mentioned beside them
    **dict.fromkeys(SCORES, "scorer"),
    "miss": "shooter",
    "missed_free_throw": "shooter",
    "block": "blocker",
    "foul": "fouler",
    "rebound": "rebounder",
    "substitution": "player_in",
}
_CLAIMS = {
    "dunk": {"made", "dunk"},
    "three": {"made", "three", "jumper"},
    "layup": {"made", "layup"},
    "jumper": {"made", "jumper"},
    "basket": {"made"},
    "free_throw": {"made", "free_throw"},
    "miss": {"missed"},
    "missed_free_throw": {"missed", "free_throw"},
    "block": {"missed", "block"},
    "turnover": {"turnover"},
    "foul": {"foul"},
    "rebound": {"rebound"},
    "substitution": {"substitution"},
    "timeout": {"timeout"},
    "period_end": {"period_end"},
    "game_end": {"period_end", "final"},
}


def play_beat(state: GameState, key: int, *, current: bool = True) -> Beat | None:
    """None if nothing safe can be said. `current=False` also allows what was true of
    the play when it happened but may have been overtaken since."""
    play = state.play(key)
    kind = kind_of(play) if play else "unknown"
    if kind == "unknown":
        return None
    if kind == "game_end":
        return _final_beat(state, key)
    info = state.info
    people = cast(play, info)
    claims = set(_CLAIMS[kind])
    slots = {role: spoken_name(person, info) for role, person in people.items()}
    main = _MAIN_ROLE.get(kind)

    if kind == "turnover":
        main = "stealer" if "stealer" in people else "loser"
        claims |= {"steal"} if "stealer" in people else set()
    team = _team_of(play, main, people, info)
    if team and "stealer" not in people:  # with a steal, "team" could mean either side
        slots["team"] = team.name
    if kind in ("miss", "block"):
        claims |= _shot_type(play)

    slots["period"] = period_name(play.period)
    fresh = key == state.latest_key
    if play.clock and (fresh or not current):
        slots["clock"] = clock_words(play.clock)
    if kind in SCORES:
        overtaken = current and state.score_of(key) != state.score
        if state.confirmed and state.adds_up(key) and not overtaken:
            slots["score"] = score_words(state.score_of(key), info)
            claims |= {"takes_lead"} if takes_lead(key, state) else set()
            claims |= {"ties"} if ties_game(key, state) else set()
        if kind in BASKETS and is_at_buzzer(play):
            claims.add("buzzer")
    elif kind in ("timeout", "period_end") and state.confirmed and (fresh or not current):
        slots["score"] = score_words(state.score_of(key), info)
    if is_late(play):
        claims.add("late")
    if kind == "period_end" and play.period == 2:
        claims.add("halftime")

    required = {main} & slots.keys() or {"team"} & slots.keys()
    if not required and "player_out" in slots:
        required = {"player_out"}
    details = frozenset(name for name, words in DETAILS.items() if words.search(_words(play)))
    return Beat(kind, slots, frozenset(required), frozenset(claims), details, key)


def scene_beat(state: GameState) -> Beat | None:
    """Sets the scene for a listener who joins during a game."""
    key = state.latest_key
    if key is None:
        return None
    play, info = state.play(key), state.info
    if kind_of(play) == "game_end":
        return _final_beat(state, key)
    slots = {"home": info.home.name, "away": info.away.name, "period": period_name(play.period)}
    if play.clock:
        slots["clock"] = clock_words(play.clock)
    if state.confirmed:
        slots["score"] = score_words(state.score, info)
    return Beat("scene", slots, frozenset({"home", "away"}), frozenset({"matchup"}))


def matchup_beat(info: GameInfo) -> Beat:
    slots = {
        "home": info.home.name,
        "away": info.away.name,
        "home_city": info.home.city,
        "away_city": info.away.city,
    }
    return Beat("matchup", slots, claims=frozenset({"matchup"}), fact_id="matchup")


def score_words(score: Score, info: GameInfo) -> str:
    sides = [(info.home.name, score[0]), (info.away.name, score[1])]
    sides.sort(key=lambda side: -side[1])
    return ", ".join(f"{name} {points}" for name, points in sides)


def clock_words(seconds: float) -> str:
    if seconds < 1:
        return "less than a second"
    minutes, left = divmod(math.floor(seconds), 60)
    parts = [(minutes, "minute"), (left, "second")]
    return " ".join(f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in parts if n)


def period_name(period: int) -> str:
    names = ("first quarter", "second quarter", "third quarter", "fourth quarter", "overtime")
    if 1 <= period <= len(names):
        return names[period - 1]
    return f"overtime number {period - 4}"


def is_late(play: Play) -> bool:
    return play.period >= 4 and play.clock is not None and play.clock <= LATE_SECONDS


def _final_beat(state: GameState, key: int) -> Beat:
    info, play = state.info, state.play(key)
    slots, claims, required = {}, set(_CLAIMS["game_end"]), set()
    home, away = state.score
    if state.confirmed and home != away:
        winner, loser = (info.home, info.away) if home > away else (info.away, info.home)
        slots = {
            "winner": winner.name,
            "beaten": loser.name,
            "score": score_words(state.score, info),
        }
        required = {"winner", "score"}
        if hero := _winning_scorer(state, winner):
            slots["hero"] = hero
            claims.add("game_winner")
    slots["period"] = period_name(play.period)
    return Beat("game_end", slots, frozenset(required), frozenset(claims), key=key)


def _winning_scorer(state: GameState, winner: Team) -> str | None:
    """Whoever put the winners ahead for good, if it was in the last seconds."""
    last_period = state.play(state.latest_key).period
    for key, play in reversed(list(state.plays())):
        if play.scoring and not state.adds_up(key):
            return None
        if takes_lead(key, state):
            in_time = play.period == last_period and play.clock is not None
            if play.team_id == winner.id and in_time and play.clock <= LAST_SECONDS:
                scorer = cast(play, state.info).get("scorer")
                return spoken_name(scorer, state.info) if scorer else None
            return None
    return None


def _team_of(play: Play, main: str | None, people: dict, info: GameInfo) -> Team | None:
    """A block's `team` in the feed may be either side, so players decide it."""
    teams = {info.home.id: info.home, info.away.id: info.away}
    if main in people:
        return teams.get(people[main].team_id)
    if main == "blocker":
        shooter = people.get("shooter")
        return next((t for i, t in teams.items() if shooter and i != shooter.team_id), None)
    return teams.get(play.team_id)


def _shot_type(play: Play) -> set[str]:
    words = _words(play)
    if "three point" in words:
        return {"three", "jumper"}
    if "dunk" in words:
        return {"dunk"}
    if "layup" in words:
        return {"layup"}
    return {"jumper"} if "jump" in words else set()


def _words(play: Play) -> str:
    return f"{play.type} {play.text}".casefold()
