"""Shared pieces for the page tests."""

import json

from src.types import AudioChunk, GameInfo, Line, Priority, Team

GAME = GameInfo(
    game_id=5,
    home=Team(1, "Harbor City", "Herons", "HCH"),
    away=Team(2, "Mesa Ridge", "Comets", "MRC"),
    players={},
    state="live",
    paced_by="arrival",
)


def line(line_id=1, text="Velmont scores.", **changes):
    fields = {
        "id": line_id,
        "speaker": "play_by_play",
        "text": text,
        "priority": Priority.NORMAL,
        "play_keys": (12,),
        "arrived_at": 100.0,
        "expires_at": 105.0,
        "source": "model",
        "fact_ids": (),
        "check": "Names and score match the play.",
    }
    return Line(**(fields | changes))


def chunk(line_id=1, pcm=b"\x01\x02" * 4, sample_rate=24000, last=False):
    return AudioChunk(line_id, pcm, sample_rate, last)


def waiting(tab):
    """Everything queued for a tab: dicts for JSON, bytes for audio."""
    return [m if isinstance(m, bytes) else json.loads(m) for m in tab.drain()]


def kinds(messages):
    return ["audio" if isinstance(m, bytes) else m["type"] for m in messages]


def say(hub, tab, **message):
    hub.receive(tab, json.dumps(message))
