"""Who is playing: teams and names, from the feed's raw game, players and lineups."""

from collections.abc import Iterable
from typing import Literal

from src.types import GameInfo, Player, Team


def game_info(
    saved: dict,
    state: Literal["pre", "live", "final"],
    paced_by: Literal["arrival", "wallclock"],
) -> GameInfo:
    """`saved` has the raw "game", "players" and "lineups", as in a recording.

    Raise ValueError if the teams make no sense.
    """
    try:
        game = saved["game"]
        return GameInfo(
            game_id=int(game["id"]),
            home=_team(game["home_team"]),
            away=_team(game["visitor_team"]),
            players=_roster(saved["players"], saved["lineups"]),
            state=state,
            paced_by=paced_by,
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"the game's teams could not be read: {error!r}") from error


def _team(raw: dict) -> Team:
    return Team(int(raw["id"]), str(raw["city"]), str(raw["name"]), str(raw["abbreviation"]))


def _roster(players: Iterable[dict], lineups: Iterable[dict]) -> dict[int, Player]:
    """Lineups win: they say who a player was with that night, even if traded since."""
    roster = {}
    entries = [(player, None) for player in players]
    entries += [(entry.get("player"), entry.get("team")) for entry in lineups]
    for person, team in entries:
        try:
            player = Player(
                id=int(person["id"]),
                first=str(person["first_name"]),
                last=str(person["last_name"]),
                team_id=int((team or person["team"])["id"]),
            )
        except (KeyError, TypeError, ValueError):
            continue  # without a name or team they are called by team, like any unknown player
        roster[player.id] = player
    return roster
