# Debian-native YaST-inspired NCurses Storage Administrator (working name)

Reference audit: [docs/audit/2026-12-02-initial-source-licence-audit.md](docs/audit/2026-12-02-initial-source-licence-audit.md)
Module contracts: [docs/MODULES.md](docs/MODULES.md)

## Status

Milestone 1: **read-only inventory prototype** complete, incl. the M10
ncurses TUI (`python3 -m stadmin tui`). Debian portability of the upstream
YaST stack (libstorage-ng + libyui/libyui-ncurses) was validated in
unprivileged containers on Debian trixie; decision: see
[docs/DECISION-2026-12-16-debian-portability.md](docs/DECISION-2026-12-16-debian-portability.md).
This prototype makes **no changes to disks**. It discovers disks, partitions, filesystems,
mounts, MD RAID, LVM, LUKS, Btrfs and ZFS from userspace query interfaces only.

## Layout

```
src/stadmin/
  model.py        # typed dataclasses, JSON-serializable snapshot
  probes/         # one module per storage technology, independent
    disks.py      # lsblk -J (disks, partitions, stable ids)
    filesystems.py# blkid
    mounts.py     # findmnt -J
    raid.py       # /proc/mdstat (+ mdadm --detail when permitted)
    lvm.py        # vgs/pvs/lvs --reportformat json
    luks.py       # cryptsetup list
    btrfs.py      # btrfs filesystem show/df
    zfs.py        # zpool/zfs -p -H (optional backend)
  inventory.py    # orchestrator: run probes, merge snapshot
  render.py       # plain-text report renderer
  ui/             # (later) ncurses UI, kept independent of probes
tests/            # read-only smoke tests against the running host
docs/audit/       # licence/source audit
```

## Usage

```sh
python3 -m stadmin report        # read-only inventory to stdout
python3 -m stadmin json          # machine-readable snapshot
python3 -m stadmin tui           # read-only ncurses viewer
python3 -m unittest discover -s tests -v
```

## Rules

- Read-only by design; no destructive command is ever invoked by this code.
- Some queries (mdadm --detail, btrfs on some filesystems, ZFS) need root;
  probes degrade gracefully when unauthorized.
- Licence posture per the audit: yast-storage-ng / libstorage-ng are GPL-2.0;
  this prototype is original code and depends only on standard Debian tools
  (util-linux, mdadm, LVM2, cryptsetup, btrfs-progs, OpenZFS).
