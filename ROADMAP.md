# GreyADM Development Registry

**Updated:** 2026-12-16  
**Status:** Active development on Linux Mint 22.3 (Zena)  
**Objective:** Comprehensive YaST system administration suite for personal Linux Mint workstation.

---

## Current Milestone: 0.2.x — YaST Control Centre and Modular Backend

**Completed:**
- ✅ NCurses control centre with categorized module navigation
- ✅ 234 privileged operations registered across 11 modules
- ✅ Validated helper with sudo-only execution and audit logging
- ✅ Expert Partitioner (partitions, LVM, RAID, LUKS, mounts)
- ✅ ZFS module (pools, datasets, snapshots, scrub, properties)
- ✅ Btrfs module (subvolumes, snapshots, balance, scrub, properties)
- ✅ Software module (APT packages, repositories, Flatpak)
- ✅ Services module (systemd services, timers, unit files)
- ✅ Network module (NetworkManager, WireGuard, SSH, NFS, Samba, WoL)
- ✅ Users module (users, groups, password policy, UFW, Secure Boot, AppArmor)
- ✅ Bootloader module (GRUB, kernel, EFI, system information)
- ✅ System module (hostname, timezone, locale, sysctl, cron, logs, power, firmware)
- ✅ Hardware module (CPU, GPU, USB, PCI, sensors, disks)
- ✅ Apps module (libvirt/QEMU VMs, Docker/Podman containers)
- ✅ Local DEB package with Xfce menu entry and narrow sudoers rule
- ✅ Installed on host: `yast`, `yast2`, `yaist` commands operational
- ✅ Unit tests (13/13 pass), integration tests with real host discovery

**Next priorities:**
1. Expand Expert Partitioner: partition resizing, filesystem creation, LUKS management
2. Enhance ZFS/Btrfs modules: property editing, replication, send/receive workflows
3. Add virtualisation module: VM creation, disk management, snapshots, PCI passthrough inventory
4. Improve network module: bridge/VLAN/bond creation, routing, proxy, VPN configuration
5. Implement operation rollback and recovery where technically possible
6. Add comprehensive unit tests for all 234 operations
7. Document manual testing requirements for destructive storage operations

---

## Planned Modules — Virtualisation

The following capability modules are **Planned — Not Yet Implemented** (no device
binding, kernel/bootloader/IOMMU configuration or VM modification is performed by
GreyADM for these — planning documentation only):

### GPU Passthrough — Planned — Not Yet Implemented

Dedicated GPU passthrough management module for KVM/QEMU/libvirt virtual machines.
Planned capabilities:

- GPU discovery and identification
- IOMMU availability detection
- IOMMU group inspection
- GPU and associated audio function identification
- VFIO driver binding and unbinding
- GPU assignment to virtual machines
- GPU removal from virtual machines
- host and guest GPU allocation management
- passthrough compatibility checks
- configuration persistence and restoration

### PCIe Passthrough — Planned — Not Yet Implemented

General-purpose PCIe device passthrough management module. Planned device support:
SATA and SAS storage controllers, Host Bus Adapters (HBAs), NVMe controllers,
network interface cards, USB controllers and other compatible PCIe devices.
Planned capabilities:

- PCIe device enumeration
- PCI address and device identification
- IOMMU group inspection
- host driver identification
- VFIO device assignment
- VM device attachment and detachment
- device configuration persistence
- device restoration to the host

---

## Architecture

```
src/yaist/
  __main__.py              # CLI entry point (yast, yast2, yaist)
  inventory.py             # snapshot orchestrator
  render.py                # plain-text report renderer
  core/
    util.py                # subprocess wrappers, validators, atomic I/O
    ops.py                 # operation registry, preview, execution
    ops_*.py               # 6 modules registering 234 typed operations
    helper.py              # privileged executor (sudo-only, audited)
    execute.py             # client-side prepare/confirm/execute
  modules/
    base.py                # curses widgets, context, operation runner
    partitioner.py         # Expert Partitioner (partitions, LVM, RAID, LUKS)
    storage_zfs.py         # ZFS module (pools, datasets, snapshots)
    storage_btrfs.py       # Btrfs module (subvolumes, balance, scrub)
    software.py            # Software management (APT, Flatpak)
    services.py            # Systemd services, timers, unit files
    network.py             # NetworkManager, WireGuard, SSH, NFS, Samba
    users.py               # Users, groups, firewall, Secure Boot, AppArmor
    bootloader.py          # GRUB, kernel, EFI, system information
    system.py              # Hostname, timezone, locale, sysctl, cron, logs
    hardware.py            # CPU, GPU, USB, PCI, sensors
    apps.py                # Virtualisation (libvirt, Docker/Podman)
  ui/
    control_centre.py      # NCurses control centre main loop
    ncurses.py             # read-only inventory viewer (legacy)
  probes/
    base.py                # probe infrastructure (run, have, unavailable)
    disks.py, filesystems.py, mounts.py, raid.py, lvm.py, luks.py, btrfs.py, zfs.py
tests/
  test_parsers.py, test_probes.py, test_tui.py
packaging/
  build-deb.sh             # local DEB package builder
docs/
  ROADMAP.md, FEATURES.md, PROGRESS.md, CHANGELOG.md
  MODULES.md, DECISION-2026-12-16-debian-portability.md
```

---

## Development Principles

1. **Read-only probes, privileged executor:** inventory collection is read-only; all mutations go through the helper with explicit confirmation and audit logging.
2. **Typed operations, validated arguments:** 234 operations accept only validated typed arguments; no arbitrary shell commands.
3. **Graceful degradation:** probes and modules degrade gracefully when tools/permissions are absent.
4. **NCurses compatibility:** all UI components work in terminals without X, support SSH, terminal resizing.
5. **Local installation:** `yast`, `yast2`, `yaist` commands available immediately; Xfce menu entry launches NCurses centre in terminal.
6. **No destructive operations during development:** all storage testing is read-only; destructive features are implemented but require manual validation.

---

## Known Limitations

- **Storage operations not live-tested:** partition resizing, filesystem creation, LUKS management, ZFS/Btrfs destructive operations are implemented but not tested against production storage (per safety directive).
- **ZFS pool creation/destroy:** implemented, requires manual validation with disposable storage.
- **Btrfs subvolume deletion:** implemented, requires manual validation.
- **LVM thin provisioning:** implemented, requires manual validation.
- **RAID operations:** MD RAID creation/removal implemented, requires manual validation.

All destructive storage features are marked **IMPLEMENTED — UNTESTED — MANUAL VALIDATION REQUIRED** in FEATURES.md and documented in MANUAL-TESTING.md.

---

## Installation

```bash
# Build and install
cd /path/to/greyadm-source
./packaging/build-deb.sh 0.2.4
sudo dpkg -i yaist_0.2.4_all.deb

# Verify
yast modules
yast report
```

---

## Next Steps

1. Add partition creation/resizing workflows to Expert Partitioner UI
2. Implement LUKS open/close/format in partitioner module
3. Add ZFS replication and send/receive workflows
4. Enhance network module with bridge/VLAN/bond creation
5. Add VM creation workflow (virt-install integration)
6. Expand unit test coverage for all 234 operations
7. Create MANUAL-TESTING.md with validation procedures
8. Document rollback and recovery procedures
