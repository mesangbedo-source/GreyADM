# Module contracts (modular development plan)

Development proceeds **module by module** so each module fits comfortably in
one agent context window. Every module has a narrow contract and may be
developed, tested and replaced independently.

## Hard rules for every module

1. **Read-only.** No probe may invoke a command that can modify devices.
   Mutating operations live in a future, separately designed privileged
   executor module (see audit section 4.5) and are out of scope for milestone 1.
2. **Plain-data interface.** Each probe exposes one entry point:
   `collect() -> dict` returning JSON-serializable data only.
   No dataclasses leak across module boundaries except in `inventory.py`.
3. **Graceful degradation.** Missing binary, non-root permission or kernel
   feature absent => return `{"available": False, "reason": ...}`, never raise.
4. **Timeouts.** All subprocess calls use a timeout (default 10 s) and capture
   stderr for diagnostics.
5. **No cross-probe imports.** Probes import only `stadmin.probes.base`.
6. **Per-module tests.** `tests/test_<name>.py` exercises one probe against the
   live host plus synthetic-input unit tests where parsing is involved.

## Module list and status

| Module | Contract (returns) | Status |
| --- | --- | --- |
| `probes/base.py` | `run()` helper, `unavailable()` | done |
| `probes/disks.py` | `{disks: [{name, path, wwn, serial, model, size, rota, partitions: [...]}]}` | done |
| `probes/filesystems.py` | `{filesystems: [{device, fstype, uuid, label, version}]}` | done |
| `probes/mounts.py` | `{mounts: [{target, source, fstype, options, size, used, avail}]}` | done |
| `probes/raid.py` | `{arrays: [{name, devices, state}]}` | done |
| `probes/lvm.py` | `{vgs, pvs, lvs}` | done |
| `probes/luks.py` | `{luks: [{device, fstype, mapper}]}` (via lsblk; cryptsetup CLI actions vary by version) | done |
| `probes/btrfs.py` | `{btrfs: [{label, uuid, used_bytes, devices: [...]}]}` | done |
| `probes/zfs.py` | `{zfs_available: bool, pools: [...], datasets: [...]}` | done |
| `inventory.py` | merged snapshot dict + dataclasses | done |
| `render.py` | text report | done |
| `ui/ncurses` | interactive view over snapshot | done (M10, `python3 -m stadmin tui`) |
| privileged executor | typed plan -> allow-listed commands | planned, out of milestone 1 |

## Future module boundaries (context-window sized)

- **M7 UI-ncurses**: consumes only the inventory snapshot; knows nothing about
  probes or subprocesses.
- **M8 planner** (later): typed operation plan objects (target device by
  stable id, preconditions, expected effects).
- **M9 executor** (later): separate privilege domain; Polkit/helper; never
  invoked from probe code.

Keep one module per file/PR-sized unit. If a module grows beyond ~200 lines,
split it before continuing.
