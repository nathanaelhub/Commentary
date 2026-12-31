"""Note when you see baskets on a broadcast, to compare with the feed.

uv run python -m src.feed.mark GAME_ID

Run it beside the recorder. Press Enter the moment a basket goes in, then type the new
score. Five or more baskets make a fair comparison.
"""

import argparse
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from src.clock import ScaledClock
from src.feed.record import RECORDINGS
from src.ports import Clock

MARKS_FILE = "marks.jsonl"


@dataclass(frozen=True, slots=True)
class Mark:
    seen_at: float
    score: frozenset[int]  # either way round, since broadcasts differ


def mark(
    folder: Path,
    clock: Clock,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
) -> None:
    saved = 0
    while True:
        if ask("Enter when a basket goes in (q to finish): ").strip().lower() == "q":
            break
        seen_at = clock.now()
        while (score := _score(ask("  New score, such as 54-51: "))) is None:
            say("  I need two numbers.")
        with (Path(folder) / MARKS_FILE).open("a", encoding="utf-8") as file:
            file.write(json.dumps({"seen_at": seen_at, "score": score}) + "\n")
        saved += 1
    say(f"Saved {saved} baskets.")


def read_marks(folder: Path) -> list[Mark]:
    path = Path(folder) / MARKS_FILE
    if not path.exists():
        return []
    entries = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return [Mark(e["seen_at"], frozenset(e["score"])) for e in entries]


def _score(text: str) -> list[int] | None:
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    return numbers if len(numbers) == 2 else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Mark baskets you see on a broadcast")
    parser.add_argument("game_id", type=int)
    folder = RECORDINGS / str(parser.parse_args().game_id)
    if not folder.exists():
        sys.exit(f"Start the recorder first: there is no {folder}")
    try:
        mark(folder, ScaledClock())
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Every basket so far is saved.")


if __name__ == "__main__":
    main()
