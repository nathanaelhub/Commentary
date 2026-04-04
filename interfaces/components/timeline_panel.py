"""timeline_panel.py — Plotly-based inflection timeline visualization."""
import streamlit as st


def render_timeline(timeline_data: list[dict]):
    """Render an interactive excitement timeline from inflection tracker data."""
    if not timeline_data:
        st.info("No timeline data yet. Start a commentary session to see inflection scores.")
        return
    try:
        import plotly.graph_objects as go

        timestamps = [e.get("timestamp", "") for e in timeline_data]
        excitement = [e.get("composite_excitement", 0.0) for e in timeline_data]
        event_types = [e.get("event_type", "") for e in timeline_data]

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=timestamps,
            y=excitement,
            mode="lines+markers",
            line=dict(color="#FF6B35", width=2),
            marker=dict(size=8),
            text=event_types,
            hovertemplate="<b>%{text}</b><br>Time: %{x}<br>Excitement: %{y:.2f}<extra></extra>",
            name="Excitement Score",
        ))
        fig.update_layout(
            title="Commentary Inflection Timeline",
            xaxis_title="Game Time",
            yaxis_title="Excitement Score",
            yaxis=dict(range=[0, 1]),
            template="plotly_dark",
            height=350,
        )
        st.plotly_chart(fig, use_container_width=True)
    except ImportError:
        st.warning("Install plotly: pip install plotly")
        st.dataframe(timeline_data)
