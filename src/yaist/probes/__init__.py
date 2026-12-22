"""Probe package. Each module is independent; only base.py is shared."""
from yaist.probes import (  # noqa: F401
    base, disks, filesystems, mounts, raid, lvm, luks, btrfs, zfs, zoned,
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
]
