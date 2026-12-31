"""How animated a voice sounds, measured from its audio alone. Not the crowd.

Three things are compared with the same voice speaking calmly: pitch, loudness and pace.
Pace has to come from sound, not from the script, so it is syllables a second of speech:
the voice swells and dips once a syllable, and those swells are counted. Pauses are left
out of all three.
"""

from dataclasses import dataclass
from typing import Self

import numpy as np

# How far above calm counts as fully excited, and how much each quality matters.
FULL_PITCH_SEMITONES = 8.0
FULL_LOUDNESS_DB = 12.0
FULL_PACE_RATIO = 1.5
PITCH_WEIGHT, LOUDNESS_WEIGHT, PACE_WEIGHT = 0.4, 0.35, 0.25

_WINDOW_SECONDS = 0.06  # long enough for several cycles of a deep voice
_HOP_SECONDS = 0.01
_LOWEST_HZ, _HIGHEST_HZ = 60, 600
_VOICED = 0.5  # how closely a moment must repeat itself to have a pitch
_SILENCE_DB = -60.0
_SPEECH_RANGE_DB = 25.0  # quieter than this below the loudest moments is a pause
_SYLLABLE_DIP_DB = 3.0
_LEAST_SPEECH_SECONDS = 0.1


@dataclass(frozen=True, slots=True)
class Baseline:
    """How one voice sounds when it is calm."""

    pitch_hz: float
    loudness_db: float
    pace: float  # syllables a second, pauses left out

    @classmethod
    def from_calm(cls, pcm: bytes, rate: int) -> Self:
        """Read a voice's calm level. Several ordinary sentences are best."""
        found = _read(pcm, rate)
        if found is None:
            raise ValueError("No speech was found in the calm recording.")
        return cls(*found)


def measure(pcm: bytes, rate: int, baseline: Baseline) -> float:
    """0 is no livelier than calm, 1 is fully excited. Silence is 0.

    This is steady number work, so call it with `asyncio.to_thread` while audio plays.
    """
    found = _read(pcm, rate)
    if found is None:
        return 0.0
    pitch_hz, loudness_db, pace = found
    score = (
        PITCH_WEIGHT * _share(12 * np.log2(pitch_hz / baseline.pitch_hz), FULL_PITCH_SEMITONES)
        + LOUDNESS_WEIGHT * _share(loudness_db - baseline.loudness_db, FULL_LOUDNESS_DB)
        + PACE_WEIGHT * _share(pace / baseline.pace - 1, FULL_PACE_RATIO - 1)
    )
    return min(1.0, float(score))


def _share(rise: float, full: float) -> float:
    return min(1.0, max(0.0, rise / full))


def _read(pcm: bytes, rate: int) -> tuple[float, float, float] | None:
    """Pitch in Hz, loudness in dB and syllables a second, or None if nobody is speaking."""
    samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2") / 32768
    window, hop = round(_WINDOW_SECONDS * rate), round(_HOP_SECONDS * rate)
    if len(samples) < window:
        return None
    taper = np.hanning(window)
    frames = np.lib.stride_tricks.sliding_window_view(samples, window)[::hop] * taper
    power = (frames**2).sum(axis=1) / (taper**2).sum()
    level = 10 * np.log10(power + 1e-12)

    floor = max(_SILENCE_DB, np.percentile(level, 95) - _SPEECH_RANGE_DB)
    speaking = level > floor
    seconds = speaking.sum() * _HOP_SECONDS
    if seconds < _LEAST_SPEECH_SECONDS:
        return None
    pitches = _pitches(frames[speaking], taper, rate)
    if not len(pitches):
        return None
    loudness = 10 * np.log10(power[speaking].mean())
    pace = _count_swells(np.maximum(level, floor)) / seconds
    return float(np.median(pitches)), float(loudness), float(pace)


def _pitches(frames: np.ndarray, taper: np.ndarray, rate: int) -> np.ndarray:
    """The pitch of each frame that has one, from how soon its shape repeats."""
    size = 2 * frames.shape[1]
    shortest, longest = rate // _HIGHEST_HZ, rate // _LOWEST_HZ

    def self_match(rows: np.ndarray) -> np.ndarray:
        matches = np.fft.irfft(np.abs(np.fft.rfft(rows, size)) ** 2)
        return matches[..., : longest + 2] / matches[..., :1]

    # The taper alone makes later repeats look weaker, so its share is divided out.
    match = self_match(frames) / self_match(taper)
    middle = match[:, shortest : longest + 1]
    peak = (middle > match[:, shortest - 1 : longest]) & (
        middle >= match[:, shortest + 1 : longest + 2]
    )
    strength = np.where(peak, middle, 0)
    best = strength.max(axis=1, keepdims=True)
    # A shape that repeats every cycle also repeats every two, so take the soonest.
    soonest = (strength >= 0.9 * best).argmax(axis=1)
    return rate / (shortest + soonest[best[:, 0] >= _VOICED])


def _count_swells(level: np.ndarray) -> int:
    count = 0
    rising = True
    high = low = level[0]
    for now in level:
        if rising:
            high = max(high, now)
            if now < high - _SYLLABLE_DIP_DB:
                count += 1
                rising = False
                low = now
        else:
            low = min(low, now)
            if now > low + _SYLLABLE_DIP_DB:
                rising = True
                high = now
    return count + rising
