"""video_panel.py — Streamlit YouTube video embedding component."""
import streamlit as st


def render_video_panel() -> str:
    """Render the video URL input and embedded YouTube player. Returns the URL."""
    st.subheader("Video Feed")
    url = st.text_input("YouTube URL", placeholder="https://www.youtube.com/watch?v=...")
    if url:
        try:
            if "v=" in url:
                vid_id = url.split("v=")[1].split("&")[0]
            elif "youtu.be/" in url:
                vid_id = url.split("youtu.be/")[1].split("?")[0]
            else:
                vid_id = None
            if vid_id:
                st.components.v1.iframe(
                    f"https://www.youtube.com/embed/{vid_id}", height=315
                )
            else:
                st.warning("Could not parse YouTube URL.")
        except Exception:
            st.warning("Invalid URL format.")
    else:
        st.info("Enter a YouTube URL above to embed the game video.")
    return url
