"""
app.py — Streamlit dashboard for Commentary AI Sports Commentator.
Run with: streamlit run interfaces/app.py
"""

import sys
import json
import time
import random
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from src.log_parser import GameLogParser
from src.inflection_tracker import InflectionTracker
from src.session_logger import CommentarySessionLogger
from src.rag_pipeline import CommentaryRAG
from src.transcript_scraper import TranscriptScraper
from interfaces.components.video_panel import render_video_panel
from interfaces.components.timeline_panel import render_timeline
from interfaces.components.log_panel import render_log_panel

st.set_page_config(
    page_title="Commentary — AI Sports Commentator",
    page_icon="🏟",
    layout="wide",
)

# Session state defaults
defaults = {
    "commentary_feed": [],
    "inflection_log": [],
    "running": False,
    "current_event_idx": 0,
    "events": [],
    "game_name": "Unknown Game",
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

# Sidebar
page = st.sidebar.radio(
    "Navigation",
    ["🏟 Live Commentary", "📊 Session Timeline", "📁 Log Viewer", "🧠 RAG Dataset", "⚙ Settings"],
)

# ------------------------------------------------------------------ #
if page == "🏟 Live Commentary":
    st.title("🏟 Commentary — Live AI Sports Commentator")

    col_left, col_right = st.columns([2, 1])
    with col_left:
        render_video_panel()
    with col_right:
        st.subheader("Game Log")
        use_demo = st.checkbox("Use sample_game_log.json", value=True)
        if use_demo:
            sample_path = ROOT / "data" / "sample_game_log.json"
            if sample_path.exists():
                with open(sample_path) as f:
                    demo_data = json.load(f)
                st.session_state.events = demo_data.get("events", [])
                st.session_state.game_name = demo_data.get("game", "Unknown Game")
                st.caption(f"Demo: {demo_data.get('game')} — {len(st.session_state.events)} events")
        else:
            uploaded = st.file_uploader("Upload Game Log (.json)", type=["json"])
            if uploaded:
                data = json.load(uploaded)
                st.session_state.events = data.get("events", [])
                st.session_state.game_name = data.get("game", "Unknown Game")
                st.success(f"Loaded: {st.session_state.game_name} — {len(st.session_state.events)} events")

    st.divider()

    col_a, col_b, col_c = st.columns(3)
    style = col_a.selectbox("Commentary Style", ["excited", "calm", "dramatic"])
    provider = col_b.selectbox("LLM Provider", ["openai", "anthropic"])
    use_hume = col_c.checkbox("Enable Hume Voice", value=False)

    col_start, col_stop = st.columns(2)
    if col_start.button("▶ Start Commentary", type="primary"):
        st.session_state.running = True
        st.session_state.commentary_feed = []
        st.session_state.inflection_log = []
        st.session_state.current_event_idx = 0

    if col_stop.button("⏹ Stop"):
        st.session_state.running = False

    st.subheader("Live Commentary Feed")
    feed_placeholder = st.empty()
    progress_placeholder = st.empty()

    if st.session_state.running and st.session_state.events:
        idx = st.session_state.current_event_idx
        events = st.session_state.events

        if idx < len(events):
            event = events[idx]

            # Try LLM commentary
            try:
                from src.commentary_engine import CommentaryEngine
                engine = CommentaryEngine(provider=provider, temperature=0.85)
                parser = GameLogParser()
                sample_path = ROOT / "data" / "sample_game_log.json"
                if sample_path.exists():
                    parser.load(sample_path)
                event_prompt = parser.format_event_for_commentary(event) if parser.events else str(event)
                commentary = engine.generate_commentary(event_prompt, style=style)
            except Exception:
                commentary = f"[Demo] {event.get('description', event.get('event_type', 'play'))}"

            # Hume or mock prosody
            prosody = {}
            if use_hume:
                try:
                    from src.hume_voice import HumeVoiceClient
                    hume = HumeVoiceClient()
                    result = hume.speak(commentary)
                    prosody = result.get("prosody", {})
                except Exception:
                    prosody = {}
            if not prosody:
                prosody = {e: round(random.uniform(0.4, 0.95), 2) for e in InflectionTracker.TRACKED_EMOTIONS}

            tracker = InflectionTracker()
            tracker._timeline = st.session_state.inflection_log
            tracker.log_inflection(event.get("timestamp", "?"), event.get("event_type", ""), prosody)
            st.session_state.inflection_log = tracker._timeline

            st.session_state.commentary_feed.append({
                "timestamp": event.get("timestamp", "?"),
                "event": event.get("event_type", "play"),
                "commentary": commentary,
                "score": event.get("score", ""),
            })
            st.session_state.current_event_idx += 1

            if st.session_state.current_event_idx >= len(events):
                st.session_state.running = False
                st.success("Commentary session complete!")

        time.sleep(0.1)
        st.rerun()

    if st.session_state.commentary_feed:
        latest = st.session_state.commentary_feed[-1]
        feed_placeholder.markdown(
            f"### [{latest['timestamp']}] [{latest.get('score','')}]\n\n{latest['commentary']}"
        )
        if st.session_state.inflection_log:
            last_exc = st.session_state.inflection_log[-1].get("composite_excitement", 0)
            progress_placeholder.progress(last_exc, text=f"Excitement: {last_exc:.0%}")

        with st.expander("Full Commentary Feed"):
            for entry in reversed(st.session_state.commentary_feed):
                st.markdown(f"**[{entry['timestamp']}]** {entry['commentary']}")

# ------------------------------------------------------------------ #
elif page == "📊 Session Timeline":
    st.title("📊 Session Timeline — Inflection Analysis")
    render_timeline(st.session_state.inflection_log)
    if st.session_state.inflection_log:
        st.subheader("Peak Excitement Moments")
        tracker = InflectionTracker()
        tracker._timeline = st.session_state.inflection_log
        for p in tracker.get_peak_moments(top_n=5):
            st.markdown(
                f"**[{p['timestamp']}]** `{p['event_type']}` — Excitement: **{p.get('composite_excitement', 0):.0%}**"
            )

# ------------------------------------------------------------------ #
elif page == "📁 Log Viewer":
    st.title("📁 Session Log Viewer")
    render_log_panel(log_dir=str(ROOT / "logs"))

# ------------------------------------------------------------------ #
elif page == "🧠 RAG Dataset":
    st.title("🧠 RAG Dataset — Sports Transcript Index")
    rag = CommentaryRAG(persist_directory=str(ROOT / "data" / "rag_dataset"))
    try:
        count = rag.count()
    except Exception:
        count = 0
    st.metric("Indexed Commentary Chunks", count)

    st.subheader("Add YouTube Transcript")
    video_id_input = st.text_input("YouTube Video ID", placeholder="e.g. wgMdGTHFOnE")
    if st.button("Scrape and Index"):
        if video_id_input:
            with st.spinner("Fetching transcript..."):
                scraper = TranscriptScraper()
                out_dir = ROOT / "data" / "transcripts"
                result = scraper.scrape_and_save(video_id_input, out_dir)
                if result:
                    n = rag.build_index(out_dir)
                    st.success(f"Indexed {n} chunks from video {video_id_input}")
                else:
                    st.error("Could not fetch transcript. Check the video ID.")
        else:
            st.warning("Enter a video ID first.")

    st.subheader("Test Retrieval")
    query = st.text_input("Game event to retrieve style for", placeholder="LeBron dunks at the buzzer")
    if st.button("Retrieve") and query:
        snippets = rag.retrieve(query, top_k=3)
        if snippets:
            for i, s in enumerate(snippets, 1):
                st.markdown(f"**Snippet {i}:** {s}")
        else:
            st.info("No results — index some transcripts first.")

# ------------------------------------------------------------------ #
elif page == "⚙ Settings":
    st.title("⚙ Settings")
    st.subheader("API Credentials")
    st.info("Credentials are saved to your local .env file.")

    env_path = ROOT / ".env"

    def get_env_val(key):
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                if line.startswith(f"{key}="):
                    return line.split("=", 1)[1]
        return ""

    hume_key = st.text_input("HUME_API_KEY", value=get_env_val("HUME_API_KEY"), type="password")
    hume_secret = st.text_input("HUME_SECRET_KEY", value=get_env_val("HUME_SECRET_KEY"), type="password")
    hume_config = st.text_input("HUME_CONFIG_ID", value=get_env_val("HUME_CONFIG_ID"))
    anthropic_key = st.text_input("ANTHROPIC_API_KEY", value=get_env_val("ANTHROPIC_API_KEY"), type="password")
    openai_key = st.text_input("OPENAI_API_KEY", value=get_env_val("OPENAI_API_KEY"), type="password")

    if st.button("Save Credentials"):
        env_content = (
            f"HUME_API_KEY={hume_key}\n"
            f"HUME_SECRET_KEY={hume_secret}\n"
            f"HUME_CONFIG_ID={hume_config}\n"
            f"ANTHROPIC_API_KEY={anthropic_key}\n"
            f"OPENAI_API_KEY={openai_key}\n"
        )
        env_path.write_text(env_content)
        st.success(".env saved!")

    st.divider()
    st.subheader("Commentary Preferences")
    st.selectbox("Default Style", ["excited", "calm", "dramatic"])
    st.selectbox("Default Sport", ["basketball", "soccer", "football", "baseball"])
