"""
inflection_tracker.py — Logs and analyzes Hume EVI prosody (inflection) over a game session.
"""

import json
from pathlib import Path
from datetime import datetime

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False


class InflectionTracker:
    """Tracks Hume EVI prosody scores over time to build an inflection timeline."""

    TRACKED_EMOTIONS = ["excitement", "enthusiasm", "joy", "surprise", "calmness", "admiration"]

    def __init__(self):
        self._timeline: list[dict] = []

    def log_inflection(self, timestamp: str, event_type: str, prosody_scores: dict):
        """Log prosody scores for a specific game moment."""
        entry = {
            "timestamp": timestamp,
            "event_type": event_type,
            "logged_at": datetime.now().isoformat(),
        }
        for emotion in self.TRACKED_EMOTIONS:
            entry[emotion] = prosody_scores.get(emotion, 0.0)
        entry["composite_excitement"] = (
            entry.get("excitement", 0) * 0.35
            + entry.get("enthusiasm", 0) * 0.30
            + entry.get("joy", 0) * 0.20
            + entry.get("surprise", 0) * 0.15
        )
        self._timeline.append(entry)

    def get_timeline(self):
        """Return timeline as a pandas DataFrame (if available) or list of dicts."""
        if HAS_PANDAS:
            return pd.DataFrame(self._timeline)
        return self._timeline

    def get_peak_moments(self, top_n: int = 5) -> list[dict]:
        """Return the top N moments by composite excitement score."""
        return sorted(
            self._timeline,
            key=lambda e: e.get("composite_excitement", 0),
            reverse=True,
        )[:top_n]

    def export_json(self, filepath: str | Path):
        """Save the full inflection timeline to JSON."""
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._timeline, f, indent=2)

    def clear(self):
        self._timeline = []

    @property
    def entry_count(self) -> int:
        return len(self._timeline)
