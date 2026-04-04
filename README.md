# Commentary — AI Sports Commentator

An AI-powered sports commentary tool that takes a game event log and produces live voiced commentary using Hume EVI, with RAG-based style grounding from real sports transcripts.

## Features
- Parses structured game event logs (JSON)
- Generates commentary using LLM (Anthropic Claude or OpenAI)
- Voices commentary via Hume EVI with emotional prosody
- RAG pipeline pulls style from real sports broadcast transcripts
- Streamlit dashboard: live feed, timeline, log viewer, RAG explorer, settings

## Quick Start
1. Copy `.env.example` to `.env` and fill in your credentials
2. `pip install -r requirements.txt`
3. Demo mode: `python main.py --log data/sample_game_log.json --mode demo`
4. Dashboard: `streamlit run interfaces/app.py`

## Credential Requirements
- `HUME_API_KEY` — required for voice output
- `HUME_SECRET_KEY` — required for voice output
- `HUME_CONFIG_ID` — your Hume EVI config
- `ANTHROPIC_API_KEY` — required for commentary generation (or use OpenAI)
- `OPENAI_API_KEY` — optional (alternative LLM + embeddings)

## Works Offline (no credentials needed)
- Demo mode with mock commentary
- Game log parsing
- RAG index building (with local embeddings via ChromaDB)
- Session logging
- Streamlit dashboard (limited features)
