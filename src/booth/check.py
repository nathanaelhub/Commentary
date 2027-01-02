"""Decide whether a line may be spoken.

The text is treated as untrusted, whoever wrote it: templates pass through here too.
Every name and number must come from a slot, every slot must still match the feed, and
words that claim something happened need the play to support them.
"""

import re
from collections.abc import Iterable
from functools import lru_cache

from src.booth import words
from src.booth.beats import matchup_beat, play_beat, scene_beat
from src.booth.brief import SLOT, Beat, Brief, CheckResult, Draft, fill
from src.booth.facts import fact_beat, fact_sheet
from src.booth.state import GameState
from src.types import GameInfo

MOST_WORDS = 32
_PLAIN = re.compile(r"[A-Za-z ,.!?;:'\u2014\u2013-]*")
_WORD = re.compile(r"[A-Za-z]+")
_TOKEN = re.compile(r"[A-Za-z]+(?:['-][A-Za-z]+)*")
_GLUED = re.compile(r"[\w'-]\{|\}(?!'s\b)[\w'-]|\}'s\w")
_SENTENCE_START = re.compile(r"(?:^|[.!?])\s*$")
_CONTRACTION = re.compile(r"'(?:s|re|ll|ve|d|m)$")

# These plays must say how they turned out, or a listener would guess wrong.
_MUST_SAY = {"miss": "missed", "missed_free_throw": "missed", "block": "block"}

_PASS = "(?:assist|feed|pass|lob|dish|dime|help|look|delivery)"
_PASSER = (
    rf"{_PASS} from$|(?:set up|fed|found|assisted) by$|thanks to$|courtesy of$"
    r"|assist (?:goes )?to$|credit to$",
    rf"^,? (?:with|on|gets|picks up) (?:the|a) {_PASS}\b"
    r"|^ (?:finds|feeds|sets up|threads (?:it )?to|dishes (?:it )?to|lobs (?:it )?to) \{scorer\}",
)
_REJECTED = r"(?:blocks|rejects|swats|denies|stuffs|smothers|turns away|sends away)$"
_SHOT_AWAY = (
    r"^'s (?:shot|layup|jumper|dunk|attempt)|^ (?:is|gets|was) (?:\w+ed|denied)(?: away)?\b"
)
_LOSES = r"^ (?:loses|coughs|gives|turns|throws|travels|with the (?:turnover|giveaway))|^'s pass"
_LEAVES = r"^ (?:checks out|sits|takes a seat|heads to the bench|goes to the bench|comes out)"
_BEATEN = r"(?:beat|over|past|defeat|down|top|against|hold off) (?:the )?$"
_NEVER = r"(?!)"
_BLOCKED = "(?:blocked|rejected|swatted|denied|stuffed|smothered)"

# The second person in a play may only be named in one of these places: just after the
# first pattern, or just before the second.
_ONLY_WHERE = {
    "assister": _PASSER,
    "shooter": (
        rf"{_REJECTED}|(?:shot|attempt|layup|jumper|dunk) (?:by|from)$",
        rf"{_SHOT_AWAY}|^ goes up\b",
    ),
    "loser": (r"\b(?:from|off|strips|robs)$", _LOSES),
    "player_out": (r"\b(?:for|replaces|replacing|spells|relieves)$", _LEAVES),
    "beaten": (_BEATEN, _NEVER),
    "clock": (_NEVER, r"^ (?:left|to go|to play|remaining)\b"),
    "points": (_NEVER, r"^ (?:points?|unanswered|to nothing)\b"),
    "fouls": (_NEVER, r"^ fouls\b"),
    "changes": (_NEVER, r"^ lead changes\b"),
    "drought": (r"\b(?:for|been)$", _NEVER),
}
_NEVER_WHERE = {
    "scorer": (
        rf"{_PASSER[0]}|\b(?:on|over|past|around|against|at|than)$",
        rf"^ (?:is|gets|got|was) \w+ed\b|^,? (?:with|on|gets|picks up) (?:the|a) {_PASS}\b"
        r"|^ (?:finds|feeds|sets up|threads|dishes|lobs|passes|assists)\b",
    ),
    "shooter": (rf"{_BLOCKED}(?: away)? by$", _NEVER),
    "blocker": (_REJECTED, rf"{_SHOT_AWAY}|^ {_BLOCKED}\b"),
    "stealer": (r"\b(?:from|off|strips|robs)$", _LOSES),
    "player_in": (r"\b(?:for|replaces|replacing|spells|relieves)$", _LEAVES),
    "fouler": (r"\b(?:fouls|hacks|fouled)$", r"^ (?:draws|(?:is|gets|was) fouled|goes to)"),
    "team": (
        r"\b(?:against|over|past|beats?|stuns?|at) (?:the )?$",
        r"^ (?:defense|ball)\b",
    ),
    "winner": (_BEATEN, _NEVER),
    "leader": (_BEATEN, r"^ (?:trail|are down)\b"),
    "home": (
        r"\b(?:hosts?|hosting|welcomes?|visiting) (?:the )?$",
        r"^ (?:visit|travel|come|are (?:in|on)|at)\b",
    ),
    "away": (
        r"\b(?:visit|at|facing off at) (?:the )?$",
        r"^ (?:host|welcome|at home|are (?:at )?home|defend)\b",
    ),
    "away_city": (r"\b(?:in|to|at)$", _NEVER),
}


def check(draft: Draft, brief: Brief, state: GameState) -> CheckResult:
    texts = tuple(" ".join(t.replace("\u2019", "'").split()) for t in draft.texts)
    texts = tuple(t.replace("\u2026", "...") for t in texts)
    problem = (
        _wrong_shape(texts, brief)
        or _wrong_facts(draft, brief)
        or next((p for t, b in zip(texts, brief.beats, strict=True) if (p := _wrong(t, b))), None)
        or next((p for t in texts if (p := _wrong_names(t, state.info))), None)
        or out_of_date(brief, state, texts)
    )
    if problem:
        return CheckResult(False, problem)
    spoken = " ".join(fill(t, b.slots) for t, b in zip(texts, brief.beats, strict=True))
    return CheckResult(True, "Names, numbers and claims match the feed.", spoken)


def out_of_date(brief: Brief, state: GameState, texts: tuple[str, ...] = ()) -> str | None:
    """Work the brief out again from the state, and say what no longer agrees.

    With `texts`, only the slots they use have to agree.
    """
    facts = {f.id: f for f in fact_sheet(state)} if brief.facts else {}
    for place, beat in enumerate(brief.beats):
        if beat.kind == "correction":  # worded from the state in the same instant
            continue
        if beat.key is not None:
            now = play_beat(state, beat.key, current=False)
        elif beat.kind in ("scene", "game_end"):  # a game joined late, or after it ended
            now = scene_beat(state)
        elif beat.kind == "matchup":
            now = matchup_beat(state.info)
        else:
            now = fact_beat(facts[beat.fact_id]) if beat.fact_id in facts else None
        if now is None:
            return "The feed no longer has this play or fact."
        if now.kind != beat.kind or not beat.claims - {"recap"} <= now.claims:
            return "The feed now describes this play differently."
        used = set(SLOT.findall(texts[place])) if texts else set(beat.slots)
        if wrong := next((s for s in used if now.slots.get(s) != beat.slots[s]), None):
            return f"The feed no longer agrees on the {wrong.replace('_', ' ')}."
    return None


def _wrong_shape(texts: tuple[str, ...], brief: Brief) -> str | None:
    if len(texts) != len(brief.beats):
        return f"Expected {len(brief.beats)} texts and got {len(texts)}."
    return None


def _wrong_facts(draft: Draft, brief: Brief) -> str | None:
    if set(draft.fact_ids) != {b.fact_id for b in brief.beats if b.fact_id}:
        return "The facts it lists are not the facts it was given."
    return None


def _wrong(text: str, beat: Beat) -> str | None:
    """Everything that can be judged from the words and the beat alone."""
    used = SLOT.findall(text)
    if unknown := next((s for s in used if s not in beat.slots), None):
        return f"It uses a slot that this line does not have: {unknown}."
    if missing := next((s for s in sorted(beat.required) if s not in used), None):
        return f"It leaves out the {missing.replace('_', ' ')}."
    bare = re.sub(rf"{SLOT.pattern}(?:'s\b)?", " ", text)
    if not bare.strip(" .,!?"):
        return "It has no words of its own."
    if not _PLAIN.fullmatch(bare):
        return "It has a digit, a symbol or a broken slot in it."
    if _GLUED.search(text):
        return "It joins letters onto a slot."
    if len(fill(text, beat.slots).split()) > MOST_WORDS:
        return "It is too long."
    for word in _WORD.findall(bare.lower()):
        if word in words.NUMBER_WORDS or words.NUMBER_STARTS.fullmatch(word):
            return f"It says a number outside a slot: {word}."
    lower = SLOT.sub(lambda found: f"{{{found[1]}}}", text.lower())
    return _wrong_capitals(text) or _wrong_claims(bare.lower(), beat) or _wrong_roles(lower, beat)


def _wrong_capitals(text: str) -> str | None:
    """A capital is only for the first letter of a sentence, or for "I"."""
    blanked = SLOT.sub(lambda found: "_" * len(found[0]), text)
    for found in _TOKEN.finditer(blanked):
        word = _CONTRACTION.sub("", found[0])
        if word == word.lower() or word == "I":
            continue
        starts = _SENTENCE_START.search(blanked[: found.start()])
        if not starts or word[1:] != word[1:].lower():
            return f"It has a capitalised word it was not given: {word}."
    return None


def _wrong_claims(lower: str, beat: Beat) -> str | None:
    allowed = set(beat.claims)
    if "assister" in beat.slots:
        allowed.add("assist")
    for claim in beat.claims:
        allowed |= words.IMPLIED.get(claim, set())
    supported = [words.CLAIMS[c] for c in allowed if c in words.CLAIMS]
    supported += [words.DETAILS[d] for d in beat.details]
    spans = [m.span() for pattern in supported for m in pattern.finditer(lower)]
    unsupported = [(c, p) for c, p in words.CLAIMS.items() if c not in allowed]
    unsupported += [(d, p) for d, p in words.DETAILS.items() if d not in beat.details]
    for name, pattern in unsupported:
        for found in pattern.finditer(lower):
            if not any(a <= found.start() and found.end() <= b for a, b in spans):
                return f"The feed does not support this ({name.replace('_', ' ')}): {found[0]}."
    for found in _TOKEN.finditer(lower):
        plain = _CONTRACTION.sub("", found[0]).split("-")
        covered = any(a <= found.start() and found.start() + len(plain[0]) <= b for a, b in spans)
        if not covered and not words.VOCABULARY.issuperset(plain):
            return f"It uses a word that is not on the list: {found[0]}."
    needed = _MUST_SAY.get(beat.kind)
    if needed and not words.CLAIMS[needed].search(lower):
        return "It does not say how the play turned out."
    return None


def _wrong_roles(lower: str, beat: Beat) -> str | None:
    for found in SLOT.finditer(lower):
        slot = found[1]
        before, after = lower[: found.start()].rstrip(), lower[found.end() :]
        alone = slot in ("shooter", "loser") and slot in beat.required  # nobody to mix up
        if slot in _ONLY_WHERE and not alone and not _matches(_ONLY_WHERE[slot], before, after):
            return f"It may credit the {slot.replace('_', ' ')} with someone else's play."
        if slot in _NEVER_WHERE and _matches(_NEVER_WHERE[slot], before, after):
            return f"It puts the {slot.replace('_', ' ')} in the wrong role."
    return None


def _matches(places: tuple[str, str], before: str, after: str) -> bool:
    just_before, just_after = places
    # "the" is part of some patterns, so the space taken off `before` is put back for them.
    ends = re.search(just_before, before) or re.search(just_before, before + " ")
    return bool(ends or re.search(just_after, after))


def _wrong_names(text: str, info: GameInfo) -> str | None:
    known = _name_words(_all_names(info))
    for word in _WORD.findall(SLOT.sub(" ", text).lower()):
        if word in known:
            return f"It names someone outside a slot: {word}."
    return None


def _all_names(info: GameInfo) -> tuple[str, ...]:
    teams = (info.home.city, info.home.name, info.away.city, info.away.name)
    return (*teams, *(f"{p.first} {p.last}" for p in info.players.values()))


@lru_cache(maxsize=8)
def _name_words(names: Iterable[str]) -> frozenset[str]:
    found = {word for name in names for word in _WORD.findall(name.lower())}
    return frozenset(w for w in found if len(w) > 2 and w not in words.EVERYDAY)
