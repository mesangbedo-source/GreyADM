"""ZFS probe (optional backend, read-only).

OpenZFS is not universally installed on Debian; absence is normal and the
probe reports unavailable rather than an error.  Binary presence alone is
NOT sufficient: the ancient zfs-fuse package also ships ``zpool``/``zfs``
but fails at runtime unless its (long-dead) daemon is running, so the
probe verifies functionality with a real ``zpool list`` before claiming
availability.

Contract: collect() -> {
  "available": bool, "reason"?: str,
  "pools": [{"name": ..., "size": ..., "alloc": ..., "cap": ..., "health": ...}],
  "datasets": [{"name": ..., "mountpoint": ..., "used": ...}]
}
"""
from __future__ import annotations

from greyadm.probes.base import have, run, unavailable


def collect() -> dict:
    if not have("zpool"):
        return unavailable("zpool not found (OpenZFS not installed)")
    # Functional check: a present-but-broken binary (zfs-fuse without its
    # daemon, missing kernel module, unreadable /dev/zfs) must report
    # unavailable, not a misleading "available" with empty pools.
    ok, out, err = run(["zpool", "list", "-p", "-H", "-o",
                        "name,size,alloc,cap,health"])
    if not ok:
        detail = (err or out).strip().splitlines()
        why = detail[0] if detail else "zpool list failed"
        return unavailable(f"zpool present but not functional: {why}")
    pools = []
    for line in out.splitlines():
        f = line.split("\t")
        if len(f) >= 5:
            pools.append({"name": f[0], "size": f[1], "alloc": f[2],
                          "cap": f[3], "health": f[4]})
    ok2, out2, _ = run(["zfs", "list", "-p", "-H", "-o",
                        "name,mountpoint,used"]) if have("zfs") else (False, "", "")
    datasets = []
    if ok2:
        for line in out2.splitlines():
            f = line.split("\t")
            if len(f) >= 3:
                datasets.append({"name": f[0], "mountpoint": f[1], "used": f[2]})
    return {"available": True, "pools": pools, "datasets": datasets}
