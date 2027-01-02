# Commentary

A live AI radio booth for NBA games: pick a game, and two AI announcers call it from
the play-by-play data.

**In progress.** It calls a whole invented game from start to finish. It has not yet called
a real one, and the final voices are still being chosen.

- [Design](docs/superpowers/specs/2026-12-28-live-radio-booth-design.md)
- [Build plan](docs/superpowers/plans/2026-12-30-live-radio-booth.md)

## Stack

Python 3.13, FastAPI, Claude for the words. The voice is being chosen by a listening test.

## Run

Needs [uv](https://docs.astral.sh/uv/).

```bash
bash setup.sh
uv run python -m src.app
```

Open http://127.0.0.1:8123, choose a game and press Start. With no keys you get an
invented game, ready-made lines and silent announcers. Keys go in `.env`:

| Key | Adds |
|---|---|
| `ANTHROPIC_API_KEY` | Lines written by Claude |
| `BALLDONTLIE_API_KEY` | Today's NBA games |
| `INWORLD_API_KEY` or `ELEVENLABS_API_KEY` | A hosted voice: `--voice inworld` or `--voice elevenlabs` |

A free voice runs on an Apple silicon Mac (a 4.5 GB download the first time):

```bash
uv run --with mlx-audio==0.6.13 --with mlx==0.32.5 python -m src.app --voice qwen
```

`--replay FOLDER` offers only that recording, and `--live GAME_ID` only that game.
`--replay FOLDER --rate 10` runs ten times faster, without sound. Each game leaves a record
in `logs/`: what the feed said, what was spoken and why.

## Record a game

Needs a [balldontlie](https://www.balldontlie.io) key with NBA play-by-play in `.env`.
Recordings stay on your machine, in `recordings/`.

```bash
uv run python -m src.feed.record --list 2026-12-31       # find the game id
caffeinate -i uv run python -m src.feed.record GAME_ID   # record; keeps a Mac awake
uv run python -m src.feed.mark GAME_ID                   # mark baskets as you watch
uv run python -m src.feed.report GAME_ID                 # how late, how lumpy
```

Try the report without a key: `uv run python -m src.feed.report data/invented_game`

## Check

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest            # no keys, outside network blocked
```
