"""Runs tests/blender_export_regression.py inside headless Blender when one
is on PATH — skipped otherwise."""

import os
import shutil
import subprocess

import pytest

BLENDER = shutil.which("blender")


@pytest.mark.skipif(BLENDER is None, reason="no blender binary on PATH")
def test_blender_export_regression():
    script = os.path.join(os.path.dirname(__file__), "blender_export_regression.py")
    result = subprocess.run(
        [BLENDER, "-b", "--factory-startup", "--python", script],
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, (
        f"blender export regression failed (rc={result.returncode})\n"
        f"{result.stdout[-4000:]}\n{result.stderr[-2000:]}")
