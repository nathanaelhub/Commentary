# Live radio booth: design

Status: approved by owner 2026-12-30.

## Intent

Commentary calls NBA games like radio. A listener opens a page, picks a live or
finished game, and hears two AI announcers call it with correct names and scores.
It is a public portfolio project, so the code, tests and process are part of the
product. Radio, not a video overlay: it makes no claim to match a TV picture.

## Goals

1. Every spoken name, score and statistic is supported by the feed.
2. Big plays are never missed and never buried under filler.
3. Any recorded game replays at real speed, so live behaviour is testable any day.
4. A visitor can hear a demo with no keys, no account and no cost to the owner.

**Non-goals:** watching video, imitating real broadcasters, scraping captions,
listener talk-back, other sports.

**A failure even if it runs:** a wrong scorer or score is spoken; stale filler
covers a big play; excitement or any other displayed measure is made up.

## Approaches

| Approach | Trade-off |
|---|---|
| **Live radio booth (chosen by the owner)** | Correct facts, replayable anywhere; watches no video; paid feed |
| Courtside camera | Watches the game; cannot reliably name scorers; testable only at games |
| Radio, then camera | Fullest story, most work; still open later, since a camera would be another feed |

Plain asyncio was chosen over pipecat and LiveKit Agents because both are built
around a user's conversational turn. A web page replaces Streamlit, which cannot
report playback position to the app.

## Constraints

- Python 3.13, macOS on Apple Silicon (24 GB). Tests need no network or keys.
- Keys live in `.env` only. The page never accepts, shows or stores a key.
- Hume's voice API was retired on 2026-11-13 and is removed from the project.
- The Claude library is 2.x, which rejects `temperature`.

## Data feed

Source: balldontlie `GET /v1/plays?game_id=`. Its terms (section 6) allow storing,
publishing and derivative works. It promises no delivery speed.

| Field | How we use it |
|---|---|
| `order` | Identity of a play within a game (the docs show no separate play id) |
| `type`, `text` | What happened. `text` is free prose |
| `participants` | Player **ids**; names come from a roster loaded before the game |
| `home_score`, `away_score`, `score_value`, `scoring_play` | Score facts |
| `period`, `clock` | Game time. `clock` may be null, `M:SS`, or seconds such as `53.4` |
| `wallclock` | When it happened; compared with arrival time to measure delay |

**Rosters.** Lineups are only published once a game starts, so names come from the
active-players list for both teams, with lineups added after tip-off. A player still
missing is called by team, never by a guessed name.

**Score sides.** In the docs' own example a Lakers basket raises `away_score`, although
the Lakers appear to have been at home. The feed therefore compares the side that rises
with the scoring team, and no score is spoken until the two are shown to agree.

The docs show no "edited" marker, so `LiveFeed` compares each poll with the last
and emits `new`, `changed` or `removed`. Joining mid-game must not call old plays:
the first poll sets the scene and is summarised in one line.

`order` may shift if the feed inserts or deletes a play. Plays are therefore matched
on content first (period, clock, type, participants, `wallclock`), then on `order`,
so a renumbering alone never counts as a change. The feed test records how often
`order` shifts.

`Recorder` saves each poll and its arrival time. `ReplayFeed` releases polls by
arrival time, preserving real delay and batching. A finished game that was never
recorded is fetched once and paced by `wallclock`; the page labels it "paced from
play times", because it has no real delay to show.

**Clock.** Every component reads time from one injected clock. At 1x it is real time.
At 10x it is a virtual clock with a fake voice that reports estimated durations and
makes no sound, so expiry and overlap are tested in game time.

## Components

Shared types in `src/types.py`: `GameEvent`, `Line`, `AudioChunk`.
Folders: `src/feed/`, `src/booth/`, `src/voice/`, `src/web/`. Each depends only on
the shared types.

**Director** (no AI) gives each event a priority and picks play-by-play, colour or
silence. Several plays in one poll become one line led by the highest priority. That
line names every P3 play in the batch.

| Priority | Plays | Expires after |
|---|---|---|
| P3 | Dunk, lead change, buzzer-beater, go-ahead basket in the last 24 s | 8 s |
| P2 | Other scores, turnovers, fouls | 5 s |
| P1 | Rebounds, substitutions | 3 s |
| P0 | Filler, after 6 s of silence | On the next event |

A shot cannot be known as the game winner when it drops, so it is called as
"go-ahead". "Game winner" is only said after the final whistle.

Expiry counts from **arrival**, since feed delay is outside our control. A P3 play
that would expire becomes a short template recap in the past tense ("Moments ago...")
and is then exempt from expiry. Queued P3 recaps merge into one line.

**Writer** uses Claude Haiku 5.5 with thinking off for live lines, and Claude
Opus 5.6 for pregame notes. Pregame facts come only from the feed.

**What colour may say.** Only facts from a fact sheet that code computes from this
game's plays (points per player, runs, lead changes, time since last score, fouls)
or loads from the feed before the game (rosters, records). Each fact has an id; the
writer returns the ids it used, and a line with an unlisted claim is rejected. No
career history, injuries or opinions about real people.

**Fact check** compares names, scores and numbers in a line with the event, roster
and game state. It checks that the credited player is the right one, not merely a
player in the game. Any failure uses a template line. Code supplies scores.

**Voice** has two fixed voices behind one interface: `stream(line)` and `cancel()`.
Candidates: Inworld TTS-2, ElevenLabs v4 Turbo, local Qwen3-TTS. The owner picks by
ear. Voices are stock or designed, never clones of real people.

**Scheduler** plays one line at a time. P3 cuts P0 and P1 at once, lets P2 finish if
under 0.7 s remains, and never cuts P3. If a play changes: unspoken lines are
rewritten or dropped. If the play already aired, a correction airs when the scorer or
score changed, or a scoring play was removed (such as an overturned basket). Other
changes are logged, not spoken.

**Excitement** is measured from each line's pitch, loudness and pace against that
voice's calm baseline. It is labelled as a property of the voice, not of the crowd.

**Page** (FastAPI, WebSocket, plain HTML) has play/stop, scoreboard, transcript,
excitement line, and a panel showing the source play, priority and fact-check result
behind each line. It works by keyboard and on a phone. Failures of feed, writer or
voice are shown in words. Its visual design gets its own review with the owner.

## Public demo

A static page plays a pre-made call of an **invented** game with invented players.
Live mode runs on the owner's machine only, so visitors cannot spend API credit.
Real-game recordings stay out of git.

## Measured before the build is locked in

1. **Feed delay and batching** over at least two live games. If plays arrive more
   than about 60 s behind a broadcast, or in large batches, the owner decides next.
2. **Voice**: ten identical lines per candidate, time to first sound, owner's choice.

Starts before both results: shared types, invented game, recorder, director, fact
check, scheduler and page, all against fakes. Waits: the live feed's final settings
(feed test) and the real voice adapter (voice test). A "large batch" is a median of
more than 3 new plays per poll that has any. If the feed fails, replay still works.

## Existing code

Kept and adapted: session logger, inflection tracker (real scores), timestamp parser,
style text and template lines. Deleted, and still in git history: Hume client,
transcript scraper, RAG pipeline, Streamlit interface, `config.yaml`,
`PROJECT_SUMMARY.txt`.

## Acceptance

| # | Check |
|---|---|
| A1 | Tests and lint pass locally and in CI without network or keys |
| A2 | Invented game at 10x: no expired line airs (P3 recaps are exempt), every P3 is called, no sentence repeats within 5 minutes |
| A3 | Two real games at 1x: zero wrong names or scores against the feed as it stood when each line was spoken; later feed changes are covered by A4 |
| A4 | A scoring play edited or removed mid-replay is rewritten or corrected aloud |
| A5 | Deliberately wrong names, scores and swapped scorers are all blocked |
| A6 | One live game called from start to finish, heard by the owner |
| A7 | Feed, writer and voice each fail in turn: the page says so and recovers |
| A8 | No key in the repo or its history |

## Left to the builder

Module internals, test layout, exact prompts and tuning of the timing values.
