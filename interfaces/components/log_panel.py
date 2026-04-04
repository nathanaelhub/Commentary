"""log_panel.py — Streamlit session log file browser."""
import json
from pathlib import Path
import streamlit as st


def render_log_panel(log_dir: str = "logs"):
    """Render a browser for Commentary session log files."""
    log_path = Path(log_dir)
    session_files = sorted(log_path.glob("session_*.json"), reverse=True)

    if not session_files:
        st.info("No session logs yet. Run a commentary session to generate logs.")
        return

    selected = st.selectbox(
        "Select session log",
        options=[f.name for f in session_files],
    )
    if selected:
        with open(log_path / selected) as f:
            data = json.load(f)

        col1, col2, col3 = st.columns(3)
        col1.metric("Game", data.get("game", "?"))
        col2.metric("Events Commented", data.get("summary", {}).get("total_events_commented", 0))
        col3.metric(
            "Session Duration",
            f"{data.get('summary', {}).get('session_duration_sec', 0):.0f}s",
        )
        st.json(data)
