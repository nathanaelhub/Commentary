"""
log_parser.py — Parses structured game event log files (JSON/CSV).
"""

import json
import csv
from pathlib import Path
from typing import Optional


def _parse_timestamp(ts: str) -> float:
    """Convert HH:MM:SS or MM:SS timestamp string to total seconds."""
    parts = ts.split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    elif len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return 0.0


class GameLogParser:
    """Loads and queries structured game event logs."""

    def __init__(self):
        self.game_meta: dict = {}
        self.events: list[dict] = []
        self._filepath: Optional[Path] = None

    def load(self, filepath: str | Path) -> "GameLogParser":
        """Load a JSON or CSV game log file."""
        path = Path(filepath)
        self._filepath = path
        if not path.exists():
            raise FileNotFoundError(f"Game log not found: {path}")

        if path.suffix == ".json":
            self._load_json(path)
        elif path.suffix == ".csv":
            self._load_csv(path)
        else:
            raise ValueError(f"Unsupported file type: {path.suffix}")

        self.events.sort(key=lambda e: _parse_timestamp(e.get("timestamp", "0:00")))
        return self

    def _load_json(self, path: Path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.game_meta = {k: v for k, v in data.items() if k != "events"}
        self.events = data.get("events", [])

    def _load_csv(self, path: Path):
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            self.events = [dict(row) for row in reader]

    def get_events_in_range(self, start_time: str, end_time: str) -> list[dict]:
        """Return events whose timestamps fall between start_time and end_time."""
        start_sec = _parse_timestamp(start_time)
        end_sec = _parse_timestamp(end_time)
        return [
            e for e in self.events
            if start_sec <= _parse_timestamp(e.get("timestamp", "0:00")) <= end_sec
        ]

    def get_next_event(self, current_time: str) -> Optional[dict]:
        """Return the first event after current_time, or None."""
        current_sec = _parse_timestamp(current_time)
        for event in self.events:
            if _parse_timestamp(event.get("timestamp", "0:00")) > current_sec:
                return event
        return None

    def format_event_for_commentary(self, event: dict) -> str:
        """Format an event dict as a natural-language prompt for the commentary engine."""
        parts = []
        game = self.game_meta.get("game", "Unknown Game")
        parts.append(f"Game: {game}")
        if event.get("quarter"):
            parts.append(f"Quarter {event['quarter']}")
        parts.append(f"Time: {event.get('timestamp', '?')}")
        if event.get("score"):
            parts.append(f"Score: {event['score']}")
        event_type = event.get("event_type", "play").replace("_", " ").title()
        parts.append(f"Event: {event_type}")
        if event.get("player"):
            parts.append(f"Player: {event['player']} ({event.get('team', '')})")
        elif event.get("team"):
            parts.append(f"Team: {event['team']}")
        if event.get("description"):
            parts.append(f"Description: {event['description']}")
        return " | ".join(parts)

    def summary(self) -> str:
        game = self.game_meta.get("game", "Unknown")
        sport = self.game_meta.get("sport", "unknown sport")
        return f"{game} ({sport}) — {len(self.events)} events loaded"
