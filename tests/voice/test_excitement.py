import numpy as np
import pytest

from src.voice.excitement import Baseline, measure

RATE = 24000


def speech(pitch=120.0, level=0.1, syllables=4.0, seconds=4.0, rate=RATE):
    """A buzzing vowel that swells once a syllable, much as speech does."""
    time = np.arange(round(seconds * rate)) / rate
    glide = pitch * (1 + 0.03 * np.sin(2 * np.pi * 0.7 * time))
    phase = 2 * np.pi * np.cumsum(glide) / rate
    buzz = sum(np.sin(n * phase) / n for n in range(1, 12))
    swell = 0.1 + 0.9 * np.sin(np.pi * syllables * time) ** 2
    return pcm(level * buzz * swell)


def pcm(samples):
    return (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()


def silence(seconds):
    return bytes(round(seconds * RATE) * 2)


@pytest.fixture(scope="module")
def calm():
    return Baseline.from_calm(speech(), RATE)


def test_baseline_reads_pitch_and_pace(calm):
    assert calm.pitch_hz == pytest.approx(120, rel=0.05)
    assert calm.pace == pytest.approx(4.0, rel=0.1)


@pytest.mark.parametrize("pitch", [80, 180, 260, 400])
@pytest.mark.parametrize("rate", [16000, 24000, 48000])
def test_pitch_is_read_at_any_rate(pitch, rate):
    found = Baseline.from_calm(speech(pitch=pitch, rate=rate), rate)
    assert found.pitch_hz == pytest.approx(pitch, rel=0.05)


def test_louder_faster_higher_scores_more(calm):
    lively = measure(speech(pitch=150, level=0.18, syllables=5), RATE, calm)
    wild = measure(speech(pitch=190, level=0.35, syllables=6), RATE, calm)
    assert 0 < lively < wild <= 1


@pytest.mark.parametrize("change", [{"pitch": 170}, {"level": 0.3}, {"syllables": 5.5}])
def test_each_quality_counts_on_its_own(calm, change):
    assert measure(speech(**change), RATE, calm) > 0.1


def test_calm_speech_scores_near_zero(calm):
    assert measure(speech(), RATE, calm) < 0.02


def test_quieter_slower_lower_is_zero(calm):
    assert measure(speech(pitch=100, level=0.05, syllables=3), RATE, calm) == 0.0


def test_the_wildest_speech_stops_at_one(calm):
    assert measure(speech(pitch=330, level=0.5, syllables=8), RATE, calm) == 1.0


def test_same_audio_same_score(calm):
    audio = speech(pitch=150, level=0.2)
    assert measure(audio, RATE, calm) == measure(audio, RATE, calm)


def test_silence_is_zero_not_an_error(calm):
    assert measure(silence(2), RATE, calm) == 0.0
    assert measure(b"", RATE, calm) == 0.0
    assert measure(b"\x01", RATE, calm) == 0.0
    assert measure(speech(seconds=0.01), RATE, calm) == 0.0


def test_pauses_do_not_change_the_score(calm):
    audio = speech(pitch=150, level=0.2, syllables=5)
    paused = silence(1) + audio + silence(1.5) + audio + silence(1)
    assert measure(paused, RATE, calm) == pytest.approx(measure(audio, RATE, calm), abs=0.05)


def test_faint_hiss_is_not_speech(calm):
    hiss = np.random.default_rng(1).normal(0, 0.0003, RATE * 2)
    assert measure(pcm(hiss), RATE, calm) == 0.0


def test_loud_noise_without_a_voice_does_not_crash(calm):
    noise = np.random.default_rng(1).normal(0, 0.2, RATE * 2)
    assert 0.0 <= measure(pcm(noise), RATE, calm) <= 1.0


def test_baseline_needs_real_speech():
    with pytest.raises(ValueError, match="calm"):
        Baseline.from_calm(silence(2), RATE)
