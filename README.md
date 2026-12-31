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

## Check

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest            # no keys, outside network blocked
```
