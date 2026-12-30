"""Shared probe infrastructure.

Every probe module imports only from here. Provides:
- run(argv, timeout): safe subprocess wrapper -> (ok, stdout, stderr)
- unavailable(reason): the standard "cannot answer" payload
"""
from __future__ import annotations

import subprocess

from greyadm.core.util import resolve_binary

DEFAULT_TIMEOUT = 10


def have(binary: str) -> bool:
    """True if `binary` exists on PATH or in the standard system sbin
    dirs (/usr/sbin, /sbin). Cached; canonical impl in greyadm.core.util."""
    from greyadm.core.util import have as _util_have
    return _util_have(binary)


def run(argv: list[str], timeout: int = DEFAULT_TIMEOUT) -> tuple[bool, str, str]:
    """Run a read-only command. Never raises; returns (ok, stdout, stderr)."""
    argv = list(argv)
    argv[0] = resolve_binary(argv[0])  # OE-5: execution matches detection
    try:
        p = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return p.returncode == 0, p.stdout, p.stderr
    except FileNotFoundError:
        return False, "", f"binary not found: {argv[0]}"
    except subprocess.TimeoutExpired:
        return False, "", f"timeout after {timeout}s: {' '.join(argv)}"
    except OSError as e:  # e.g. permission denied
        return False, "", str(e)


def unavailable(reason: str) -> dict:
    """Standard degraded payload for a probe that cannot answer."""
    return {"available": False, "reason": reason}
