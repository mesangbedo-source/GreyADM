"""Visual regression baselines (PR-0014 §5.6/§12, PR-0015 cat 13).

Captures static, public-safe screens through the committed pixel harness
and compares against committed baselines with a documented tolerance.
Baseline updates are explicit (GREYADM_VISUAL_UPDATE=1) and must be
recorded in the campaign register — never silently overwritten.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from visual.harness import VisualSession, tools_present, diff_ratio  # noqa: E402

SRC = Path(__file__).resolve().parent.parent / "src"
BASELINES = Path(__file__).resolve().parent / "visual" / "baselines"
TOL = 0.02  # documented comparison tolerance (font rasterisation slack)

pytestmark = pytest.mark.skipif(not tools_present(),
                                reason="Xvfb/xterm/screen/import required")

SCREENS = [
    # (name, cols, rows, keys-to-reach)
    ("cc-categories", 120, 40, ""),
    ("services-menu", 120, 40, "\r\r"),
    ("connection-name-form", 120, 40, "h\x1b[B\r"),  # hosts -> Add host...
]


@pytest.mark.parametrize("name,cols,rows,keys", SCREENS,
                         ids=[s[0] for s in SCREENS])
def test_visual_baseline(name, cols, rows, keys, tmp_path):
    base = BASELINES / f"{name}-{cols}x{rows}.png"
    s = VisualSession(cols, rows, f"vis-{name}")
    try:
        s.launch(SRC)
        import time
        time.sleep(5)
        for ch in keys:
            s.stuff(ch, 0.4)
        shot = s.capture(tmp_path / f"{name}.png")
        if os.environ.get("GREYADM_VISUAL_UPDATE") == "1":
            import shutil
            base.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(shot, base)
            pytest.skip(f"baseline updated: {base.name} (record in register)")
        assert base.exists(), f"missing baseline {base.name}"
        ratio = diff_ratio(shot, base)
        assert ratio <= TOL, f"{name}: pixel diff {ratio:.4f} > {TOL}"
    finally:
        s.stop()