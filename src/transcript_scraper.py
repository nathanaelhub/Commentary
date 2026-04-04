"""
transcript_scraper.py — Downloads and processes YouTube sports broadcast transcripts
for use in the RAG pipeline.
"""

import re
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

SAMPLE_VIDEO_IDS = {
    "lebron_block_2016": "wgMdGTHFOnE",
    "curry_73_wins": "oECGBaWfJBo",
    "kobe_81_points": "IVxDKMaRzfI",
}


class TranscriptScraper:
    """Downloads and processes YouTube sports broadcast transcripts."""

    def __init__(self):
        self._api = None

    def _get_api(self):
        if self._api is None:
            try:
                from youtube_transcript_api import YouTubeTranscriptApi
                self._api = YouTubeTranscriptApi
            except ImportError:
                raise ImportError("Run: pip install youtube-transcript-api")
        return self._api

    def fetch_youtube_transcript(
        self, video_id: str, languages: Optional[list[str]] = None
    ) -> list[dict]:
        """Fetch raw transcript segments from YouTube. Returns list of {text, start, duration}."""
        api = self._get_api()
        langs = languages or ["en"]
        try:
            transcript = api.get_transcript(video_id, languages=langs)
            logger.info(f"Fetched {len(transcript)} segments from {video_id}")
            return transcript
        except Exception as e:
            logger.error(f"Failed to fetch transcript for {video_id}: {e}")
            return []

    def process_transcript(
        self, raw_transcript: list[dict], min_words: int = 8
    ) -> list[str]:
        """Clean and merge raw segments into natural commentary lines."""
        segments = []
        for seg in raw_transcript:
            text = seg.get("text", "").strip()
            text = re.sub(r"\[.*?\]", "", text)   # remove [Music], [Applause]
            text = re.sub(r"\s+", " ", text).strip()
            if len(text.split()) >= min_words:
                segments.append(text)

        merged = []
        buffer = []
        for seg in segments:
            buffer.append(seg)
            if len(" ".join(buffer).split()) >= 40:
                merged.append(" ".join(buffer))
                buffer = []
        if buffer:
            merged.append(" ".join(buffer))

        return merged

    def save_to_dataset(
        self,
        processed: list[str],
        output_dir: str | Path,
        filename: str = "transcript.txt",
    ) -> Path:
        """Save processed transcript lines to the transcripts dataset folder."""
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        filepath = out / filename
        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n\n".join(processed))
        logger.info(f"Saved {len(processed)} segments to {filepath}")
        return filepath

    def scrape_and_save(
        self, video_id: str, output_dir: str | Path
    ) -> Optional[Path]:
        """Full pipeline: fetch YouTube transcript, process, and save."""
        raw = self.fetch_youtube_transcript(video_id)
        if not raw:
            return None
        processed = self.process_transcript(raw)
        return self.save_to_dataset(processed, output_dir, f"yt_{video_id}.txt")
