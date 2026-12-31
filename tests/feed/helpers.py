"""Small raw plays in the shape the feed sends."""

import asyncio

HOME = {"id": 1, "city": "Harbor City", "name": "Herons", "abbreviation": "HCH"}
AWAY = {"id": 2, "city": "Mesa Ridge", "name": "Comets", "abbreviation": "MRC"}


def raw_play(order, **changes):
    play = {
        "game_id": 5,
        "order": order,
        "type": "Jump Shot",
        "text": f"Play {order}",
        "home_score": 0,
        "away_score": 0,
        "period": 1,
        "period_display": "1st Quarter",
        "clock": f"11:{59 - order:02d}",
        "scoring_play": False,
        "shooting_play": True,
        "score_value": None,
        "team": HOME,
        "coordinate_x": None,
        "coordinate_y": None,
        "wallclock": f"2026-01-15T03:30:{order:02d}.000Z",
        "participants": [101],
    }
    return play | changes


def raw_game(state="in_progress", **changes):
    game = {
        "id": 5,
        "date": "2026-01-14",
        "status": "Final" if state == "final" else "1st Qtr",
        "status_state": state,
        "home_team": HOME,
        "visitor_team": AWAY,
        "home_team_score": 0,
        "visitor_team_score": 0,
    }
    return game | changes


def raw_player(player_id, first, last, team=HOME):
    return {"id": player_id, "first_name": first, "last_name": last, "team": team}


async def collect(feed, clock, seconds):
    """Listen for a while. Returns [(when heard, item)] and whether the feed ended."""
    heard = []

    async def listen():
        async for item in feed.batches():
            heard.append((clock.now(), item))

    task = asyncio.create_task(listen())
    await clock.run_for(seconds)
    finished = task.done()
    if finished:
        task.result()
    task.cancel()
    return heard, finished
