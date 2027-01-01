"""What the booth has decided to say, before anyone has put it into words.

A brief holds one or more beats. Each beat is one play or one fact, with every name and
number it may use as a slot. The writer returns text with slots, never the values.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from src.types import Priority

SLOT = re.compile(r"\{([a-z_]+)\}")


@dataclass(frozen=True, slots=True)
class Fact:
    """Something worked out from this game's plays, for the colour announcer."""

    id: str
    kind: str
    slots: Mapping[str, str]
    claims: frozenset[str] = frozenset()

    def in_words(self) -> str:
        kind = self.kind.removeprefix("fact_").replace("_", " ")
        return f"{kind}: {', '.join(self.slots.values())}"


@dataclass(frozen=True, slots=True)
class Beat:
    kind: str
    slots: Mapping[str, str]  # slot name to the words spoken in its place
    required: frozenset[str] = frozenset()
    claims: frozenset[str] = frozenset()  # things the words may say happened
    details: frozenset[str] = frozenset()  # descriptive words found in the feed's text
    key: int | None = None  # the play, if there is one
    fact_id: str | None = None


@dataclass(frozen=True, slots=True)
class Brief:
    beats: tuple[Beat, ...]
    priority: Priority
    speaker: Literal["play_by_play", "colour"]
    arrived_at: float
    expires_at: float | None
    facts: tuple[Fact, ...] = ()

    @property
    def play_keys(self) -> tuple[int, ...]:
        return tuple(b.key for b in self.beats if b.key is not None)


@dataclass(frozen=True, slots=True)
class Draft:
    """One text for each beat, still holding slots such as {scorer}."""

    texts: tuple[str, ...]
    fact_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CheckResult:
    ok: bool
    reason: str  # in words, for the page
    text: str = ""  # what would be spoken; empty if rejected


def fill(text: str, slots: Mapping[str, str]) -> str:
    """One pass, so a name that itself contains braces is never filled again."""
    return SLOT.sub(lambda found: slots[found[1]], text)
