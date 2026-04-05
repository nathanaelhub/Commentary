"""
session_logger.py — Logs full Commentary sessions to timestamped JSON files.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional


class CommentarySessionLogger:
    """Creates and manages timestamped session logs for each commentary session."""

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._session: Optional[dict] = None
        self._filepath: Optional[Path] = None

    def start_session(self, game: str, sport: str = "basketball", style: str = "excited") -> str:
        """Initialize a new commentary session and return the log file path."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"session_{sport}_{ts}.json"
        self._filepath = self.log_dir / filename
        self._session = {
            "session_id": ts,
            "game": game,
            "sport": sport,
            "style": style,
            "started_at": datetime.now().isoformat(),
            "ended_at": None,
            "events": [],
            "summary": None,
        }
        self._save()
        return str(self._filepath)

    def log_event(self, event: dict, commentary: str, prosody: Optional[dict] = None):
        """Append an event and its commentary to the active session."""
        if self._session is None:
            raise RuntimeError("Call start_session() before logging events.")
        self._session["events"].append({
            "game_timestamp": event.get("timestamp", "?"),
            "event_type": event.get("event_type", "unknown"),
            "player": event.get("player"),
            "team": event.get("team"),
            "score": event.get("score"),
            "commentary_text": commentary,
            "prosody_scores": prosody or {},
            "logged_at": datetime.now().isoformat(),
        })
        self._save()

    def end_session(self) -> dict:
        """Finalize the session, write summary, and return it."""
        if self._session is None:
            raise RuntimeError("No active session.")
        self._session["ended_at"] = datetime.now().isoformat()
        self._session["summary"] = {
            "total_events_commented": len(self._session["events"]),
            "session_duration_sec": self._compute_duration(),
            "top_events": self._session["events"][:3],
        }
        self._save()
        result = self._session.copy()
        self._session = None
        return result

    def _compute_duration(self) -> float:
        if not self._session:
            return 0.0
        try:
            start = datetime.fromisoformat(self._session["started_at"])
            return (datetime.now() - start).total_seconds()
        except Exception:
            return 0.0

    def _save(self):
        if self._filepath and self._session:
            with open(self._filepath, "w", encoding="utf-8") as f:
                json.dump(self._session, f, indent=2)

    def list_sessions(self) -> list[Path]:
        return sorted(self.log_dir.glob("session_*.json"), reverse=True)

    def load_session(self, filepath: str | Path) -> dict:
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
