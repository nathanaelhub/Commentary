# QUICK START — Commentary AI Sports Commentator

## Installation (2 minutes)

```bash
git clone https://github.com/nathanaelhub/Commentary.git
cd Commentary
bash setup.sh          # creates .venv, installs deps, seeds .env
source .venv/bin/activate
```

## Demo Mode (No API Keys Needed)

```bash
python main.py --log data/sample_game_log.json --mode demo
```

Output: Real-time commentary for Lakers vs Warriors with mock prosody scores.

## Streamlit Dashboard

```bash
streamlit run interfaces/app.py
```

Then open: http://localhost:8501

Features:
- 🏟 Live Commentary (choose style, provider, upload game log)
- 📊 Session Timeline (interactive excitement graph)
- 📁 Log Viewer (browse past sessions)
- 🧠 RAG Dataset (add YouTube transcripts)
- ⚙ Settings (manage API credentials)

## Live Mode (Requires Credentials)

Set your API keys in `.env`:
```
HUME_API_KEY=xxx
HUME_SECRET_KEY=xxx
HUME_CONFIG_ID=xxx
ANTHROPIC_API_KEY=xxx
```

Then run:
```bash
python main.py --log data/sample_game_log.json --mode live --style excited
```

## Commentary Styles

- `--style excited` — High-energy, EXCLAMATION POINTS, fast paced
- `--style calm` — Measured, analytical, smooth and elegant
- `--style dramatic` — Epic, narrative-driven, defining moments

## LLM Providers

- `--provider anthropic` — Claude (default)
- `--provider openai` — GPT-4o

## Files at a Glance

| Module | Purpose |
|--------|---------|
| `log_parser.py` | Load game event logs (JSON/CSV) |
| `commentary_engine.py` | Generate commentary via LLM |
| `hume_voice.py` | Voice synthesis + prosody extraction |
| `rag_pipeline.py` | Vector DB for commentary style |
| `transcript_scraper.py` | Fetch YouTube transcripts |
| `inflection_tracker.py` | Track emotional prosody over time |
| `session_logger.py` | Log sessions to JSON |
| `app.py` | Streamlit dashboard (5 pages) |
| `main.py` | CLI entry point |

## Sample Game Log

`data/sample_game_log.json` — Lakers vs Warriors, 25 events:
- Game start
- Multiple shooting plays (layups, 3-pointers, dunks)
- Defensive plays (blocks, steals)
- Timeouts and fouls
- Halftime
- Game winner at buzzer

All events include timestamp, event type, player, team, score, and description.

## Offline Features

✓ Demo commentary (repeat descriptions)  
✓ Game log parsing  
✓ RAG index building (local ChromaDB)  
✓ Session logging to JSON  
✓ Streamlit dashboard (basic)  
✓ Mock prosody scoring  

## Next Steps

1. Run `python main.py --log data/sample_game_log.json --mode demo`
2. See real-time commentary output
3. Check `logs/` for generated session JSON files
4. Open Streamlit: `streamlit run interfaces/app.py`
5. Upload your own game log JSON or configure API keys for live mode

## Troubleshooting

**ImportError: No module named 'anthropic'**
→ Run: `pip install -r requirements.txt`

**No HUME_API_KEY**
→ Demo mode will use mock prosody. Set `.env` for live voice.

**Can't find sample_game_log.json**
→ Make sure you're in the Commentary root directory.

**Streamlit won't start**
→ Check: `pip install streamlit`

## Documentation

- `README.md` — Full feature overview
- `config.yaml` — Configuration options
- `PROJECT_SUMMARY.txt` — Complete architecture

---

**Ready to commentate!** 🏀
