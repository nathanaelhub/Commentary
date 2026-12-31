"""Who did what in a play, worked out from the names in its text.

Anything doubtful gives no name, and the play is then called by team.
"""

import re
import unicodedata
from functools import lru_cache

from src.booth.plays import SCORES, kind_of
from src.types import GameInfo, Play, Player

_SUFFIXES = ("jr", "sr", "ii", "iii", "iv", "v")
_WHO = r"<(?P<{}>-?\d+)>"


def _pattern(text: str) -> re.Pattern:
    """`[role]` marks where that person's name must be."""
    return re.compile(re.sub(r"\[(\w+)\]", lambda m: _WHO.format(m[1]), text))


_SCORER = (_pattern(r"^[scorer] (?:makes|made)\b"), _pattern(r"\([assister] assists?\)"))
_ROLES = {
    **dict.fromkeys(SCORES, _SCORER),
    "free_throw": _SCORER[:1],
    "miss": (_pattern(r"^[shooter] misses\b"),),
    "missed_free_throw": (_pattern(r"^[shooter] misses\b"),),
    "block": (_pattern(r"^[blocker] blocks\b"), _pattern(r"\bblocks [shooter]")),
    "turnover": (_pattern(r"^[loser] (?!steals)"), _pattern(r"\([stealer] steals?\)")),
    "foul": (_pattern(r"^[fouler] .*\bfoul\b"),),
    "rebound": (_pattern(r"^[rebounder] .*\brebound\b"),),
    "substitution": (
        _pattern(r"^[player_in] enters the game for\b"),
        _pattern(r"\benters the game for [player_out]$"),
    ),
}


def cast(play: Play, info: GameInfo) -> dict[str, Player]:
    """Role to player, leaving out anyone who can't be named for certain."""
    kind = kind_of(play)
    text = _mark_names(play.text, info)
    people = {}
    for pattern in _ROLES.get(kind, ()):
        if found := pattern.search(text):
            for role, number in found.groupdict().items():
                people[role] = info.players[int(number)]
    if play.player_ids:
        people = {role: p for role, p in people.items() if p.id in play.player_ids}
    scorer, assister = people.get("scorer"), people.get("assister")
    if scorer and scorer.team_id != play.team_id:
        return {}
    if assister and (assister.team_id != play.team_id or assister == scorer):
        del people["assister"]
    return people


def spoken_name(player: Player, info: GameInfo) -> str:
    """The surname, or the full name if anyone else could be meant by it."""
    surname = _plain(player.last)
    others = (p for p in info.players.values() if p.id != player.id)
    shared = any(surname in _forms(p.last) | {_plain(p.first)} for p in others)
    if shared or not player.last:
        return f"{player.first} {player.last}".strip()
    return player.last


def _mark_names(text: str, info: GameInfo) -> str:
    """Replace each roster name with <id>. A name two people share is left alone."""
    text = _plain(text.replace("<", " ").replace(">", " "))
    for name, whole, number in _names(tuple(info.players.values())):
        if name in text:
            text = whole.sub(f"<{number}>", text)
    return text


@lru_cache(maxsize=8)
def _names(players: tuple[Player, ...]) -> list[tuple[str, re.Pattern, int]]:
    """Longest first, so a short name is never found inside a longer one."""
    owners: dict[str, set[int]] = {}
    for player in players:
        for form in _forms(f"{player.first} {player.last}"):
            owners.setdefault(form, set()).add(player.id)
    suffix = "|".join(_SUFFIXES)
    return [
        (name, re.compile(rf"(?<![\w'<-]){re.escape(name)}(?![\w-])(?! (?:{suffix})\b)"), min(ids))
        for name, ids in sorted(owners.items(), key=lambda item: -len(item[0]))
        if len(ids) == 1
    ]


def _forms(name: str) -> set[str]:
    plain = _plain(name)
    first, _, last_word = plain.rpartition(" ")
    return {plain, first} if first and last_word in _SUFFIXES else {plain}


def _plain(text: str) -> str:
    """Lower case, with no accents or full stops, and single spaces."""
    letters = unicodedata.normalize("NFKD", text.replace("\u2019", "'"))
    letters = "".join(c for c in letters if not unicodedata.combining(c))
    return " ".join(letters.casefold().replace(".", "").split())
