"""Pure Btrfs snapshot/subvolume helpers (no subprocesses, no curses).

Supports the unified snapshot-management feature (P0.4):

* parse the output of ``btrfs subvolume list`` into structured records;
* detect Timeshift-created snapshots (Timeshift keeps its snapshots in a
  ``timeshift`` subvolume tree);
* resolve which subvolume owns an arbitrary absolute path (longest-path
  prefix match), so operations can target the right object by path;
* summarise a subvolume set (totals, snapshots, Timeshift count).

Everything here is deterministic and unit-testable against fixture text.
"""
from __future__ import annotations

import re

# `btrfs subvolume list` lines look like:
#   ID 256 gen 607 top level 5 path @
#   ID 260 gen 700 cgen 690 top level 256 path @/.snapshots/1/snapshot
# Field order/optional columns vary slightly between btrfs-progs versions,
# so each field is matched by name rather than position.
_ID = re.compile(r"\bID\s+(\d+)")
_GEN = re.compile(r"\bgen\s+(\d+)")
_CGEN = re.compile(r"\bcgen\s+(\d+)")
_TOPLEVEL = re.compile(r"\btop level\s+(\d+)")
_PATH = re.compile(r"\bpath\s+(\S.*)$")


def parse_subvolume_list(text: str) -> list[dict]:
    """Parse ``btrfs subvolume list`` stdout into a list of records.

    Each record: {"id": int, "gen": int|None, "cgen": int|None,
    "top_level": int|None, "path": str}.  Blank/garbage lines are skipped.
    """
    out: list[dict] = []
    for line in (text or "").splitlines():
        line = line.rstrip()
        if not line.strip():
            continue
        idm = _ID.search(line)
        pm = _PATH.search(line)
        if not idm or not pm:
            continue  # not a subvolume-list row (header, error, ...)
        genm = _GEN.search(line)
        cgenm = _CGEN.search(line)
        tlm = _TOPLEVEL.search(line)
        out.append({
            "id": int(idm.group(1)),
            "gen": int(genm.group(1)) if genm else None,
            "cgen": int(cgenm.group(1)) if cgenm else None,
            "top_level": int(tlm.group(1)) if tlm else None,
            "path": pm.group(1).strip(),
        })
    return out


def is_timeshift(subvol: dict) -> bool:
    """True if a subvolume record belongs to a Timeshift snapshot tree.

    Timeshift stores its snapshots under a ``timeshift`` subvolume (default
    layout ``timeshift/snapshots/<...>``); some setups nest it under the root
    subvolume (``@/timeshift``).  We flag any path with a ``timeshift`` path
    component, which covers both.
    """
    path = (subvol.get("path") or "").strip("/")
    if not path:
        return False
    return "timeshift" in path.split("/")


def is_snapshot(subvol: dict) -> bool:
    """Heuristic: a read-only subvolume created by snapshotting.

    ``btrfs subvolume list`` does not mark ro-ness, so we use the common
    naming conventions: a ``.snapshots``/``snapshots`` tree, a ``@...snapshot``
    suffix, or a Timeshift tree.  This is a best-effort label for the UI, not
    a kernel property.
    """
    if is_timeshift(subvol):
        return True
    path = (subvol.get("path") or "").strip("/")
    parts = path.split("/")
    if any(p in (".snapshots", "snapshots") for p in parts):
        return True
    return path.endswith("snapshot") or ".snapshot" in path


def resolve_subvolume(subvols: list[dict], path: str) -> dict | None:
    """Return the deepest subvolume whose path is a prefix of `path`.

    Subvolume paths are relative to the filesystem top level (e.g. ``@``,
    ``@home``, ``timeshift/snapshots/1``).  Given a path inside the
    filesystem (``@home/alice/Documents``), the owning subvolume is the
    longest component-prefix match (``@home``).  Returns None when nothing
    matches or `path` is empty.
    """
    if not path:
        return None
    target = [c for c in path.strip("/").split("/") if c]
    best: dict | None = None
    best_len = -1
    for sv in subvols:
        comps = [c for c in (sv.get("path") or "").strip("/").split("/") if c]
        if not comps:
            continue
        if target[:len(comps)] == comps and len(comps) > best_len:
            best, best_len = sv, len(comps)
    return best


def summarize(subvols: list[dict]) -> dict:
    """Counts for the UI: total subvolumes, snapshots, Timeshift snapshots."""
    total = len(subvols)
    snaps = sum(1 for s in subvols if is_snapshot(s))
    ts = sum(1 for s in subvols if is_timeshift(s))
    return {"total": total, "snapshots": snaps, "timeshift": ts}
