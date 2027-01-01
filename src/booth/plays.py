"""What sort of play it is, and how much it matters."""

from src.booth.state import GameState
from src.types import GameEvent, Play, Priority

BASKETS = ("dunk", "three", "layup", "jumper", "basket")
SCORES = (*BASKETS, "free_throw")
LAST_SECONDS = 24.0
BUZZER_SECONDS = 1.0

_TURNOVERS = ("turnover", "traveling", "travelling", "bad pass", "lost ball", "double dribble")
# Other violations, such as a kicked ball, do not cost the team the ball.
_LOST_BALL = ("shot clock", "backcourt", "5 second", "8 second", "5-second", "8-second")
_LAYUPS = ("layup", "finger roll", "tip shot", "putback")
_JUMPERS = ("jump", "hook", "fadeaway", "floater", "floating")


def kind_of(play: Play) -> str:
    """One word from a fixed list. "unknown" is never described aloud."""
    kind, text = play.type.casefold(), play.text.casefold()
    both = f"{kind} {text}"
    if play.scoring:
        if "free throw" in both:
            return "free_throw"
        if "dunk" in both:
            return "dunk"
        if play.points == 3:
            return "three"
        if any(word in both for word in _LAYUPS):
            return "layup"
        return "jumper" if any(word in both for word in _JUMPERS) else "basket"
    if "end game" in kind or "end of game" in both:
        return "game_end"
    if kind.startswith("end") or text.startswith("end of"):
        return "period_end"
    if " blocks " in text:
        return "block"
    lost_ball = "violation" in kind and any(word in kind for word in _LOST_BALL)
    if lost_ball or any(word in kind for word in _TURNOVERS) or "steals)" in text:
        return "turnover"
    if "foul" in kind:
        return "foul"
    if "rebound" in kind:
        return "rebound"
    if "substitution" in kind or "enters the game for" in text:
        return "substitution"
    if "timeout" in both:
        return "timeout"
    if " misses " in text:
        return "missed_free_throw" if "free throw" in both else "miss"
    return "unknown"


def classify(event: GameEvent, state: GameState) -> Priority:
    """`state` must already hold the event's play."""
    kind = kind_of(event.play)
    if event.kind != "removed" and is_big(event.key, state):
        return Priority.BIG
    if kind in (*SCORES, "turnover", "foul", "block", "period_end", "game_end"):
        return Priority.NORMAL
    return Priority.MINOR


def is_big(key: int, state: GameState) -> bool:
    play = state.play(key)
    if play is None or not play.scoring:
        return False
    kind = kind_of(play)
    at_the_end = kind in BASKETS and is_at_buzzer(play)
    return (
        kind == "dunk" or at_the_end or is_lead_change(key, state) or _is_late_go_ahead(key, state)
    )


def is_at_buzzer(play: Play) -> bool:
    return play.clock is not None and play.clock <= BUZZER_SECONDS


def takes_lead(key: int, state: GameState) -> bool:
    margins = state.margins(key)
    return margins is not None and margins[0] <= 0 < margins[1]


def ties_game(key: int, state: GameState) -> bool:
    margins = state.margins(key)
    return margins is not None and margins[0] < 0 == margins[1]


def is_lead_change(key: int, state: GameState) -> bool:
    """The other team was the last to lead. A game's first basket changes nothing."""
    if not takes_lead(key, state):
        return False
    leader = state.leader_before(key)
    return leader is not None and leader != state.play(key).team_id


def _is_late_go_ahead(key: int, state: GameState) -> bool:
    play = state.play(key)
    late = play.period >= 4 and play.clock is not None and play.clock <= LAST_SECONDS
    return late and takes_lead(key, state)
