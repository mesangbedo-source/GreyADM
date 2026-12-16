"""ZFS probe (optional backend, read-only).

OpenZFS is not universally installed on Debian; absence is normal and the
probe reports unavailable rather than an error.

Contract: collect() -> {
  "available": bool, "reason"?: str,
  "pools": [{"name": ..., "size": ..., "alloc": ..., "cap": ..., "health": ...}],
  "datasets": [{"name": ..., "mountpoint": ..., "used": ...}]
}
"""
from __future__ import annotations

from stadmin.probes.base import have, run, unavailable


def collect() -> dict:
    if not have("zpool"):
        return unavailable("zpool not found (OpenZFS not installed)")
    ok, out, _ = run(["zpool", "list", "-p", "-H", "-o",
                      "name,size,alloc,cap,health"])
    pools = []
    if ok:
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
