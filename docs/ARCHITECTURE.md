# Stadmin Architecture

**Version:** 0.2.4  
**Date:** 2026-12-16

---

## Overview

Stadmin is a YaST-inspired NCurses system administration suite for Linux Mint and Debian-based systems. It provides a comprehensive set of storage, software, network, security, and virtualisation management tools through a modular, validated, and auditable architecture.

---

## Design Principles

1. **Read-only inventory, privileged execution:** Storage/software/network discovery uses read-only probes; all mutations go through the validated helper with explicit confirmation and audit logging.

2. **Typed operations, validated arguments:** 234 operations accept only validated typed arguments; no arbitrary shell commands or shell injection vectors.

3. **Graceful degradation:** Probes and modules degrade gracefully when tools/permissions are absent; missing dependencies do not crash the application.

4. **NCurses compatibility:** All UI components work in terminals without X, support SSH, terminal resizing, and function-key navigation.

5. **Local installation:** `yast`, `yast2`, `stadmin` commands available immediately; Xfce menu entry launches NCurses centre in terminal.

6. **No destructive operations during development:** All storage testing is read-only; destructive features are implemented but require manual validation.

---

## Architecture Layers

```
┌─────────────────────────────────────────────────────────┐
│  UI Layer (NCurses)                                     │
│  - Control centre, modules, widgets                     │
│  - src/stadmin/ui/, src/stadmin/modules/                │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Module Layer                                           │
│  - 11 modules (partitioner, zfs, btrfs, software, ...)  │
│  - src/stadmin/modules/*.py                             │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Operation Layer                                        │
│  - 234 typed operations, validated arguments            │
│  - src/stadmin/core/ops*.py                             │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Helper Layer (privileged executor)                     │
│  - sudo-only, audited, ephemeral secrets                │
│  - src/stadmin/core/helper.py                           │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Probe Layer (read-only inventory)                      │
│  - 8 probes (disks, filesystems, mounts, raid, lvm, ...)│
│  - src/stadmin/probes/*.py                              │
└─────────────────────────────────────────────────────────┘
```

---

## Core Components

### Inventory and Probes

**Purpose:** Collect read-only system information without mutation.

**Components:**
- `src/stadmin/probes/base.py`: Shared probe infrastructure (run, have, unavailable)
- `src/stadmin/probes/disks.py`: lsblk -J (disks, partitions, stable ids)
- `src/stadmin/probes/filesystems.py`: blkid -o export
- `src/stadmin/probes/mounts.py`: findmnt -J
- `src/stadmin/probes/raid.py`: /proc/mdstat, mdadm --detail
- `src/stadmin/probes/lvm.py`: vgs/pvs/lvs --reportformat json
- `src/stadmin/probes/luks.py`: lsblk (crypto_LUKS detection)
- `src/stadmin/probes/btrfs.py`: btrfs filesystem show
- `src/stadmin/probes/zfs.py`: zpool/zfs list

**Contract:** Each probe exposes `collect() -> dict` returning JSON-serializable data with `available` flag. Probes never raise; they return `{"available": False, "reason": ...}` on failure.

**Snapshot:** `src/stadmin/inventory.py` runs all probes and merges into a single snapshot dict with timestamp.

### Operation Registry

**Purpose:** Define, validate, and preview privileged operations.

**Components:**
- `src/stadmin/core/ops.py`: Registry, Prepared dataclass, Cmd/FileEdit/Pipeline/Ephemeral actions
- `src/stadmin/core/ops_storage.py`: 64 storage operations
- `src/stadmin/core/ops_software.py`: 20 software operations
- `src/stadmin/core/ops_users.py`: 24 security operations
- `src/stadmin/core/ops_system.py`: 28 system operations
- `src/stadmin/core/ops_network.py`: 24 network operations
- `src/stadmin/core/ops_virt.py`: 18 virtualisation operations

**Contract:** Each operation is registered with `@register("op_name")` decorator and accepts a dict of validated arguments. The prepare function returns a `Prepared` object with:
- `op`: operation name
- `description`: human-readable summary
- `actions`: list of Cmd, FileEdit, Pipeline, or Ephemeral objects
- `irreversible`: boolean flag
- `warnings`: list of warning strings
- `rollback_hint`: recovery guidance
- `preview()`: human-readable preview method

**Validation:** All arguments are validated with regex patterns, length limits, control-character checks, and allow-list checks (e.g., package names, device paths, unit names).

### Privileged Helper

**Purpose:** Execute validated operations with root privileges, audit logging, and secret handling.

**Components:**
- `src/stadmin/core/helper.py`: Privileged executor
- `/etc/sudoers.d/99-stadmin`: Narrow sudo rule

**Modes:**
- `--prepare OP [json-args]`: Validate and preview (no execution)
- `--execute`: Execute plan from stdin JSON with confirmation
- `--allow-list`: List all registered operations
- `--self-test`: Verify helper environment

**Security:**
- Requires root (euid == 0)
- Only allow-listed operations may run
- Arguments re-validated by prepare function
- Commands run without shell (subprocess with argv list)
- Secrets passed via stdin or temporary 0600 files
- All activity logged to `/var/log/stadmin.log` with redacted arguments
- File edits are atomic with timestamped backups in `/var/backups/stadmin/`

**Execution flow:**
1. Parse JSON plan from stdin
2. Validate `root_check` and `confirm` fields
3. Prepare each step (fail fast before any mutation)
4. For each step:
   - Create directories and ephemeral secret files
   - Execute actions (Cmd, FileEdit, Pipeline)
   - Run optional verification commands
   - Remove planned files (with backup)
   - Log result
5. Return JSON result with success/failure and any errors

### Client-Side Execution

**Purpose:** Prepare, preview, confirm, and execute operations through the helper.

**Components:**
- `src/stadmin/core/execute.py`: prepare_local, run_helper, plan_execute

**Functions:**
- `prepare_local(op, args)`: Prepare without privilege (for preview)
- `run_helper(args, stdin, sudo)`: Invoke helper via sudo
- `plan_execute(plan, ui_confirm)`: Prepare, preview, confirm, execute

### UI Layer

**Purpose:** NCurses-based interactive interface with categorized module navigation.

**Components:**
- `src/stadmin/ui/control_centre.py`: Main control centre loop
- `src/stadmin/modules/base.py`: ModuleContext, curses widgets, operation runner
- `src/stadmin/modules/*.py`: 11 module implementations

**Widgets:**
- `menu`: Vertical menu with keyboard navigation
- `search_menu`: Menu with incremental search
- `list_view`: Scrollable table with column sorting and search
- `text_input`: Single-line input (with secret mode)
- `confirm`: Yes/no confirmation dialog
- `message_box`: Scrollable message display

**Operation runner:** `run_operation(stdscr, ctx, op, args)` prepares, previews, confirms (with double confirmation for irreversible operations), executes through helper, and displays result.

### Module Layer

**Purpose:** Interactive module implementations for each administration domain.

**Components:**
- `src/stadmin/modules/partitioner.py`: Expert Partitioner
- `src/stadmin/modules/storage_zfs.py`: ZFS module
- `src/stadmin/modules/storage_btrfs.py`: Btrfs module
- `src/stadmin/modules/software.py`: Software management
- `src/stadmin/modules/services.py`: Systemd services
- `src/stadmin/modules/network.py`: Network configuration
- `src/stadmin/modules/users.py`: Users & security
- `src/stadmin/modules/bootloader.py`: Bootloader & kernel
- `src/stadmin/modules/system.py`: System administration
- `src/stadmin/modules/hardware.py`: Hardware information
- `src/stadmin/modules/apps.py`: Virtualisation & containers

**Contract:** Each module exposes `run(ctx: ModuleContext) -> None` which draws interactive views and returns when the user quits the module.

**ModuleContext:** Provides access to snapshot, stdscr, colors, and helper methods.

---

## Data Flow

### Read-Only Inventory

1. User runs `yast report` or opens control centre.
2. `inventory.collect_snapshot()` runs all 8 probes.
3. Each probe collects data via subprocess (lsblk, blkid, findmnt, etc.).
4. Probes return JSON-serializable dicts with `available` flag.
5. Inventory merges all probe results into a single snapshot dict.
6. Snapshot is passed to render/UI for display.

### Privileged Operation

1. User selects operation in module UI.
2. Module calls `run_operation(stdscr, ctx, op, args)`.
3. `prepare_local(op, args)` validates arguments and generates preview.
4. Preview is displayed in message_box.
5. User confirms with `confirm` dialog (and double confirmation for irreversible ops).
6. `run_helper(["--execute"], stdin=json_payload)` invokes helper via sudo.
7. Helper validates plan, prepares each step, executes actions, logs result.
8. Result is displayed in message_box.
9. Snapshot is invalidated to force re-collection on next view.

---

## Security Model

### Allow-Listed Operations

- Only 234 registered operations may run.
- No arbitrary shell commands or shell injection.
- All commands use subprocess with argv list (no shell=True).

### Validated Arguments

- All inputs validated with regex patterns, length limits, control-character checks.
- Device paths, package names, unit names, hostnames, etc. are validated.
- Invalid arguments are rejected before execution.

### Sudo-Only Execution

- Helper requires root (euid == 0).
- Narrow sudoers rule: `<user> ALL=(root) NOPASSWD: /usr/bin/python3 /usr/lib/stadmin/stadmin/core/helper.py`
- No NOPASSWD for arbitrary commands.

### Audit Logging

- All operations logged to `/var/log/stadmin.log`.
- Arguments are redacted (passwords, passphrases, secrets).
- Log includes timestamp, uid, operation name, result.

### Secret Handling

- Passwords/passphrases passed via stdin or temporary 0600 files.
- Secrets are redacted in logs and previews.
- Ephemeral files are created in `/run/stadmin-keys/` with 0600 mode.

### Atomic File Edits

- Configuration files are written atomically (write to temp, fsync, rename).
- Timestamped backups are created in `/var/backups/stadmin/`.
- Rollback is possible by restoring from backup.

---

## Extension Points

### Adding a New Operation

1. Add operation to `src/stadmin/core/ops_*.py` using `@register("op_name")` decorator.
2. Validate arguments with `v_*` helpers from `util.py`.
3. Return `Prepared` object with commands, file edits, warnings, rollback hint.
4. Test with `yast prepare <op> '<args>'`.
5. Update `docs/OPERATIONS.md`.

### Adding a New Module

1. Create `src/stadmin/modules/<name>.py`.
2. Implement `run(ctx: ModuleContext) -> None` function.
3. Register module with `@register_module(key, category, title, description, run_fn)`.
4. Add import to `src/stadmin/modules/__init__.py` `load_all()`.
5. Test with `yast <name>`.

### Adding a New Probe

1. Create `src/stadmin/probes/<name>.py`.
2. Implement `collect() -> dict` function.
3. Add to `src/stadmin/probes/__init__.py` PROBES list.
4. Test with `yast report` or `yast json`.

---

## Performance

- **Inventory collection:** ~2-5 seconds (depends on storage count and ZFS/Btrfs scan time).
- **Operation prepare:** <100ms (argument validation and preview generation).
- **Operation execute:** Varies by operation (apt_update ~10-30s, systemctl start <1s).
- **UI rendering:** <50ms per frame (NCurses redraw).

---

## Limitations

1. **Storage operations not live-tested:** Partition resizing, filesystem creation, LUKS management, ZFS/Btrfs destructive operations are implemented but not tested against production storage (per safety directive).

2. **No dependency resolution:** Operation planner does not automatically resolve dependencies; user must order operations correctly.

3. **No rollback automation:** Rollback hints are provided, but automatic rollback is not implemented; user must manually restore from backups.

4. **No multi-user session support:** Helper is designed for single-user interactive use; concurrent executions are not supported.

5. **Limited ZFS/Btrfs integration:** ZFS/Btrfs modules provide basic inventory and common operations; advanced features (replication, send/receive, property inheritance) are implemented but not exhaustively tested.

---

## Future Work

1. Expand Expert Partitioner: partition creation/resizing UI workflows, LUKS open/close/format.
2. Enhance ZFS/Btrfs modules: replication, send/receive, property editing.
3. Add virtualisation module: VM creation, disk management, snapshots, PCI passthrough inventory.
4. Improve network module: bridge/VLAN/bond creation, routing, proxy, VPN configuration.
5. Implement operation rollback and recovery where technically possible.
6. Add comprehensive unit tests for all 234 operations.
7. Document manual testing requirements for destructive storage operations.
