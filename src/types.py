"""Data passed between the feed, booth, voice and web parts.

These are the only things the four parts share. Times are epoch seconds from the
injected clock unless a field says otherwise.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from typing import Literal


class Priority(IntEnum):
    """How much a play matters. Higher may cut lower."""

    FILLER = 0
    MINOR = 1
    NORMAL = 2
    BIG = 3


@dataclass(frozen=True, slots=True)
class Team:
    id: int
    city: str
    name: str
    abbr: str


@dataclass(frozen=True, slots=True)
class Player:
    id: int
    first: str
    last: str
    team_id: int


@dataclass(frozen=True, slots=True)
class GameInfo:
    game_id: int
    home: Team
    away: Team
    players: Mapping[int, Player]
    state: Literal["pre", "live", "final"]
    paced_by: Literal["arrival", "wallclock"]


@dataclass(frozen=True, slots=True)
class Play:
    """One play as the feed describes it right now."""

    order: int
    type: str
    text: str
    period: int
    clock: float | None  # seconds left in the period
    home_score: int
    away_score: int
    scoring: bool
    points: int
    team_id: int | None
    player_ids: tuple[int, ...]
    wallclock: float | None  # when it happened, by the feed's account


@dataclass(frozen=True, slots=True)
class GameEvent:
    """A play that appeared, changed or vanished.

    `key` is assigned by us and never changes. The feed's own `order` can.
    """

    key: int
    kind: Literal["new", "changed", "removed"]
    play: Play
    previous: Play | None = None


@dataclass(frozen=True, slots=True)
class Batch:
    """Everything one poll told us."""

    arrived_at: float
    events: tuple[GameEvent, ...]
    snapshot: bool  # True for the first poll of a game already under way
    score_confirmed: bool  # the side that rises has been shown to match the scoring team
    plays: tuple[tuple[int, Play], ...]  # every play by key, as the feed now has them, in order


@dataclass(frozen=True, slots=True)
class Line:
    """One thing an announcer says."""

    id: int
    speaker: Literal["play_by_play", "colour"]
    text: str
    priority: Priority
    play_keys: tuple[int, ...]
    arrived_at: float
    expires_at: float | None  # None means it never goes stale
    source: Literal["model", "template", "recap", "correction"]
    fact_ids: tuple[str, ...]
    check: str  # the fact-check result, in words, for the page
    play_texts: tuple[str, ...] = ()  # the feed's own words for each play, when written
    facts: tuple[str, ...] = ()  # each fact in words, in the order of `fact_ids`


@dataclass(frozen=True, slots=True)
class AudioChunk:
    line_id: int
    pcm: bytes  # mono, signed 16-bit little-endian
    sample_rate: int
    last: bool


@dataclass(frozen=True, slots=True)
class Scoreboard:
    home: int
    away: int
    period: int
    clock: float | None
    confirmed: bool


@dataclass(frozen=True, slots=True)
class LineState:
    line_id: int
    state: Literal["queued", "speaking", "done", "cut", "dropped"]


@dataclass(frozen=True, slots=True)
class Excitement:
    """How animated the voice sounded, measured from its audio. Not the crowd."""

    line_id: int
    value: float  # 0 to 1


@dataclass(frozen=True, slots=True)
class Status:
    """A part failed or recovered, in words a listener can read."""

    part: Literal["feed", "writer", "voice"]
    ok: bool
    message: str


type Outgoing = Line | AudioChunk | Scoreboard | LineState | Excitement | Status
