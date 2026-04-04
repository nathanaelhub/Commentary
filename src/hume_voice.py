"""
hume_voice.py — Hume EVI + TTS integration for voiced sports commentary.
Uses the official Hume Python SDK (v0.13+).
"""

import asyncio
import base64
import io
import logging
import os
import wave
from typing import Optional

from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)


class HumeVoiceClient:
    """
    Client for Hume voice services.
    - TTS: sends commentary text → receives voiced audio (base64 WAV)
    - EVI Chat: optional real-time session with prosody/emotion tracking
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        config_id: Optional[str] = None,
    ):
        self.api_key = api_key or os.getenv("HUME_API_KEY", "")
        self.config_id = config_id or os.getenv("HUME_CONFIG_ID", "")
        self._last_prosody: dict = {}

    # ── TTS: text → spoken audio ───────────────────────────────────────

    def speak(self, text: str, description: Optional[str] = None, speed: float = 1.0) -> dict:
        """Send commentary text to Hume TTS. Returns audio bytes and metadata."""
        if not self.api_key:
            logger.warning("No HUME_API_KEY — returning mock response")
            return self._mock_response(text)
        try:
            return asyncio.run(self._tts_async(text, description, speed))
        except Exception as e:
            logger.error(f"Hume TTS error: {e}")
            return {"audio": b"", "prosody": {}, "error": str(e)}

    async def speak_async(self, text: str, description: Optional[str] = None, speed: float = 1.0) -> dict:
        """Async version of speak()."""
        if not self.api_key:
            return self._mock_response(text)
        return await self._tts_async(text, description, speed)

    async def _tts_async(self, text: str, description: Optional[str], speed: float) -> dict:
        from hume.client import AsyncHumeClient
        from hume.tts.types import PostedUtterance

        client = AsyncHumeClient(api_key=self.api_key)

        utterance = PostedUtterance(
            text=text,
            description=description or "Energetic male sports commentator with enthusiasm",
            speed=speed,
        )

        response = await client.tts.synthesize_json(utterances=[utterance])

        if not response.generations:
            return {"audio": b"", "prosody": {}, "error": "No generations returned"}

        gen = response.generations[0]
        audio_bytes = base64.b64decode(gen.audio)
        duration = gen.duration

        return {
            "audio": audio_bytes,
            "duration": duration,
            "encoding": str(gen.encoding),
            "text": text,
        }

    def play_audio(self, audio_bytes: bytes, save_path: Optional[str] = None):
        """Play audio bytes locally. Hume TTS returns MP3 @ 48kHz.
        Optionally saves to disk if save_path is provided.
        """
        if not audio_bytes:
            return

        if save_path:
            with open(save_path, "wb") as f:
                f.write(audio_bytes)
            logger.info(f"Audio saved to {save_path}")

        try:
            from pydub import AudioSegment
            from pydub.playback import play as pydub_play

            seg = AudioSegment.from_mp3(io.BytesIO(audio_bytes))
            pydub_play(seg)
        except ImportError:
            # Fallback: save to temp file and play with system command
            import tempfile
            import subprocess
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name
            try:
                subprocess.run(["afplay", tmp_path], check=True)
            except (FileNotFoundError, subprocess.CalledProcessError):
                logger.warning("Could not play audio — install pydub or use macOS")
            finally:
                os.unlink(tmp_path)
        except Exception as e:
            logger.warning(f"Audio playback error: {e}")

    # ── EVI Chat: real-time voice session with prosody ─────────────────

    async def start_evi_session(self):
        """
        Connect to Hume EVI for a real-time voice commentary session.
        Returns the connected socket for message iteration.
        Matches the pattern from hume-voice-demo/hume_connect.py.
        """
        from hume.client import AsyncHumeClient

        if not self.api_key:
            raise RuntimeError("HUME_API_KEY required for EVI sessions")
        if not self.config_id:
            raise RuntimeError("HUME_CONFIG_ID required for EVI sessions")

        client = AsyncHumeClient(api_key=self.api_key)
        socket = await client.empathic_voice.chat.connect(config_id=self.config_id).__aenter__()
        return socket

    @staticmethod
    def parse_evi_message(message) -> dict:
        """Parse an EVI WebSocket message into a structured dict."""
        msg_type = getattr(message, "type", "unknown")
        result = {"type": msg_type}

        if msg_type == "user_message":
            transcript = getattr(message, "message", None)
            if transcript and hasattr(transcript, "content"):
                result["content"] = transcript.content

            models = getattr(message, "models", None)
            if models:
                prosody = getattr(models, "prosody", None)
                if prosody and hasattr(prosody, "scores"):
                    result["prosody"] = dict(
                        sorted(prosody.scores.items(), key=lambda x: x[1], reverse=True)
                    )

        elif msg_type == "assistant_message":
            content = getattr(message, "message", None)
            if content and hasattr(content, "content"):
                result["content"] = content.content

        elif msg_type == "error":
            result["error"] = str(message)

        return result

    # ── Prosody helpers ────────────────────────────────────────────────

    def get_prosody_scores(self) -> dict:
        """Return prosody scores from the most recent response."""
        return self._last_prosody.copy()

    def _mock_response(self, text: str) -> dict:
        """Return a realistic mock response for offline/demo use."""
        mock_prosody = {
            "excitement": 0.75,
            "enthusiasm": 0.82,
            "joy": 0.68,
            "surprise": 0.55,
            "calmness": 0.20,
        }
        self._last_prosody = mock_prosody
        return {"audio": b"", "prosody": mock_prosody, "text": text, "mock": True}
