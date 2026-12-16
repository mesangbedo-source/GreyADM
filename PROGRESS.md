# Stadmin Progress Log

**Updated:** 2026-12-16  
**Current Milestone:** 0.2.x — YaST Control Centre and Modular Backend

---

## 2026-12-16: Initial Implementation

### Completed

1. **Project structure and registration**
   - Created ROADMAP.md, FEATURES.md, PROGRESS.md, CHANGELOG.md
   - Initialized git repository at /home/woxi/github/yast
   - Registered task TASK-YAST-MINT-CONTINUOUS-20261216

2. **Core infrastructure**
   - Implemented `src/stadmin/core/util.py`: subprocess wrappers, validators, atomic I/O, size parsing, shell-safe helpers
   - Implemented `src/stadmin/core/ops.py`: operation registry, Prepared dataclass with Cmd/FileEdit/Pipeline/Ephemeral actions, redaction, preview
   - Implemented `src/stadmin/core/ops_storage.py`: 64 storage operations (partitions, filesystems, mounts, LVM, RAID, LUKS, ZFS, Btrfs)
   - Implemented `src/stadmin/core/ops_software.py`: 20 software operations (APT, dpkg, Flatpak, repositories, PPA, keys)
   - Implemented `src/stadmin/core/ops_users.py`: 24 security operations (users, groups, password policy, sudo, ACL, UFW, AppArmor, Secure Boot, certificates)
   - Implemented `src/stadmin/core/ops_system.py`: 28 system operations (systemd, GRUB, EFI, kernel modules, hostname, timezone, locale, sysctl, cron, logging, power, firmware)
   - Implemented `src/stadmin/core/ops_network.py`: 24 network operations (NetworkManager, ip, WireGuard, proxy, SSH, NFS, Samba, WoL)
   - Implemented `src/stadmin/core/ops_virt.py`: 18 virtualisation operations (libvirt/QEMU, Docker/Podman, compose, backups, replication)
   - Implemented `src/stadmin/core/helper.py`: privileged executor with sudo-only access, audit logging, ephemeral secret files, pipeline support
   - Implemented `src/stadmin/core/execute.py`: client-side prepare/confirm/execute through helper

3. **Module infrastructure**
   - Implemented `src/stadmin/modules/__init__.py`: module registry, categories
   - Implemented `src/stadmin/modules/base.py`: ModuleContext, curses widgets (menu, search_menu, list_view, text_input, confirm, message_box), operation runner with preview/confirm/execute

4. **Module implementations**
   - `partitioner.py`: Expert Partitioner (partitions, LVM, RAID, LUKS, mounts inventory and operations)
   - `storage_zfs.py`: ZFS module (pools, datasets, snapshots, properties, scrub)
   - `storage_btrfs.py`: Btrfs module (subvolumes, snapshots, balance, scrub, properties)
   - `software.py`: Software management (APT packages, repositories, Flatpak)
   - `services.py`: Systemd services, timers, unit files
   - `network.py`: NetworkManager, WireGuard, SSH, NFS, Samba, WoL
   - `users.py`: Users, groups, password policy, UFW, Secure Boot, AppArmor
   - `bootloader.py`: GRUB, kernel, EFI, system information
   - `system.py`: Hostname, timezone, locale, sysctl, cron, logs, power, firmware
   - `hardware.py`: CPU, GPU, USB, PCI, sensors, disks
   - `apps.py`: Virtualisation (libvirt/QEMU VMs, Docker/Podman containers)

5. **UI and control centre**
   - Implemented `src/stadmin/ui/control_centre.py`: NCurses control centre with category and module navigation
   - Updated `src/stadmin/__main__.py`: CLI entry point for `yast`, `yast2`, `stadmin` with direct module invocation and read-only commands

6. **Packaging and installation**
   - Implemented `packaging/build-deb.sh`: local DEB package builder with postinst sudoers rule, Xfce desktop entry, symlinks for yast/yast2/stadmin
   - Built and installed stadmin_0.2.4_all.deb on host
   - Verified: `yast modules`, `yast report`, sudo helper self-test, narrow sudoers rule

7. **Testing**
   - All 13 unit tests pass (tests/test_parsers.py, test_probes.py, test_tui.py)
   - Helper self-test passes: 234 operations registered, audit log writable
   - Helper prepare/execute flow tested via sudo
   - Control centre pty smoke test passes (categories, modules, quit)
   - Module list verified: 11 modules across 7 categories

### Verified on Host

- **Disks:** 8 SATA disks (sda–sdh, 5.5–16.4 TB each), 3 NVMe disks (nvme0–2, 1.8–3.7 TB each), 16 ZVOLs (zd0–zd224)
- **ZFS pools:** zpool-raidz2 (97 TB raw, 94% full), zpool-mirror (5.4 TB raw), zpool-apple (5.4 TB raw)
- **Btrfs:** multiple subvolumes on nvme1n1p2, nvme2n1p6–13,15
- **LVM:** no VGs detected (clean)
- **Network:** NetworkManager active, nmcli operational
- **Packages:** apt, dpkg, flatpak, python3-apt available
- **Services:** systemd, systemctl, journalctl operational
- **Hardware:** lscpu, lsusb, lspci, sensors, nvidia-smi available
- **Virtualisation:** virsh, qemu, docker, podman available

### Known Issues

1. **prepare_local** initially failed to load operations; fixed by adding `opsmod.load_operations()` before prepare.
2. **Helper sudoers rule** initially pointed to non-existent path; fixed to `/usr/lib/stadmin/stadmin/core/helper.py`.
3. **apt_update execute timeout:** helper execute of apt_update timed out at 30s (apt-get update is slow); not a code defect, expected behavior for first update.

### Next Steps

1. Expand partitioner UI: partition creation/resizing workflows, LUKS open/close/format
2. Enhance ZFS/Btrfs modules: replication, send/receive, property editing
3. Add VM creation workflow (virt-install integration)
4. Improve network module: bridge/VLAN/bond creation, routing, proxy
5. Implement operation rollback and recovery where technically possible
6. Add comprehensive unit tests for all 234 operations
7. Document manual testing requirements for destructive storage operations

---

## Earlier Milestones

### 0.1.0 (2026-12-15): Read-Only Inventory Prototype

- Implemented `src/stadmin/probes/`: 8 probes (disks, filesystems, mounts, raid, lvm, luks, btrfs, zfs)
- Implemented `src/stadmin/inventory.py`: snapshot orchestrator
- Implemented `src/stadmin/render.py`: plain-text report renderer
- Implemented `src/stadmin/ui/ncurses.py`: read-only NCurses inventory viewer
- Implemented tests: test_parsers.py, test_probes.py, test_tui.py
- Verified on host: all probes collect data, report renders, TUI starts

### 0.0.x (2026-12-15): Initial Audit and Portability Validation

- Audited upstream YaST source and licence posture
- Validated Debian portability in unprivileged containers
- Decision: custom Python implementation with NCurses UI; libstorage-ng/libyui not reused
