"""Inventory orchestrator: runs every probe and merges one snapshot.

The snapshot is a plain dict keyed by probe name. Each probe payload has an
"available" flag; downstream consumers (render, UI) must handle unavailable
probes without failing.
"""
from __future__ import annotations

import time

from stadmin.probes import PROBES


def collect_snapshot() -> dict:
    """Run all probes; return {"collected_at": iso8601, "probes": {name: payload}}."""
    probes = {}
    for name, mod in PROBES:
        t0 = time.monotonic()
        try:
            payload = mod.collect()
        except Exception as e:  # probes must not raise; belt-and-braces
            payload = {"available": False, "reason": f"probe crashed: {e}"}
        payload["_duration_ms"] = int((time.monotonic() - t0) * 1000)
        probes[name] = payload
    return {"collected_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "probes": probes}
