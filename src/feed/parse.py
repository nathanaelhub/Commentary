"""Turn one raw play from the feed into a `Play`."""

import math
from datetime import UTC, datetime

from src.types import Play


def parse_play(raw: dict) -> Play:
    """Raise ValueError if a needed field is missing or makes no sense."""
    try:
        team = raw.get("team")
        return Play(
            order=int(raw["order"]),
            type=str(raw["type"]),
            text=str(raw["text"]),
            period=int(raw["period"]),
            clock=parse_clock(raw.get("clock")),
            home_score=int(raw["home_score"]),
            away_score=int(raw["away_score"]),
            scoring=bool(raw["scoring_play"]),
            points=int(raw.get("score_value") or 0),
            team_id=int(team["id"]) if team else None,
            player_ids=tuple(int(p) for p in raw.get("participants") or ()),
            wallclock=parse_wallclock(raw.get("wallclock")),
        )
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"unreadable play: {error!r}") from error


def parse_clock(text: str | None) -> float | None:
    """Seconds left. The feed writes "4:45", or "53.4" for seconds alone."""
    if text is None:
        return None
    minutes, _, seconds = str(text).rpartition(":")
    left = int(minutes or 0) * 60 + float(seconds)
    if not math.isfinite(left) or left < 0:
        raise ValueError(f"unreadable clock: {text!r}")
    return left


def parse_wallclock(text: str | None) -> float | None:
    if text is None:
        return None
    moment = datetime.fromisoformat(text)
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()
