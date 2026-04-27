#!/usr/bin/env python3
"""
main.py — CLI entry point for Commentary AI Sports Commentator.

Usage:
  python main.py --mode demo                           # Text only, no API keys needed
  python main.py --mode voice --no-play                # Template + Hume TTS (save audio files)
  python main.py --mode voice                          # Template + Hume TTS (play audio aloud)
  python main.py --mode live --style dramatic          # LLM + Hume TTS (full pipeline)
"""

import sys
import time
import random
import argparse
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv()

try:
    from rich.console import Console
    from rich.panel import Panel
    HAS_RICH = True
    console = Console()
except ImportError:
    HAS_RICH = False
    console = None

from src.log_parser import GameLogParser
from src.inflection_tracker import InflectionTracker
from src.session_logger import CommentarySessionLogger


def print_banner():
    if HAS_RICH:
        console.print(Panel.fit(
            "[bold yellow]COMMENTARY[/bold yellow]\n[dim]AI Sports Commentator[/dim]",
            border_style="yellow",
        ))
    else:
        print("=" * 50)
        print("  COMMENTARY — AI Sports Commentator")
        print("=" * 50)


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
    print_banner()
    print(f"\nLoading: {args.log}")

    parser = GameLogParser()
    parser.load(args.log)
    print(f"Game: {parser.summary()}\n")
    print("Mode: DEMO (template commentary, no API keys needed)\n")

    tracker = InflectionTracker()
    session_logger = CommentarySessionLogger(log_dir=str(ROOT / "logs"))
    game_name = parser.game_meta.get("game", "Unknown Game")
    sport = parser.game_meta.get("sport", "basketball")
    log_path = session_logger.start_session(game_name, sport, style=args.style)
    print(f"Session log: {log_path}\n")
    print("-" * 60)

    for event in parser.events:
        timestamp = event.get("timestamp", "?")
        event_type = event.get("event_type", "play")
        score = event.get("score", "?")

        commentary = _template_commentary(event)

        mock_prosody = {
            e: round(random.uniform(0.4, 0.95), 2)
            for e in InflectionTracker.TRACKED_EMOTIONS
        }
        tracker.log_inflection(timestamp, event_type, mock_prosody)
        session_logger.log_event(event, commentary, mock_prosody)

        if HAS_RICH:
            console.print(f"\n[dim]{timestamp}[/dim]  [bold]{score}[/bold]")
            console.print(Panel(commentary, border_style="cyan"))
        else:
            print(f"\n[{timestamp}] [{score}]")
            print(f"  >> {commentary}")

        time.sleep(args.delay)

    print("\n" + "-" * 60)
    summary = session_logger.end_session()
    print(f"\nSession complete. {summary['summary']['total_events_commented']} events commented.")
    print("\nPeak Excitement Moments:")
    for p in tracker.get_peak_moments(top_n=3):
        print(f"  [{p['timestamp']}] {p['event_type']} — {p.get('composite_excitement', 0):.0%}")


def run_voice(args):
    """Voice mode: template commentary + Hume TTS (no LLM key needed)."""
    print_banner()
    print(f"\nLoading: {args.log}")

    parser = GameLogParser()
    parser.load(args.log)
    print(f"Game: {parser.summary()}\n")
    print("Mode: VOICE (template commentary + Hume TTS)\n")

    from src.hume_voice import HumeVoiceClient
    hume = HumeVoiceClient()
    tracker = InflectionTracker()
    session_logger = CommentarySessionLogger(log_dir=str(ROOT / "logs"))
    game_name = parser.game_meta.get("game", "Unknown Game")
    sport = parser.game_meta.get("sport", "basketball")
    log_path = session_logger.start_session(game_name, sport, style=args.style)
    print(f"Session log: {log_path}\n")

    audio_dir = ROOT / "logs" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    print("-" * 60)

    for i, event in enumerate(parser.events):
        timestamp = event.get("timestamp", "?")
        event_type = event.get("event_type", "play")
        score = event.get("score", "?")

        commentary = _template_commentary(event)

        if HAS_RICH:
            console.print(f"\n[dim]{timestamp}[/dim]  [bold]{score}[/bold]")
            console.print(Panel(commentary, border_style="green"))
        else:
            print(f"\n[{timestamp}] [{score}]")
            print(f"  >> {commentary}")

        # Voice intensity hint based on event type
        intensity_map = {
            "dunk": "Extremely excited, shouting sports commentator",
            "buzzer_beater": "Ecstatic, screaming sports commentator at peak excitement",
            "game_winner": "Euphoric, once-in-a-lifetime call from a sports commentator",
            "three_pointer": "Excited, energetic sports commentator",
            "block": "Shocked, amazed sports commentator",
            "steal": "Surprised, rapid-fire sports commentator",
            "fast_break": "Fast-paced, urgent sports commentator",
            "halftime": "Calm, analytical sports commentator reflecting on the half",
            "timeout": "Measured, conversational sports commentator during a break",
        }
        voice_desc = intensity_map.get(event_type, "Energetic male sports commentator")

        result = hume.speak(commentary, description=voice_desc)

        if result.get("audio"):
            audio_path = str(audio_dir / f"event_{i:03d}_{event_type}.mp3")
            if not args.no_play:
                hume.play_audio(result["audio"], save_path=audio_path)
            else:
                with open(audio_path, "wb") as f:
                    f.write(result["audio"])
            dur = result.get("duration", 0)
            print(f"  🔊 {dur:.1f}s audio → {audio_path}")

        mock_prosody = {
            e: round(random.uniform(0.4, 0.95), 2)
            for e in InflectionTracker.TRACKED_EMOTIONS
        }
        tracker.log_inflection(timestamp, event_type, mock_prosody)
        session_logger.log_event(event, commentary, mock_prosody)
        time.sleep(args.delay)

    print("\n" + "-" * 60)
    summary = session_logger.end_session()
    print(f"\nVoice session complete. {summary['summary']['total_events_commented']} events voiced.")
    print(f"Audio files saved to: {audio_dir}")


def run_live(args):
    """Full live mode: LLM commentary + Hume TTS voice."""
    print_banner()
    print(f"\nLoading: {args.log}")

    parser = GameLogParser()
    parser.load(args.log)
    print(f"Game: {parser.summary()}\n")
    print("Mode: LIVE (LLM + Hume TTS)\n")

    try:
        from src.commentary_engine import CommentaryEngine
        engine = CommentaryEngine(provider=args.provider, temperature=0.85)
        print(f"LLM: {args.provider} / {engine.model}")
    except Exception as e:
        print(f"⚠ LLM unavailable ({e}) — falling back to templates")
        engine = None

    from src.hume_voice import HumeVoiceClient
    hume = HumeVoiceClient()
    tracker = InflectionTracker()
    session_logger = CommentarySessionLogger(log_dir=str(ROOT / "logs"))
    game_name = parser.game_meta.get("game", "Unknown Game")
    sport = parser.game_meta.get("sport", "basketball")
    log_path = session_logger.start_session(game_name, sport, style=args.style)
    print(f"Session log: {log_path}\n")

    audio_dir = ROOT / "logs" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    print("-" * 60)

    for i, event in enumerate(parser.events):
        event_prompt = parser.format_event_for_commentary(event)
        timestamp = event.get("timestamp", "?")
        event_type = event.get("event_type", "play")
        score = event.get("score", "?")

        if engine:
            try:
                commentary = engine.generate_commentary(event_prompt, style=args.style)
            except Exception as e:
                print(f"  [LLM error: {e}]")
                commentary = _template_commentary(event)
        else:
            commentary = _template_commentary(event)

        if HAS_RICH:
            console.print(f"\n[dim]{timestamp}[/dim]  [bold]{score}[/bold]")
            console.print(Panel(commentary, border_style="magenta"))
        else:
            print(f"\n[{timestamp}] [{score}]")
            print(f"  >> {commentary}")

        result = hume.speak(commentary)
        if result.get("audio"):
            audio_path = str(audio_dir / f"live_{i:03d}_{event_type}.mp3")
            if not args.no_play:
                hume.play_audio(result["audio"], save_path=audio_path)
            else:
                with open(audio_path, "wb") as f:
                    f.write(result["audio"])

        prosody = result.get("prosody", {})
        if not prosody:
            prosody = {e: round(random.uniform(0.4, 0.95), 2) for e in InflectionTracker.TRACKED_EMOTIONS}
        tracker.log_inflection(timestamp, event_type, prosody)
        session_logger.log_event(event, commentary, prosody)
        time.sleep(args.delay)

    print("\n" + "-" * 60)
    summary = session_logger.end_session()
    print(f"\nLive session complete. {summary['summary']['total_events_commented']} events commented.")


def main():
    ap = argparse.ArgumentParser(
        description="Commentary — AI Sports Commentator CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("--log", default="data/sample_game_log.json",
                    help="Path to a game-log JSON file (see data/sample_game_log.json)")
    ap.add_argument("--mode", choices=["demo", "voice", "live"], default="demo",
                    help="demo=text only, voice=template+Hume TTS, live=LLM+Hume TTS")
    ap.add_argument("--style", choices=["excited", "calm", "dramatic"], default="excited",
                    help="Commentary energy (default: excited)")
    ap.add_argument("--provider", choices=["anthropic", "openai"], default="openai",
                    help="LLM provider for live mode (default: openai)")
    ap.add_argument("--youtube-id", help="YouTube video ID (live mode)")
    ap.add_argument("--delay", type=float, default=1.5,
                    help="Seconds between plays (default: 1.5)")
    ap.add_argument("--no-play", action="store_true", help="Save audio files without playing them")
    args = ap.parse_args()

    if args.mode == "demo":
        run_demo(args)
    elif args.mode == "voice":
        run_voice(args)
    else:
        run_live(args)


if __name__ == "__main__":
    main()
