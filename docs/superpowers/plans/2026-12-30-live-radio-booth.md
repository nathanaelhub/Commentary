# Live radio booth: build plan

> **For agentic workers:** work tests-first and use superpowers:executing-plans.
> Steps use checkboxes (`- [ ]`) for tracking.

**Goal:** Open a web page, pick an NBA game, and hear two AI announcers call it with
correct names and scores.

**Architecture:** `feed → director → writer → fact check → voice → scheduler → page`.
Four parts (`src/feed`, `src/booth`, `src/voice`, `src/web`) share only `src/types.py`
and `src/ports.py`, so they can be built in parallel and tested against fakes.

**Spec:** [2026-12-28-live-radio-booth-design.md](../specs/2026-12-28-live-radio-booth-design.md).
Acceptance checks A1 to A8 are defined there.

**Order:** Tasks 1 to 3, then the four parts of Task 4 at once, then 5 and 6. "The owner"
approves every merge, picks the voices, and supplies the keys.

## Global constraints

- Python 3.13, `uv` with a committed `uv.lock`. Run modules as `python -m src.x`, never `python src/x.py` (`src/types.py` would hide Python's own `types`).
- Tests use no network and no keys; `tests/conftest.py` blocks outside connections.
- Keys come from `.env` only, and are never logged, shown or accepted by the page.
- `anthropic` 2.x: never send `temperature`. Live model `claude-haiku-5-5`, pregame `claude-opus-5-6`.
- Every component takes time from the injected clock. No direct `time.time()` or `asyncio.sleep()` in `src/feed`, `src/booth`, `src/voice`.
- Real-game recordings stay in git-ignored `recordings/`. Invented games use invented people and teams.
- Expiry: P3 8 s, P2 5 s, P1 3 s, counted from arrival. Filler after 6 s of silence. P3 lets P2 finish if under 0.7 s remains.

## Review focus (likely real-world problems, each pinned to a test)

1. A player missing from the roster: called by team, never by a guessed name (A, C).
2. An early score correction changes every later play's running score: one correction, not dozens (A).
3. Feed returns an empty list, an error or a rate limit: the page says so and no play is treated as removed (A, D).
4. Two players share a surname: full names are used (C).
5. Browser blocks autoplay, or the page is reloaded mid-game: clear Start button, transcript restored, no old audio replayed (D).

---

## Task 1: Settings and design merge

- [x] On `spec/live-radio-booth`, set the spec status to "approved by owner 2026-12-30", add the three planning findings, commit, push.
- [x] Settings: squash-merge only, squash title and body from the PR, auto-delete merged branches. (Secret scanning and push protection are already on.)
- [x] `gh pr merge 2 --squash`, confirm `MERGED <sha>`, sync local `main`.

Branch protection waits for Task 2, because GitHub needs the check to have run once.

## Task 2: Foundation (issue, `chore/foundation`, PR)

**Create:** `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml`, `.github/pull_request_template.md`, `tests/conftest.py`, `src/types.py`, `src/ports.py`, `src/clock.py`, `docs/superpowers/plans/2026-12-30-live-radio-booth.md` (this plan)
**Delete:** `src/hume_voice.py`, `src/transcript_scraper.py`, `src/rag_pipeline.py`, `interfaces/`, `config.yaml`, `PROJECT_SUMMARY.txt`, `QUICK_START.md`, `requirements.txt`
**Modify:** `main.py` (demo mode only, no excitement numbers), `setup.sh` (`uv sync`), `.env.example` (the four keys), `.gitignore` (`/recordings/`, `/.worktrees/`), `README.md` (short, honest "being rebuilt" note)

Other old files stay untouched until Task 5, so agents never collide over them.

**Shared types** (frozen dataclasses, `src/types.py`):

```python
class Priority(IntEnum): FILLER = 0; MINOR = 1; NORMAL = 2; BIG = 3

Team(id: int, city: str, name: str, abbr: str)
Player(id: int, first: str, last: str, team_id: int)
GameInfo(game_id: int, home: Team, away: Team, players: Mapping[int, Player],
         state: Literal["pre", "live", "final"], paced_by: Literal["arrival", "wallclock"])
Play(order: int, type: str, text: str, period: int, clock: float | None,   # seconds left
     home_score: int, away_score: int, scoring: bool, points: int,
     team_id: int | None, player_ids: tuple[int, ...], wallclock: float | None)
GameEvent(key: int, kind: Literal["new", "changed", "removed"], play: Play,
          previous: Play | None)          # key is ours and never changes, unlike order
Batch(arrived_at: float, events: tuple[GameEvent, ...], snapshot: bool,  # snapshot = joined mid-game
      score_confirmed: bool)              # rising side matches the scoring team
Line(id: int, speaker: Literal["play_by_play", "colour"], text: str, priority: Priority,
     play_keys: tuple[int, ...], arrived_at: float, expires_at: float | None,
     source: Literal["model", "template", "recap", "correction"],
     fact_ids: tuple[str, ...], check: str)
AudioChunk(line_id: int, pcm: bytes, sample_rate: int, last: bool)       # mono, 16-bit
Scoreboard(home: int, away: int, period: int, clock: float | None, confirmed: bool)
LineState(line_id: int, state: Literal["queued", "speaking", "done", "cut", "dropped"])
Excitement(line_id: int, value: float)                                   # 0 to 1, measured
Status(part: Literal["feed", "writer", "voice"], ok: bool, message: str)
```

**Interfaces** (`src/ports.py`, Protocols):

```python
Clock:  now() -> float                      # epoch seconds
        async sleep(seconds: float) -> None
Feed:   async info() -> GameInfo
        batches() -> AsyncIterator[Batch | Status]
Voice:  stream(line: Line) -> AsyncIterator[AudioChunk]
        async cancel(line_id: int) -> None
Sink:   async send(item: Line | AudioChunk | Scoreboard | LineState | Excitement | Status) -> None
        position(line_id: int) -> float | None    # seconds played, None if nobody is listening
```

**Clocks** (`src/clock.py`): `ScaledClock(rate: float = 1.0)` for real use; `ManualClock(start: float)` with `async run_for(seconds: float)`, which wakes sleepers in time order so a whole game tests in moments.

- [ ] Tests first: `test_scaled_clock_runs_ten_times_faster`, `test_manual_clock_wakes_sleepers_in_time_order`, `test_manual_clock_runs_sleepers_added_while_running`, `test_types_are_frozen`, `test_outside_network_is_blocked`, `test_demo_mode_runs_without_keys`.
- [ ] Implement until green. CI job `checks`: `uv sync --locked --all-groups`, `ruff check`, `ruff format --check`, `pytest`; read-only token; actions pinned to commit SHAs.
- [ ] Open the PR, wait for green, then protect `main`: PR required, `checks` required and up to date, no force-push, admins included, zero approvals needed. Then ask the owner to approve the merge.

## Task 3: Invented game, recorder and feed report (issue, `feat/recorder`, PR)

**Create:** `src/feed/client.py`, `src/feed/record.py`, `src/feed/recording.py`, `src/feed/report.py`, `src/feed/mark.py`, `scripts/make_invented_game.py`, `data/invented_game/`

Also `src/feed/parse.py` and `src/feed/match.py`: the report needs to read plays and spot
changes, so they are built here and agent A builds on them.

**Recording format**, shared by real and invented games: a folder with `game.json` (raw game and players) and `polls.jsonl.gz`. Each poll is its own gzip member holding `{"arrived_at", "plays": [raw]}`, `{"arrived_at", "same": true}` or `{"arrived_at", "error"}`, so a crash loses at most one line and unchanged polls cost almost nothing.

```python
Client(key: str, http: httpx.AsyncClient)
    async games(day: date) -> list[dict];  async game(game_id: int) -> dict
    async plays(game_id: int) -> list[dict];  async players(team_ids: list[int]) -> list[dict]
    async lineups(game_id: int) -> list[dict]
RecordingWriter(folder: Path).poll(arrived_at: float, plays: list[dict] | None, error: str | None)
read_polls(folder: Path) -> Iterator[Poll]
summarise(folder: Path) -> FeedReport
```

- Recorder: `python -m src.feed.record --list 2026-12-31`, then `... record GAME_ID`. Polls every 2 s, honours `Retry-After`, backs off to 30 s at most on errors, and stops 5 minutes after the final so late edits are kept.
- Marker: `python -m src.feed.mark FOLDER`. The viewer presses Enter on seeing a basket, then types the score; the report matches it to the feed by score.
- Report: delay (median, 90th percentile, worst), new plays per poll, edits, removals, `order` shifts, empty clocks, unknown players, score-side mismatches, participant order on assisted baskets, and every play type seen with its count.

**Invented game:** the last 6 game-minutes of a close fourth quarter, 56 plays over about 12 real minutes. The script computes scores from the plays. It must contain: every P3 kind; a batch of 5 plays; a changed scorer; an overturned basket; an early score correction; an `order` renumbering; an empty clock and a `53.4` clock; a play arriving 40 s late; an empty poll and an error; a silence over 10 s; two players with one surname; a player missing from the roster.

- [ ] Tests first: `test_half_written_last_poll_is_ignored`, `test_unchanged_poll_is_stored_as_same`, `test_rate_limit_waits_retry_after`, `test_key_never_appears_in_errors_or_files`, `test_recorder_stops_five_minutes_after_final`, `test_invented_scores_add_up`, `test_invented_game_contains_every_required_case`, `test_report_counts_match_invented_game`, `test_mark_matches_by_score`.
- [ ] Implement, PR, green CI, ask the owner to merge.

## Task 4: Four agents in parallel

Each gets its own worktree (`.worktrees/<lane>`) and branch, this plan and the spec, and works tests-first. **Agents edit only their own folder and its tests**; a shared-type change goes to the lead. Agents commit; the lead reads each diff and opens the PRs.

### A. Feed (`feat/feed`, `src/feed/`)

Uses `parse_play`, `compare` and `PollFilter` from Task 3. `Differ.update(plays: list[Play]) -> list[GameEvent]`; `LiveFeed(client, game_id, clock)` and `ReplayFeed(folder, clock)`, both implementing `Feed`.

- Match on content first (period, clock, type, participants, wallclock), pairing repeats in order, then on `order`. A play whose `order` alone changed produces nothing.
- When only running scores change, emit one `changed` event, on the earliest affected play.
- Score sides: compare each scoring play's rising side with its team. After 3 baskets agree, set `score_confirmed`; if all 3 are reversed, swap the sides and confirm. If they are mixed, stay unconfirmed.
- `removed` needs two good polls in a row without the play. An empty list, or one more than 5 plays shorter, counts as a bad poll and becomes a `Status`. After 3 in a row it is believed.

Tests: `test_live_and_replay_give_identical_events`, `test_renumbering_gives_no_events`, `test_two_identical_free_throws_stay_separate`, `test_early_score_correction_gives_one_event`, `test_empty_poll_removes_nothing`, `test_overturned_basket_is_removed_after_two_polls`, `test_joining_midgame_is_one_snapshot`, `test_clock_formats` (`"4:45"` is 285.0, `"53.4"` is 53.4, null is None), `test_unrecorded_game_is_paced_by_wallclock`, `test_unknown_player_keeps_id_without_name`, `test_swapped_score_sides_are_corrected`, `test_mixed_score_sides_stay_unconfirmed`.

### B. Voice (`feat/voice`, `src/voice/`, `scripts/voice_test.py`)

`FakeVoice(clock)` (silent, 2.7 words a second); `measure(pcm: bytes, rate: int, baseline: Baseline) -> float`, in plain numpy; adapters for Inworld TTS-2, ElevenLabs v4 Turbo and local Qwen3-TTS.

- Voice test: the same 10 lines, 2 announcers, each candidate, saved to git-ignored `recordings/voice-test/` with time to first sound. File names hide the service so the owner picks blind.
- The lead security-checks Qwen3-TTS and mlx-audio first; the agent installs neither before that.
- Only stock or designed voices. The adapters that lose are deleted after the pick.

Tests: `test_cancel_stops_within_one_chunk`, `test_cancel_after_end_is_harmless`, `test_louder_faster_higher_scores_more`, `test_same_audio_same_score`, `test_silence_is_zero_not_an_error`, `test_service_failure_raises_voice_error_without_key`.

### C. Booth (`feat/booth`, `src/booth/`)

`classify(event: GameEvent, state: GameState) -> Priority`; `Director.next(batch: Batch) -> list[Brief]`; `Writer.write(brief: Brief) -> Draft`; `Writer.pregame(info: GameInfo) -> list[Draft]`; `check(draft: Draft, brief: Brief, state: GameState) -> CheckResult`; `Scheduler(voice, sink, clock).run()`; `Booth(feed, writer, voice, sink, clock).run()`.

- **Names and numbers are slots.** The model writes `{scorer} throws it down off the feed from {assister}`, and code fills the slots from the feed. The check rejects any digit, number word or unrecognised capitalised word outside a slot, an unknown slot, and an assister placed as the scorer. A rejected line becomes a template line.
- Who scored and who assisted comes from matching roster names in the play's text. Participant order is used only if the feed report shows it is reliable.
- Pregame notes use Opus 5.6 and only facts loaded from the feed, with the same slots and checks. If they fail, the game starts without them.
- Colour lines use fact-sheet slots only. Injury, contract and career talk is blocked by word list.
- **Known limit:** a vague claim with no name or number ("they look tired") can't be proven wrong by code. The prompt forbids it and the replay review looks for it.
- The writer has 1.5 s, then the template is used. The share of template lines is reported; over 20% means the prompt or check needs work.
- P3: dunk, lead change, made shot with 1 s or less left in a period, go-ahead basket in the last 24 s of the fourth or overtime. P2 adds blocks and period ends. P1 adds missed shots, timeouts and unknown types.
- Copy style text from `src/commentary_engine.py` and template lines from `main.py`, covering every play type. The agent loads the `claude-api` skill before writing the Claude call.

Tests: `test_wrong_name_blocked`, `test_wrong_score_blocked`, `test_swapped_scorer_blocked`, `test_number_word_blocked`, `test_shared_surname_uses_full_names`, `test_unknown_player_called_by_team`, `test_big_play_cuts_filler`, `test_big_play_waits_when_normal_has_under_0_7s_left`, `test_big_play_never_cut`, `test_expired_big_play_becomes_recap`, `test_batch_line_names_every_big_play`, `test_changed_play_rewrites_unspoken_line`, `test_changed_scorer_after_airing_is_corrected_aloud`, `test_slow_writer_uses_template`, `test_unconfirmed_score_is_not_spoken`, `test_game_winner_only_after_final`, `test_filler_after_six_seconds_of_silence`, `test_no_sentence_repeats_within_five_minutes`, `test_failed_pregame_notes_do_not_block_start`.

### D. Page (`feat/web`, `src/web/`)

`create_app(hub: Hub, list_games: Callable, start: Callable, stop: Callable) -> FastAPI`, with fakes for all three in tests; `Hub` implements `Sink`. WebSocket `/ws`: JSON text for everything but audio; binary for audio (4-byte line id, then PCM). The browser reports its playback position, and `cut` empties its audio buffer at once.

- Game picker, Start/Stop, scoreboard, transcript, excitement line, and a "why it said this" panel. Plain, clean styling only: the look is decided with the owner in Task 6.
- Binds to `127.0.0.1` and checks the WebSocket origin, so another website can't start it and spend the owner's credit.

Tests: `test_late_joiner_gets_transcript_not_old_audio`, `test_cut_reaches_browser_before_next_line`, `test_position_is_none_without_listeners`, `test_feed_failure_is_shown_in_words`, `test_foreign_origin_is_refused`, `test_feed_text_is_escaped`. Then a real-browser pass: keyboard only, phone width, reload mid-game.

## Task 5: Join up and judge

- [ ] Entry point `python -m src.app` with `--live GAME_ID`, `--replay FOLDER`, `--rate 10`. Send the measured excitement of each line to the page. Move the session log across. Delete `main.py`, `src/log_parser.py`, `src/commentary_engine.py`, `src/inflection_tracker.py` and `data/sample_game_log.json` (invented plays credited to real players).
- [ ] `tests/test_acceptance.py` for A2, A4, A5 and A7 on the invented game.
- [ ] Tune timings on recorded games. A fresh reviewer agent gets the code and spec, not the builder's conclusions; what it proves gets fixed.

## Task 6: Portfolio finish

Page look (owner chooses from options), README, SECURITY.md, licence, architecture diagram, demo recording, and the static page playing the invented game. Detailed once Task 5 shows what exists.

## Decision points: stop and ask the owner

- **Feed** more than about 60 s behind the broadcast, or a median above 3 new plays per poll that has any.
- **Trial** doesn't include play-by-play: pay for a month, or build on the invented game first.
- **Local voice** slower than real time: use the preferred hosted voice.
- **Score sides** can't be reliably confirmed: agree what the announcers may say.

## Verification

1. **A1:** `uv run ruff check . && uv run pytest` passes locally and in CI, with no keys and the network blocked.
2. **A2, A4, A5, A7:** `uv run pytest tests/test_acceptance.py` on the invented game.
3. **A3:** replay two recorded real games at 1x and compare every spoken name and score with the feed. Zero wrong. Report lateness, longest silence, words a minute and template share.
4. **A6:** the owner listens to one live game from start to finish, with the page open in a browser.
5. **A8:** search the files and full history for keys and recordings before the public demo goes up.
