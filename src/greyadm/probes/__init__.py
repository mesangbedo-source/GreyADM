"""Probe package. Each module is independent; only base.py is shared."""
from greyadm.probes import (  # noqa: F401
    base, disks, filesystems, mounts, raid, lvm, luks, btrfs, zfs, zoned,
    health,
)

#: Ordered registry: (name, module). inventory.py iterates this list.
PROBES = [
    ("disks", disks),
    ("filesystems", filesystems),
    ("mounts", mounts),
    ("raid", raid),
    ("lvm", lvm),
    ("luks", luks),
    ("btrfs", btrfs),
    ("zfs", zfs),
    ("zoned", zoned),
    ("health", health),
]
