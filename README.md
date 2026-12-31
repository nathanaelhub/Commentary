# Commentary

A live AI radio booth for NBA games: pick a game, and two AI announcers call it from
the play-by-play data.

**This is being rebuilt.** The first version read a hand-typed list of plays and used a
voice service that has since closed. The new version will follow real games. Today only
the text demo runs.

- [Design](docs/superpowers/specs/2026-12-28-live-radio-booth-design.md)
- [Build plan](docs/superpowers/plans/2026-12-30-live-radio-booth.md)

## Stack

Python 3.13, FastAPI, Claude for the words. The voice is chosen by a listening test.

## Run

Needs [uv](https://docs.astral.sh/uv/).

```bash
bash setup.sh
uv run python main.py    # text demo, no keys
```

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
