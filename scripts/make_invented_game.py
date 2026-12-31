"""Write the invented game used by tests and the public demo.

    uv run python -m scripts.make_invented_game

Every team, player and play is made up. The file has the same format as a recording of
a real game, and includes the awkward things a real feed does. Scores are worked out
from the plays, never typed. The play type names follow the feed's documented examples
where it gives any; the rest are guesses until a real game is recorded.
"""

import shutil
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from src.feed.recording import RecordingWriter

FOLDER = Path(__file__).parents[1] / "data" / "invented_game"
GAME_ID = 9000001
START = datetime(2026, 1, 15, 3, 30, tzinfo=UTC).timestamp()
JOINED_AT = 50.0  # the recording begins with a few plays already on the board
POLL_SECONDS = 2.0
FEED_DELAY = 8.0

HERONS = {
    "id": 9001,
    "conference": "East",
    "division": "Atlantic",
    "city": "Harbor City",
    "name": "Herons",
    "full_name": "Harbor City Herons",
    "abbreviation": "HCH",
}
COMETS = {
    "id": 9002,
    "conference": "West",
    "division": "Pacific",
    "city": "Mesa Ridge",
    "name": "Comets",
    "full_name": "Mesa Ridge Comets",
    "abbreviation": "MRC",
}
SCORE_BEFORE = {9001: 88, 9002: 91}

PLAYERS = {
    "Dario Velmont": (900101, HERONS),
    "Tobin Ashgrove": (900102, HERONS),
    "Malik Thornbury": (900103, HERONS),
    "Idris Quillfeather": (900104, HERONS),
    "Soren Halloway": (900105, HERONS),
    "Cass Pemberwick": (900106, HERONS),
    "Jonah Brightwater": (900201, COMETS),
    "Elias Thornbury": (900202, COMETS),  # shares a surname with a Heron
    "Kofi Larkspur": (900203, COMETS),
    "Nico Vandermoor": (900204, COMETS),
    "Theo Castellane": (900205, COMETS),
    "Bram Winterbourne": (900206, COMETS),
    "Lio Farrant": (900299, COMETS),
}
NOT_ON_THE_ROSTER = "Lio Farrant"

KINDS = {  # kind: (feed type, text, points, is it a shot)
    "three": ("Jump Shot", "{a} makes 26-foot three point jumper", 3, True),
    "jumper": ("Pullup Jump Shot", "{a} makes 15-foot pullup jump shot", 2, True),
    "layup": ("Driving Layup Shot", "{a} makes driving layup", 2, True),
    "dunk": ("Alley Oop Dunk Shot", "{a} makes alley oop dunk shot", 2, True),
    "fast dunk": ("Running Dunk Shot", "{a} makes running dunk", 2, True),
    "ft1": ("Free Throw - 1 of 2", "{a} makes free throw 1 of 2", 1, True),
    "ft2": ("Free Throw - 2 of 2", "{a} makes free throw 2 of 2", 1, True),
    "miss three": ("Jump Shot", "{a} misses 27-foot three point jumper", 0, True),
    "miss jumper": ("Jump Shot", "{a} misses 18-foot jumper", 0, True),
    "miss layup": ("Layup Shot", "{a} misses layup", 0, True),
    "miss ft1": ("Free Throw - 1 of 2", "{a} misses free throw 1 of 2", 0, True),
    "miss ft2": ("Free Throw - 2 of 2", "{a} misses free throw 2 of 2", 0, True),
    "block": ("Layup Shot", "{b} blocks {a}'s layup", 0, True),
    "def reb": ("Defensive Rebound", "{a} defensive rebound", 0, False),
    "off reb": ("Offensive Rebound", "{a} offensive rebound", 0, False),
    "bad pass": ("Bad Pass Turnover", "{a} bad pass ({b} steals)", 0, False),
    "travel": ("Traveling", "{a} traveling", 0, False),
    "foul": ("Personal Foul", "{a} personal foul", 0, False),
    "shooting foul": ("Shooting Foul", "{a} shooting foul", 0, False),
    "sub": ("Substitution", "{a} enters the game for {b}", 0, False),
    "timeout": ("Full Timeout", "{team} Full timeout", 0, False),
    "end": ("End Game", "End of Game", 0, False),
}


@dataclass(frozen=True)
class Made:
    """A play as it really happened, plus how the feed handled it."""

    at: float  # seconds after START
    clock: str | None
    kind: str
    a: str | None
    b: str | None
    team: dict | None
    shown_from: float = 0.0
    shown_until: float = float("inf")
    credited_wrongly_to: str | None = None
    fixed_at: float = 0.0
    counted_from: float = 0.0  # when the feed's running score noticed it


@dataclass
class Script:
    plays: list[Made] = field(default_factory=list)
    stopped: float = 0.0  # real seconds lost to dead balls so far

    def add(self, clock, kind, a=None, b=None, *, team=None, pause=0.0, late=FEED_DELAY, **how):
        """`clock` is seconds left in the game. `pause` is dead time before the play."""
        self.stopped += pause
        at = (400.0 - clock) + self.stopped
        side = team or PLAYERS[a][1]
        play = Made(at, _clock_text(clock), kind, a, b, side, shown_from=at + late)
        self.plays.append(replace(play, **how))
        return at


def _clock_text(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}"
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


def write_script() -> list[Made]:
    s = Script()
    # Already on the board when the recording starts.
    s.add(396, "jumper", "Jonah Brightwater")
    s.add(379, "miss three", "Tobin Ashgrove")
    s.add(376, "def reb", "Kofi Larkspur")
    s.add(362, "travel", "Nico Vandermoor")

    s.add(344, "layup", "Dario Velmont", "Tobin Ashgrove")
    s.add(327, "miss jumper", "Elias Thornbury")
    s.add(324, "def reb", "Malik Thornbury")
    # Credited to the wrong man at first.
    at = s.add(311, "three", "Soren Halloway", "Dario Velmont")
    s.plays[-1] = replace(
        s.plays[-1], credited_wrongly_to="Malik Thornbury", fixed_at=at + FEED_DELAY + 22
    )
    s.add(293, "three", "Theo Castellane", "Jonah Brightwater")
    s.add(276, "bad pass", "Idris Quillfeather", "Kofi Larkspur")
    s.add(271, "fast dunk", "Kofi Larkspur")
    s.add(271, "timeout", team=HERONS, pause=4)
    s.add(271, "sub", "Cass Pemberwick", "Idris Quillfeather", pause=30)
    s.add(271, "sub", "Lio Farrant", "Nico Vandermoor", pause=1)
    s.add(254, "dunk", "Malik Thornbury", "Tobin Ashgrove", pause=20)
    # A player the roster does not know.
    s.add(236, "jumper", "Lio Farrant")
    s.add(219, "miss three", "Dario Velmont")
    # Arrives 40 seconds late, which renumbers everything after it.
    s.add(216, "off reb", "Cass Pemberwick", late=40)
    s.add(212, "shooting foul", "Bram Winterbourne")
    # The running score misses this free throw for a while, so every later score is low.
    at = s.add(212, "ft1", "Cass Pemberwick", pause=14)
    s.plays[-1] = replace(s.plays[-1], counted_from=at + FEED_DELAY + 45)
    s.add(212, "ft2", "Cass Pemberwick", pause=12)
    s.add(195, "miss layup", "Jonah Brightwater")
    s.add(193, "def reb", "Soren Halloway")
    s.add(181, "three", "Dario Velmont", "Soren Halloway")
    s.add(166, "miss jumper", "Theo Castellane")
    s.add(163, "def reb", "Tobin Ashgrove")
    s.add(150, "layup", "Tobin Ashgrove")
    s.add(150, "timeout", team=COMETS, pause=3)
    s.add(150, "sub", "Nico Vandermoor", "Lio Farrant", pause=40)
    s.add(134, "three", "Elias Thornbury", "Nico Vandermoor", pause=25)
    # Given, then overturned on review.
    at = s.add(118, "layup", "Malik Thornbury")
    s.plays[-1] = replace(s.plays[-1], shown_until=at + FEED_DELAY + 34)
    s.add(118, "foul", "Malik Thornbury", pause=6)
    s.add(118, "sub", "Idris Quillfeather", "Cass Pemberwick", pause=20)
    s.add(118, "miss ft1", "Jonah Brightwater", pause=24)
    s.add(118, "miss ft2", "Jonah Brightwater", pause=14)
    s.add(115, "off reb", "Bram Winterbourne")
    # Five plays land in one poll. The dunk and the three are both big.
    together = s.add(101, "block", "Kofi Larkspur", "Dario Velmont") + 30
    s.plays[-1] = replace(s.plays[-1], shown_from=together)
    s.add(98, "def reb", "Tobin Ashgrove", shown_from=together)
    s.add(94, "fast dunk", "Dario Velmont", "Tobin Ashgrove", shown_from=together)
    s.add(82, "three", "Elias Thornbury", "Theo Castellane", shown_from=together)
    s.add(80, "foul", "Kofi Larkspur", shown_from=together)
    s.add(80, "ft1", "Dario Velmont", pause=30)
    s.add(80, "ft2", "Dario Velmont", pause=13)
    s.add(64, "miss jumper", "Nico Vandermoor")
    s.add(61, "off reb", "Bram Winterbourne")
    s.add(53.4, "layup", "Bram Winterbourne")
    s.add(38, "miss three", "Soren Halloway")
    s.add(35.6, "off reb", "Idris Quillfeather")
    s.plays[-1] = replace(s.plays[-1], clock=None)
    s.add(30.1, "layup", "Idris Quillfeather")
    # A finish that swings four times.
    s.add(18.2, "jumper", "Jonah Brightwater")
    s.add(16.5, "timeout", team=HERONS)
    s.add(16.5, "sub", "Cass Pemberwick", "Idris Quillfeather", pause=35)
    s.add(9.1, "three", "Soren Halloway", "Dario Velmont", pause=20)
    s.add(3.2, "layup", "Elias Thornbury")
    s.add(2.8, "timeout", team=HERONS)
    s.add(0.4, "three", "Dario Velmont", "Malik Thornbury", pause=55)
    s.add(0, "end", team=HERONS)
    return s.plays


def plays_shown_at(script: list[Made], now: float) -> list[dict]:
    """What the feed would list at this moment, in its own format."""
    score = dict(SCORE_BEFORE)
    listed = []
    shown = [p for p in script if p.shown_from <= now < p.shown_until]
    for order, play in enumerate(sorted(shown, key=lambda p: p.at), start=1):
        feed_type, text, points, is_shot = KINDS[play.kind]
        name = play.credited_wrongly_to if now < play.fixed_at else None
        name = name or play.a
        if points and now >= play.counted_from:
            score[play.team["id"]] += points
        words = text.format(a=name, b=play.b, team=play.team["name"])
        if points and play.b:
            words += f" ({play.b} assists)"
        listed.append(
            {
                "game_id": GAME_ID,
                "order": order,
                "type": feed_type,
                "text": words,
                "home_score": score[HERONS["id"]],
                "away_score": score[COMETS["id"]],
                "period": 4,
                "period_display": "4th Quarter",
                "clock": play.clock,
                "scoring_play": points > 0,
                "shooting_play": is_shot,
                "score_value": points or None,
                "team": None if play.kind == "end" else play.team,
                "coordinate_x": None,
                "coordinate_y": None,
                "wallclock": _iso(START + play.at),
                "participants": [PLAYERS[p][0] for p in (name, play.b) if p],
            }
        )
    return listed


def _iso(moment: float) -> str:
    text = datetime.fromtimestamp(round(moment, 3), UTC).isoformat(timespec="milliseconds")
    return text.replace("+00:00", "Z")


def write_game(folder: Path) -> None:
    if folder.exists():
        shutil.rmtree(folder)
    script = write_script()
    ends = script[-1].shown_from + 30
    error_at, empty_at = JOINED_AT + 150, JOINED_AT + 260

    writer = RecordingWriter(folder)
    now = JOINED_AT
    while now <= ends:
        if now == error_at:
            writer.poll(START + now, None, "The feed took too long to answer.")
        elif now == empty_at:
            writer.poll(START + now, [])
        else:
            writer.poll(START + now, plays_shown_at(script, now))
        now += POLL_SECONDS

    last = plays_shown_at(script, ends)[-1]
    game = {
        "id": GAME_ID,
        "date": "2026-01-14",
        "season": 2025,
        "status": "Final",
        "status_state": "final",
        "period": 4,
        "time": "Final",
        "datetime": _iso(START),
        "postseason": False,
        "home_team_score": last["home_score"],
        "visitor_team_score": last["away_score"],
        "home_team": HERONS,
        "visitor_team": COMETS,
    }
    players = [
        {"id": number, "first_name": first, "last_name": last_name, "position": "", "team": team}
        for name, (number, team) in PLAYERS.items()
        if name != NOT_ON_THE_ROSTER
        for first, last_name in [name.split(" ", 1)]
    ]
    writer.save_game(game, players, [])


if __name__ == "__main__":
    write_game(FOLDER)
    print(f"Wrote {FOLDER}")
