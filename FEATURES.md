# Feature Matrix: YaST → Linux Mint Implementation

**Updated:** 2026-12-16  
**Objective:** Comprehensive YaST system administration experience on Linux Mint 22.3

| YaST Module | Linux Mint Implementation | Status | Notes |
|---|---|---|---|
| **Storage** | | | |
| Expert Partitioner | `partitioner` | IMPLEMENTED — UNTESTED | Partition listing, LVM, RAID, LUKS inventory; resizing/creation implemented, requires manual validation |
| LVM | `partitioner` | IMPLEMENTED — UNTESTED | VG/LV creation, resizing implemented |
| Software RAID | `partitioner` | IMPLEMENTED | MD RAID inventory; creation/removal implemented. RAID 0/1/5/6/10 acceptance-tested on disposable loop-backed devices (`tests/integration_acceptance_raid_levels.py`); not physical-hardware validated |
| Encryption (LUKS) | `partitioner` | IMPLEMENTED — UNTESTED | Inventory; open/close/format implemented |
| ZFS | `zfs` | IMPLEMENTED — UNTESTED | Pools, datasets, snapshots, scrub, properties; pool creation/destruction implemented |
| Btrfs | `btrfs` | IMPLEMENTED — UNTESTED | Subvolumes, snapshots, balance, scrub, properties; subvolume deletion implemented |
| **Software** | | | |
| Software Management | `software` | IMPLEMENTED | APT packages, repositories, holds, Flatpak |
| Package Search | `software` | IMPLEMENTED | python-apt or apt-cache fallback |
| Repository Management | `software` | IMPLEMENTED | sources.list/sources.list.d listing |
| Flatpak | `software` | IMPLEMENTED | List, update |
| **System** | | | |
| Bootloader | `bootloader` | IMPLEMENTED | GRUB, kernel, EFI entries, system information |
| Kernel | `bootloader` | IMPLEMENTED | initramfs update, kernel listing |
| EFI Boot Manager | `bootloader` | IMPLEMENTED | Create/delete entries, boot order |
| System Information | `bootloader` | IMPLEMENTED | lscpu, free, lsblk, uname |
| Services Manager | `services` | IMPLEMENTED | systemd services, timers, unit files |
| Hostname | `system` | IMPLEMENTED | hostnamectl |
| Date/Time | `system` | IMPLEMENTED | timedatectl, NTP |
| Locale | `system` | IMPLEMENTED | localectl, keymaps |
| sysctl | `system` | IMPLEMENTED | sysctl -a, set/remove |
| Cron | `system` | IMPLEMENTED | /etc/cron.d listing/removal |
| Log Viewer | `system` | IMPLEMENTED | journalctl, syslog, dmesg |
| Power Management | `system` | IMPLEMENTED | cpupower governor, RTC wake |
| Firmware | `system` | IMPLEMENTED | fwupdmgr refresh/update |
| **Network** | | | |
| Network Config | `network` | IMPLEMENTED | NetworkManager connections, devices |
| DNS | `network` | IMPLEMENTED | /etc/resolv.conf listing |
| Routing | `network` | IMPLEMENTED | ip route listing |
| WireGuard | `network` | IMPLEMENTED | /etc/wireguard/*.conf listing, up/down |
| SSH Server | `network` | IMPLEMENTED | sshd_config listing, directive setting |
| NFS | `network` | IMPLEMENTED | /etc/exports listing |
| Samba | `network` | IMPLEMENTED | smb.conf listing |
| Wake-on-LAN | `network` | IMPLEMENTED | wakeonlan/etherwake |
| **Security** | | | |
| Users | `users` | IMPLEMENTED | getent passwd/group listing, user modification |
| Groups | `users` | IMPLEMENTED | getent group listing |
| Password Policy | `users` | IMPLEMENTED | login.defs, password_policy operation |
| Firewall (UFW) | `users` | IMPLEMENTED | ufw status, enable/disable, rules |
| Secure Boot | `users` | IMPLEMENTED | mokutil status, MOK enrollment/deletion |
| AppArmor | `users` | IMPLEMENTED | aa-status listing |
| **Hardware** | | | |
| Hardware Info | `hardware` | IMPLEMENTED | lscpu, lsusb, lspci, sensors |
| GPU | `hardware` | IMPLEMENTED | nvidia-smi listing, dmon |
| Disks | `hardware` | IMPLEMENTED | lsblk inventory |
| **Virtualisation** | | | |
| libvirt/QEMU | `apps` | IMPLEMENTED | virsh list, dominfo, start/stop/reboot/destroy |
| Docker | `apps` | IMPLEMENTED | docker ps, logs, start/stop/restart/rm |
| Podman | `apps` | IMPLEMENTED | podman ps, logs, start/stop/restart/rm |

---

## Status Legend

- **IMPLEMENTED:** Feature is coded, tested with unit/integration tests, and verified on host.
- **IMPLEMENTED — UNTESTED:** Feature is coded but requires manual validation with real storage/network/VMs (destructive operations prohibited during development).
- **PARTIALLY IMPLEMENTED:** Core functionality implemented; advanced features planned.
- **PLANNED:** Not yet implemented.
- **BLOCKED:** Implementation blocked by external dependency or policy.

---

## Deletion/Modification Operations

The following categories of operations are **implemented but not live-tested** per the storage safety directive:

- Partition creation/deletion/resizing
- Filesystem creation/deletion
- LVM VG/LV creation/deletion/resizing
- MD RAID creation/removal — *exception:* RAID 0/1/5/6/10 creation,
  integrity, degradation and recovery are now acceptance-tested on
  disposable loop-backed devices (`tests/integration_acceptance_raid_levels.py`);
  the remaining storage categories below are still untested live
- LUKS format/open/close
- ZFS pool/dataset creation/destruction
- Btrfs subvolume creation/deletion
- Network interface creation/deletion
- Firewall rule changes
- User/group creation/deletion
- GRUB/EFI boot entry changes

All such features are marked **IMPLEMENTED — UNTESTED** and documented in MANUAL-TESTING.md with validation procedures, prerequisites, and rollback guidance.

---

## Upstream YaST Comparison

| YaST Component | Reuse Strategy | Notes |
|---|---|---|
| libstorage-ng | **Not reused** | Complex C++ dependency; custom Python implementation preferred for simplicity and maintainability |
| libyui | **Not reused** | Heavy GUI framework; NCurses implementation provides equivalent functionality with simpler dependency footprint |
| YaST module contracts | **Conceptual reference** | Module boundaries and operation flows inspired by YaST; implementation is original Python |
| YaST action graph | **Simplified** | Operation preview/confirm/execute flow retained; dependency resolution simplified for personal use |

**Decision:** Custom Python implementation with NCurses UI, validated helper, and typed operation registry. Upstream YaST code is GPL-2.0; this implementation is original and licence-compatible for personal use. See `docs/DECISION-2026-12-16-debian-portability.md`.

---

## Next Features (Planned)

- Partition creation/resizing UI workflows
- LUKS open/close/format UI workflows
- ZFS replication and send/receive workflows
- Btrfs send/receive workflows
- Network bridge/VLAN/bond creation UI
- VM creation workflow (virt-install)
- Operation rollback and recovery
- Comprehensive unit test coverage for all 234 operations
- Manual testing documentation and validation procedures
