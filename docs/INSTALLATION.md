# Stadmin Installation and Usage

**Version:** 0.2.4  
**Platform:** Linux Mint 22.3 (Zena), Ubuntu 24.04, Debian 12+  
**Date:** 2026-12-16

---

## Installation

### From Local DEB Package

```bash
cd /home/woxi/github/yast
./packaging/build-deb.sh 0.2.4
sudo dpkg -i stadmin_0.2.4_all.deb
```

The package installs:
- `/usr/bin/yast`, `/usr/bin/yast2`, `/usr/bin/stadmin` (symlinks)
- `/usr/lib/stadmin/stadmin/` (Python source)
- `/usr/share/applications/stadmin-yast.desktop` (Xfce menu entry)
- `/etc/sudoers.d/99-stadmin` (narrow sudo rule for helper)

### Verify Installation

```bash
yast modules
yast report
```

Expected output:
```
partitioner      Storage          Expert Partitioner
software         Software         Software Management
...
```

---

## Usage

### Control Centre (Interactive)

```bash
yast
```

Opens the NCurses control centre with categorized module navigation:
- **Storage:** partitioner, zfs, btrfs
- **Software:** software
- **System:** services, bootloader, system
- **Network:** network
- **Security:** users
- **Hardware:** hardware
- **Virtualisation:** apps

Use arrow keys to navigate, Enter to select, q/Esc to quit.

### Direct Module Invocation

```bash
yast partitioner    # Expert Partitioner
yast software       # Software management
yast services       # Systemd services
yast network        # Network configuration
yast users          # Users & security
yast bootloader     # Bootloader & kernel
yast system         # System administration
yast zfs            # ZFS storage
yast btrfs          # Btrfs storage
yast hardware       # Hardware information
yast apps           # Virtualisation & containers
```

### Read-Only Commands

```bash
yast report         # Plain-text inventory report
yast json           # Machine-readable snapshot
yast tui            # Read-only NCurses inventory viewer
yast ops            # List all 234 allow-listed operations
yast modules        # List available modules
```

### Operation Preview (No Execution)

```bash
yast prepare <op> '<json-args>'
```

Example:
```bash
yast prepare apt_update '{}'
yast prepare hostname_set '{"hostname":"new-hostname"}'
yast prepare zpool_scrub '{"pool":"zpool-raidz2","action":"status"}'
```

Returns JSON with preview, description, warnings, and rollback hint.

### Operation Execution

```bash
yast execute '<json-plan>'
```

Example:
```bash
yast execute '{"root_check":"yes","confirm":"YES","plan":[{"op":"apt_update","args":{}}]}'
```

Requires sudo access. The helper validates arguments, shows preview, asks for confirmation, executes, and logs to `/var/log/stadmin.log`.

---

## Operation Execution Flow

1. **Prepare:** Validate arguments, generate preview (no execution).
2. **Preview:** Show commands, file edits, warnings, rollback hints.
3. **Confirm:** User confirms with explicit "YES" (irreversible operations require double confirmation with typed "YES").
4. **Execute:** Helper runs commands via sudo, applies file edits atomically with backups, creates ephemeral secret files (0600 mode), logs to `/var/log/stadmin.log`.
5. **Verify:** Optional post-execution verification.
6. **Result:** Report success/failure and any verification errors.

---

## Security Model

- **Allow-listed operations only:** 234 typed operations; no arbitrary shell commands.
- **Validated arguments:** All inputs validated with regex patterns, length limits, and control-character checks.
- **Sudo-only execution:** Helper requires root; narrow sudoers rule grants access only to the helper.
- **Audit logging:** All operations logged to `/var/log/stadmin.log` with redacted arguments.
- **Secret handling:** Passwords/passphrases passed via stdin or temporary 0600 files; redacted in logs and previews.
- **Atomic file edits:** Configuration files written atomically with timestamped backups in `/var/backups/stadmin/`.
- **No NOPASSWD for arbitrary commands:** Sudoers rule grants access only to `/usr/bin/python3 /usr/lib/stadmin/stadmin/core/helper.py`.

---

## Module Details

### Expert Partitioner (`yast partitioner`)

**Inventory:**
- Disks and partitions (lsblk)
- LVM VGs, PVs, LVs
- MD RAID arrays (/proc/mdstat)
- LUKS containers (lsblk)
- Mount table (findmnt)

**Operations:**
- Partition creation/deletion/resizing (parted)
- Filesystem creation (mkfs)
- LVM VG/LV creation/deletion/resizing
- MD RAID creation/management (mdadm)
- LUKS format/open/close (cryptsetup)
- Mount/unmount, fstab/crypttab management

**Status:** IMPLEMENTED — UNTESTED (per storage safety directive)

### ZFS (`yast zfs`)

**Inventory:**
- Pools (zpool list)
- Datasets (zfs list)

**Operations:**
- Pool creation/destruction (zpool create/destroy)
- Dataset/snapshot creation/deletion (zfs create/snapshot/destroy)
- Property management (zfs set/zpool set)
- Scrub management (zpool scrub)
- Send/receive (zfs send/receive)
- Clone, rename, mount/unmount

**Status:** IMPLEMENTED — UNTESTED (per storage safety directive)

### Btrfs (`yast btrfs`)

**Inventory:**
- Filesystems (btrfs filesystem show)
- Subvolumes and snapshots

**Operations:**
- Subvolume creation/deletion/snapshots
- Balance, scrub, property management
- Device add/remove
- Send/receive

**Status:** IMPLEMENTED — UNTESTED (per storage safety directive)

### Software Management (`yast software`)

**Inventory:**
- Installed/available packages (python-apt or dpkg -l)
- Repositories (sources.list, sources.list.d)
- Flatpak applications

**Operations:**
- Package install/remove/purge/hold/unhold
- Repository add/remove (sources.list, PPA)
- Key management
- Cache clean, update, upgrade
- Flatpak install/update/remove

**Status:** IMPLEMENTED

### Services (`yast services`)

**Inventory:**
- Systemd services, timers, unit files

**Operations:**
- Start/stop/restart/enable/disable services
- Unit file management
- Daemon reload

**Status:** IMPLEMENTED

### Network (`yast network`)

**Inventory:**
- NetworkManager connections and devices
- DNS, routing, WireGuard configs
- SSH, NFS, Samba configurations

**Operations:**
- Connection up/down/modify/delete
- Interface creation (bridge/vlan/bond)
- WireGuard up/down
- SSH directive management
- NFS/Samba share management
- Wake-on-LAN

**Status:** IMPLEMENTED

### Users & Security (`yast users`)

**Inventory:**
- Users, groups
- Firewall (UFW), AppArmor, Secure Boot status

**Operations:**
- User/group creation/modification/deletion
- Password policy, sudoers rules
- UFW enable/disable, rule management
- MOK enrollment/deletion
- AppArmor profile management

**Status:** IMPLEMENTED

### Bootloader (`yast bootloader`)

**Inventory:**
- GRUB configuration
- Kernel versions
- EFI boot entries
- System information

**Operations:**
- GRUB default/cmdline management
- Kernel initramfs update
- EFI entry creation/deletion/boot order
- System information display

**Status:** IMPLEMENTED

### System (`yast system`)

**Inventory:**
- Hostname, timezone, locale, sysctl, cron, logs, power, firmware

**Operations:**
- Hostname/timezone/locale setting
- sysctl management
- Cron job management
- Log viewing (journalctl, syslog, dmesg)
- CPU governor, RTC wake, firmware updates

**Status:** IMPLEMENTED

### Hardware (`yast hardware`)

**Inventory:**
- CPU, USB, PCI, sensors
- GPU (nvidia-smi)
- Disks (lsblk)

**Operations:**
- Hardware information display
- GPU monitoring

**Status:** IMPLEMENTED

### Virtualisation (`yast apps`)

**Inventory:**
- libvirt/QEMU VMs
- Docker/Podman containers

**Operations:**
- VM start/stop/reboot/destroy
- Container start/stop/restart/remove
- Container logs

**Status:** IMPLEMENTED

---

## Troubleshooting

### Helper Not Found

```bash
# Verify helper exists
ls -l /usr/lib/stadmin/stadmin/core/helper.py

# Verify sudoers rule
cat /etc/sudoers.d/99-stadmin

# Test helper
sudo -n /usr/bin/python3 /usr/lib/stadmin/stadmin/core/helper.py --self-test
```

### Permission Denied

Ensure the sudoers rule is installed and the user is in the rule:
```bash
cat /etc/sudoers.d/99-stadmin
# Should show: <username> ALL=(root) NOPASSWD: /usr/bin/python3 /usr/lib/stadmin/stadmin/core/helper.py
```

### Module Not Found

```bash
yast modules  # List available modules
```

### Audit Log

All operations are logged to `/var/log/stadmin.log`:
```bash
sudo tail -f /var/log/stadmin.log
```

---

## Uninstallation

```bash
sudo dpkg -r stadmin
```

This removes:
- `/usr/bin/yast`, `/usr/bin/yast2`, `/usr/bin/stadmin`
- `/usr/lib/stadmin/`
- `/usr/share/applications/stadmin-yast.desktop`
- `/etc/sudoers.d/99-stadmin`

Backups in `/var/backups/stadmin/` are preserved.

---

## Development

### Repository

```bash
cd /home/woxi/github/yast
git log --oneline -10
```

### Build and Test

```bash
# Build DEB package
./packaging/build-deb.sh 0.2.4

# Run unit tests
python3 -m unittest discover -s tests -v

# Test control centre (pty smoke test)
PYTHONPATH=src timeout 10 python3 -m stadmin
```

### Add New Operation

1. Add operation to `src/stadmin/core/ops_*.py` using `@register("op_name")` decorator.
2. Validate arguments with `v_*` helpers from `util.py`.
3. Return `Prepared` object with commands, file edits, warnings, rollback hint.
4. Test with `yast prepare <op> '<args>'`.
5. Update `docs/OPERATIONS.md`.

---

## Support

- **Documentation:** `docs/OPERATIONS.md`, `ROADMAP.md`, `FEATURES.md`, `PROGRESS.md`
- **Issue tracking:** Local git repository at `/home/woxi/github/yast`
- **Audit log:** `/var/log/stadmin.log`
- **Backups:** `/var/backups/stadmin/`
