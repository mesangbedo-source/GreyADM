"""Regression tests for visual-capture process lifecycle (THD-02) and
capture acceptance (THD-03).

THD-02: the harness must terminate ONLY processes it owns; an unrelated
xterm session started by the test must survive harness execution.
THD-03: stuff_verify() must accept a reached marker and raise
CaptureAcceptanceError (bounded) when the marker never appears, so a
wrong-screen capture can never pass silently.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from visual.harness import (VisualSession, CaptureAcceptanceError,  # noqa: E402
                            tools_present, _sh)

SRC = Path(__file__).resolve().parent.parent / "src"

pytestmark = pytest.mark.skipif(not tools_present(),
                                reason="Xvfb/xterm/screen/import required")


def test_unrelated_xterm_survives_harness(tmp_path):
    """An xterm NOT owned by the harness session must survive."""
    started_xvfb = not _sh("pgrep -f 'Xvfb :99'").stdout.strip()
    if started_xvfb:
        _sh("Xvfb :99 -screen 0 800x600x24 >/dev/null 2>&1 &")
        time.sleep(1.0)
    sentinel = subprocess.Popen(
        "xterm -display :99 -fa 'DejaVu Sans Mono' -fs 12 -geometry 40x10 "
        "-sl 0 -e sleep 30", shell=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1.0)
        assert sentinel.poll() is None, "sentinel died before harness run"
        s = VisualSession(80, 24, "lifecycle-sentinel")
        try:
            s.launch(SRC)
            time.sleep(2.0)
            s.capture(tmp_path / "probe.png")
        finally:
            s.stop()
        time.sleep(0.5)
        assert sentinel.poll() is None, (
            "harness terminated an unrelated xterm session (THD-02 regression)")
    finally:
        try:
            sentinel.kill()
        except Exception:
            pass
        if started_xvfb:
            _sh("pkill -f 'Xvfb :99' 2>/dev/null; true")


def test_stuff_verify_accepts_and_rejects(tmp_path):
    s = VisualSession(100, 30, "lifecycle-verify")
    try:
        s.launch(SRC)
        time.sleep(5)
        s.stuff_verify("\r", "Modules: Storage", timeout=8)   # accept path
        t0 = time.time()
        with pytest.raises(CaptureAcceptanceError):
            s.stuff_verify("", "ZZZ-NOT-A-REAL-SCREEN-MARKER", timeout=2.5)
        assert time.time() - t0 < 6, "reject path not bounded"
    finally:
        s.stop()