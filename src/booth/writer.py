"""Asks Claude for a line. It is given slot names and plain facts, never names or scores.

Nothing the feed wrote is passed on: the play is described with our own words, so text
hidden in the feed can't reach the model.
"""

import json
from typing import Any

import anthropic

from src.booth.beats import matchup_beat
from src.booth.brief import Beat, Brief, Draft
from src.booth.templates import TEMPLATES
from src.booth.words import VOCABULARY
from src.types import GameInfo, Priority

LIVE_MODEL = "claude-haiku-5-5"
PREGAME_MODEL = "claude-opus-5-6"

SYSTEM = (
    """You are an elite live sports commentator calling a professional basketball game on
the radio. Your commentary is vivid, punchy and emotionally alive. Match your energy to the
event: calm for free throws, electric for dunks and buzzer-beaters. Never use filler words.

You are given JSON with a list of "beats". Write one line for each beat, in the same order,
each at most 14 words. "lines" must have exactly "lines_wanted" entries: give your best
version of each line, never alternatives. You do not see names or numbers. You place them
with slots in curly braces, such as {scorer}, and they are filled in later. Your lines are
checked by a program, and any line that breaks a rule is thrown away:

- Use only the slots listed for that beat, spelled exactly. Use every slot in "must_use".
- Never write a digit or a number word, including "one", "first", "three", "double" and "once".
  A basket worth more is "a triple" or "from downtown".
- Never write any person, team, city or nickname yourself. Never use he, she, his, her or they.
- Besides words for what happened, use only these plain words: """
    + ", ".join(sorted(VOCABULARY))
    + """.
- Capital letters only at the start of a sentence. Never write a word in all capitals.
- Say only what "what_happened" and "may_say" state. Do not add where the shot came from, who
  was defending, what the ball touched, the crowd, the coach, the lead, a run
  or a streak unless it is listed.
- Say how a missed shot turned out: it missed.
- Never mention injuries, health, contracts, careers, seasons, records or opinions of a person,
  and never guess how anyone feels or looks.
- Keep people in the roles shown by "examples". {assister} passed the ball and never scored.
- {score} already reads like "Hawks 88, Bulls 80". Give it its own short sentence.

The examples show the shape. Write something fresh, do not copy them. Put the id of every fact
you were given in "fact_ids", or leave it empty if there were none."""
)

STYLES = {
    Priority.BIG: "Use high energy, exclamation points, short punchy sentences.",
    Priority.NORMAL: "Lively and quick. Describe with precision.",
    Priority.MINOR: "Measured and brief. A few words are enough.",
    Priority.FILLER: "State the fact plainly in one sentence, then stop. Add no comment on it.",
}
PREGAME_STYLE = "Warm and unhurried."

SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {"type": "array", "items": {"type": "string"}},
        "fact_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["lines", "fact_ids"],
    "additionalProperties": False,
}

_PREGAME_REQUEST = """Before tip-off, write two short lines that welcome listeners and set up
the game. Return each as its own entry in "lines"."""
_PREGAME_EXAMPLES = (
    "Tonight the {away} visit the {home}.",
    "Welcome to {home_city}, where the {home} host the {away}.",
)


class WriterError(Exception):
    """No usable line. The message is safe to show."""


class Writer:
    def __init__(self, client: anthropic.AsyncAnthropic):
        self._client = client

    async def write(self, brief: Brief) -> Draft:
        request = {
            "style": STYLES[brief.priority],
            "lines_wanted": len(brief.beats),
            "beats": [_describe(beat) for beat in brief.beats],
        }
        lines, fact_ids = await self._ask(
            request,
            model=LIVE_MODEL,
            max_tokens=400,
            thinking={"type": "disabled"},  # every tenth of a second counts here
            effort="low",
        )
        if len(brief.beats) == 1:
            lines = lines[:1]  # it sometimes offers several versions of the same line
        return Draft(lines, fact_ids)

    async def pregame(self, info: GameInfo) -> list[Draft]:
        beat = matchup_beat(info)
        described = _describe(beat) | {"examples": list(_PREGAME_EXAMPLES)}
        request = {"style": PREGAME_STYLE, "task": _PREGAME_REQUEST}
        request |= {"lines_wanted": 2, "beats": [described]}
        lines, _ = await self._ask(request, model=PREGAME_MODEL, max_tokens=4000, effort="medium")
        return [Draft((line,), (beat.fact_id,)) for line in lines]

    async def _ask(
        self, request: dict, *, effort: str, **options: Any
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        try:
            response = await self._client.messages.create(
                system=SYSTEM,
                messages=[{"role": "user", "content": json.dumps(request)}],
                output_config={
                    "effort": effort,
                    "format": {"type": "json_schema", "schema": SCHEMA},
                },
                **options,
            )
        except Exception as error:
            # The type is enough. The message could hold part of a key.
            raise WriterError(f"The writer failed ({type(error).__name__}).") from None
        if response.stop_reason != "end_turn":
            raise WriterError(f"The writer stopped early ({response.stop_reason}).")
        return _read(next((b.text for b in response.content if b.type == "text"), ""))


def _read(text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    try:
        answer = json.loads(text)
        lines, fact_ids = answer["lines"], answer["fact_ids"]
    except (ValueError, KeyError, TypeError):
        raise WriterError("The writer's answer could not be read.") from None
    for items in (lines, fact_ids):
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            raise WriterError("The writer's answer had the wrong shape.")
    return tuple(lines), tuple(fact_ids)


def _describe(beat: Beat) -> dict:
    """What the model may know: our own labels and slot names, no text from the feed."""
    slots = beat.slots.keys()
    examples = [
        text
        for text in TEMPLATES.get(beat.kind, ())
        if all(f"{{{s}}}" in text for s in beat.required)
        and all(part.split("}")[0] in slots for part in text.split("{")[1:])
    ]
    described = {
        "what_happened": beat.kind.removeprefix("fact_").replace("_", " "),
        "may_say": sorted(c.replace("_", " ") for c in beat.claims | beat.details),
        "slots": sorted(slots),
        "must_use": sorted(beat.required),
        "examples": examples[:3],
    }
    return described | ({"fact_id": beat.fact_id} if beat.fact_id else {})
