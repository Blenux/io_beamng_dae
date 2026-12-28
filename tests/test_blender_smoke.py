"""Runs tests/blender_smoke.py inside a headless Blender when one is on
PATH — skipped otherwise (CI without Blender still gets the pure-Python
suite)."""

import os
import shutil
import subprocess

import pytest

BLENDER = shutil.which("blender")


@pytest.mark.skipif(BLENDER is None, reason="no blender binary on PATH")
def test_blender_smoke():
    script = os.path.join(os.path.dirname(__file__), "blender_smoke.py")
    r = subprocess.run(
        [BLENDER, "-b", "--factory-startup", "--python", script],
        capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, (
        f"blender smoke failed (rc={r.returncode})\n"
        f"{r.stdout[-4000:]}\n{r.stderr[-2000:]}")
