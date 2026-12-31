#!/usr/bin/env python3
"""
main.py: text-only demo of the old prototype.

The live radio booth is being built under src/. This stays until it is ready.

Usage:
  uv run python main.py
"""

import argparse
import time
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from src.log_parser import GameLogParser
from src.session_logger import CommentarySessionLogger

ROOT = Path(__file__).parent


def _template_commentary(event: dict) -> str:
    """Generate template-based commentary for demo mode (no LLM needed)."""
    desc = event.get("description", "")
    event_type = event.get("event_type", "play")
    player = event.get("player", "")
    team = event.get("team", "")

    templates = {
        "tip_off": f"And we're underway! {desc}",
        "shot_made": f"SCORE! {player} with the bucket for {team}! {desc}",
        "three_pointer": f"FROM DOWNTOWN! {player} drains the three! {desc}",
        "dunk": f"THROWDOWN! {player} SLAMS it home! The crowd is on their feet! {desc}",
        "block": f"REJECTED! {player} says NOT IN MY HOUSE! {desc}",
        "steal": f"PICKED OFF! {player} with the takeaway! {desc}",
        "turnover": f"Oh no! {player} gives it away! {desc}",
        "free_throw": f"{player} steps to the line... {desc}",
        "free_throw_miss": f"The free throw is off the mark! {desc}",
        "foul": f"Whistle blows! Foul called. {desc}",
        "timeout": f"Timeout on the floor. {desc}",
        "fast_break": f"Here they come! {player} pushing the pace! {desc}",
        "buzzer_beater": f"AT THE BUZZER! {player} — ARE YOU KIDDING ME?! {desc}",
        "scoring_run": f"What a run! {team} is on FIRE right now! {desc}",
        "halftime": f"And that's the half! {desc}",
        "game_winner": f"GAME OVER! {player} WINS IT! UNBELIEVABLE! {desc}",
    }
    return templates.get(event_type, f"{desc}")


def run_demo(args):
    console = Console()
    parser = GameLogParser()
    parser.load(args.log)
    console.print(f"{parser.summary()}\nDemo: template lines, no keys needed.")

    session_logger = CommentarySessionLogger(log_dir=str(ROOT / "logs"))
    session_logger.start_session(
        parser.game_meta.get("game", "Unknown Game"),
        parser.game_meta.get("sport", "basketball"),
    )
    for event in parser.events:
        commentary = _template_commentary(event)
        session_logger.log_event(event, commentary)
        console.print(f"\n[dim]{event.get('timestamp', '?')}[/dim]  {event.get('score', '?')}")
        console.print(Panel(commentary, border_style="cyan"))
        time.sleep(args.delay)

    summary = session_logger.end_session()["summary"]
    console.print(f"\nDone. {summary['total_events_commented']} events commented.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Text-only demo of the Commentary prototype")
    ap.add_argument(
        "--log",
        default=str(ROOT / "data" / "sample_game_log.json"),
        help="Path to a game-log JSON file",
    )
    ap.add_argument("--delay", type=float, default=1.5, help="Seconds between plays (default: 1.5)")
    run_demo(ap.parse_args(argv))


if __name__ == "__main__":
    main()
