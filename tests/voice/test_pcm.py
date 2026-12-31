import struct

import pytest

from src.voice.errors import VoiceError
from src.voice.pcm import without_header
from tests.voice.helpers import wav


def test_plain_samples_pass_through():
    assert without_header(b"\x01\x02\x03") == b"\x01\x02\x03"
    assert without_header(b"") == b""


def test_wav_header_is_removed():
    assert without_header(wav(b"\x01\x02\x03\x04")) == b"\x01\x02\x03\x04"


def test_extra_header_parts_are_removed():
    extra = b"LIST" + struct.pack("<I", 3) + b"abc\0"  # odd parts are padded to even
    whole = wav(b"\x01\x02")
    assert without_header(whole[:12] + extra + whole[12:]) == b"\x01\x02"


@pytest.mark.parametrize("size", [0, 0xFFFFFFFF])
def test_streaming_header_with_no_real_length(size):
    whole = bytearray(wav(b"\x01\x02\x03\x04"))
    whole[40:44] = struct.pack("<I", size)
    assert without_header(bytes(whole)) == b"\x01\x02\x03\x04"


def test_header_without_sound_is_unreadable():
    with pytest.raises(VoiceError, match="could not be read"):
        without_header(wav(b"")[:20])
