"""The sound player is JavaScript, so Node runs its tests. Node ships with CI's machines."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")
def test_sound_player():
    result = subprocess.run(
        ["node", "--test", str(Path(__file__).parent / "player.test.mjs")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
