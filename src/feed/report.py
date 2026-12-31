"""Measure a recording: how late the feed is, and how it misbehaves.

uv run python -m src.feed.report GAME_ID
"""

import argparse
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median, quantiles

from src.feed.mark import read_marks
from src.feed.match import PollFilter, compare
from src.feed.parse import parse_play
from src.feed.record import RECORDINGS, describe
from src.feed.recording import RecordingError, load_game, read_polls
from src.types import Play

MOST_SECONDS_BEHIND = 60
MOST_NEW_PER_POLL = 3
_ASSIST = re.compile(r"\((.+?) assists\)")


@dataclass(slots=True)
class FeedReport:
    game: str
    polls: int = 0
    failed_polls: int = 0
    distrusted_polls: int = 0  # suddenly empty or much shorter
    longest_gap: float = 0.0  # between answers

    median_delay: float | None = None  # arrival compared with the feed's own play time
    slow_delay: float | None = None  # nine in ten plays are quicker
    worst_delay: float | None = None
    behind_broadcast: float | None = None  # median, from baskets a viewer marked
    marks_matched: int = 0
    marks_unmatched: int = 0

    median_new_per_poll: float | None = None  # polls with any new play
    most_new_in_a_poll: int = 0

    edits: int = 0
    removals: int = 0
    polls_with_new_numbers: int = 0  # `order` moved
    polls_with_score_fixes: int = 0
    empty_clocks: int = 0
    empty_wallclocks: int = 0
    unreadable: list[str] = field(default_factory=list)
    unknown_players: set[int] = field(default_factory=set)
    sides_agree: int = 0
    sides_reversed: int = 0
    scorer_listed_first: int = 0
    scorer_listed_later: int = 0
    play_types: Counter[str] = field(default_factory=Counter)


def summarise(folder: Path) -> FeedReport:
    saved = load_game(folder)
    report = FeedReport(game=describe(saved["game"]))
    names = _names(saved)
    poll_filter = PollFilter()
    unreadable: dict[str, None] = {}  # keeps order, drops repeats
    before: list[Play] | None = None
    answered_at: float | None = None
    delays: list[float] = []
    sizes: list[int] = []
    arrivals: list[tuple[float, Play]] = []

    for poll in read_polls(folder):
        report.polls += 1
        if poll.plays is None:
            report.failed_polls += 1
            continue
        if answered_at is not None:
            report.longest_gap = max(report.longest_gap, poll.arrived_at - answered_at)
        answered_at = poll.arrived_at
        if not poll_filter.accept(len(poll.plays)):
            report.distrusted_polls += 1
            continue
        if poll.same and before is not None:
            continue

        after = _readable(poll.plays, unreadable)
        if before is not None:  # plays in the first answer were there before we joined
            diff = compare(before, after)
            report.edits += len(diff.edited)
            report.removals += len(diff.removed)
            report.polls_with_new_numbers += bool(diff.shifted)
            report.polls_with_score_fixes += bool(diff.rescored)
            if diff.new:
                sizes.append(len(diff.new))
            arrivals += [(poll.arrived_at, play) for play in diff.new]
            delays += [poll.arrived_at - p.wallclock for p in diff.new if p.wallclock is not None]
        before = after

    if delays:
        report.median_delay = median(delays)
        report.slow_delay = quantiles(delays, n=10)[-1] if len(delays) > 1 else delays[0]
        report.worst_delay = max(delays)
    if sizes:
        report.median_new_per_poll = median(sizes)
        report.most_new_in_a_poll = max(sizes)
    report.unreadable = list(unreadable)
    _describe_plays(report, before or [], names, saved["game"]["home_team"]["id"])
    _compare_with_broadcast(report, folder, arrivals)
    return report


def _names(saved: dict) -> dict[int, str]:
    people = saved["players"] + [entry["player"] for entry in saved["lineups"] if "player" in entry]
    return {p["id"]: f"{p['first_name']} {p['last_name']}" for p in people}


def _readable(raws: list[dict], unreadable: dict[str, None]) -> list[Play]:
    plays = []
    for raw in raws:
        try:
            plays.append(parse_play(raw))
        except ValueError as error:
            unreadable.setdefault(f"{error}: {raw.get('text', raw)}")
    return plays


def _describe_plays(
    report: FeedReport, plays: list[Play], names: dict[int, str], home_id: int
) -> None:
    earlier: Play | None = None
    for play in plays:
        report.play_types[play.type] += 1
        report.empty_clocks += play.clock is None
        report.empty_wallclocks += play.wallclock is None
        report.unknown_players |= set(play.player_ids) - names.keys()

        if earlier is not None and play.scoring and play.team_id is not None:
            home_rose = play.home_score > earlier.home_score
            away_rose = play.away_score > earlier.away_score
            if home_rose != away_rose:
                if home_rose == (play.team_id == home_id):
                    report.sides_agree += 1
                else:
                    report.sides_reversed += 1
        earlier = play

        if play.scoring and _ASSIST.search(play.text) and len(play.player_ids) > 1:
            order = [play.text.startswith(names.get(p, "\0")) for p in play.player_ids]
            if order[0]:
                report.scorer_listed_first += 1
            elif any(order):
                report.scorer_listed_later += 1


def _compare_with_broadcast(
    report: FeedReport, folder: Path, arrivals: list[tuple[float, Play]]
) -> None:
    behind = []
    for seen in read_marks(folder):
        gaps = [
            arrived_at - seen.seen_at
            for arrived_at, play in arrivals
            if play.scoring and frozenset((play.home_score, play.away_score)) == seen.score
        ]
        if gaps:
            behind.append(min(gaps, key=abs))
    report.marks_matched = len(behind)
    report.marks_unmatched = len(read_marks(folder)) - len(behind)
    if behind:
        report.behind_broadcast = median(behind)


def to_text(r: FeedReport) -> str:
    lines = [
        r.game,
        f"{r.polls} polls: {r.failed_polls} failed, {r.distrusted_polls} suddenly short. "
        f"Longest wait for an answer: {r.longest_gap:.0f} s.",
        "",
        "How late",
    ]
    if r.median_delay is None:
        lines.append("  No new plays with a time arrived while recording.")
    else:
        lines.append(
            f"  After the feed's own play time: {r.median_delay:.0f} s typical, "
            f"{r.slow_delay:.0f} s for the slowest tenth, {r.worst_delay:.0f} s worst."
        )
    if r.behind_broadcast is None:
        lines.append("  No baskets marked, so there is no comparison with a broadcast.")
    else:
        side = "behind" if r.behind_broadcast >= 0 else "ahead of"
        lines.append(
            f"  {abs(r.behind_broadcast):.0f} s {side} your broadcast "
            f"({r.marks_matched} baskets matched, {r.marks_unmatched} not)."
        )
    if r.median_new_per_poll is not None:
        lines += [
            "",
            "How lumpy",
            f"  {r.median_new_per_poll:g} new plays typical when any arrive, "
            f"{r.most_new_in_a_poll} at most.",
        ]
    sides = "no baskets to judge by"
    if r.sides_agree or r.sides_reversed:
        sides = f"{r.sides_agree} baskets right, {r.sides_reversed} REVERSED"
        if not r.sides_reversed:
            sides = f"all {r.sides_agree} baskets right"
    lines += [
        "",
        "Surprises",
        f"  Edited plays: {r.edits}. Removed plays: {r.removals}.",
        f"  Polls that renumbered plays: {r.polls_with_new_numbers}. "
        f"Polls that fixed the running score: {r.polls_with_score_fixes}.",
        f"  No game clock: {r.empty_clocks}. No play time: {r.empty_wallclocks}.",
        f"  Players not on the roster: {len(r.unknown_players)} {sorted(r.unknown_players) or ''}",
        f"  Home and away scores: {sides}.",
        f"  Assisted baskets: scorer listed first {r.scorer_listed_first}, "
        f"later {r.scorer_listed_later}.",
        f"  Unreadable plays: {len(r.unreadable)}",
        *(f"    {problem}" for problem in r.unreadable[:5]),
        "",
        "Play types",
        *(f"  {count:4}  {name}" for name, count in r.play_types.most_common()),
        "",
    ]
    stops = []
    if r.behind_broadcast is not None and r.behind_broadcast > MOST_SECONDS_BEHIND:
        stops.append(f"the feed is more than {MOST_SECONDS_BEHIND} s behind the broadcast")
    if r.median_new_per_poll is not None and r.median_new_per_poll > MOST_NEW_PER_POLL:
        stops.append(f"plays usually arrive more than {MOST_NEW_PER_POLL} at a time")
    if r.sides_agree and r.sides_reversed:
        stops.append("the score sides are mixed")
    lines.append(f"STOP AND DECIDE: {'; '.join(stops)}." if stops else "Nothing stops the plan.")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure a recorded game")
    parser.add_argument("recording", help="a game id, or the path of a recording")
    recording = parser.parse_args().recording
    try:
        folder = RECORDINGS / recording if recording.isdigit() else Path(recording)
        print(to_text(summarise(folder)))
    except RecordingError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
