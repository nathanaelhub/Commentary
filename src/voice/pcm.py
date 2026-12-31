"""Turning what a service sends into plain samples."""

import base64
import struct

from src.voice.errors import VoiceError


def decode_audio(encoded: object) -> bytes:
    """The PCM inside one base64 message."""
    if not isinstance(encoded, str):
        raise unreadable()
    try:
        return without_header(base64.b64decode(encoded, validate=True))
    except ValueError:
        raise unreadable() from None


def without_header(audio: bytes) -> bytes:
    """Drop a WAV header, which would be heard as a click. Raw PCM passes through."""
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return audio
    at = 12
    while at + 8 <= len(audio):
        name, size = struct.unpack_from("<4sI", audio, at)
        at += 8
        if name == b"data":
            # A header written before the length is known holds 0 or a huge number.
            return audio[at : at + size] if size else audio[at:]
        at += size + size % 2
    raise unreadable()


def unreadable() -> VoiceError:
    return VoiceError("The voice service's reply could not be read.")
