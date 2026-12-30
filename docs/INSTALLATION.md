# GreyADM Installation and Usage

**Version:** 0.4.5  
**Platform:** Debian, Fedora, openSUSE (tested); pure Python 3  
**Date:** 2026-12-24

---

## Installation

### From Local DEB Package

```bash
cd /path/to/greyadm-source
./packaging/build-deb.sh 0.4.5
sudo dpkg -i greyadm_0.4.5_all.deb
```

The package installs:
- `/usr/bin/greyadm` (launcher)
- `/usr/lib/greyadm/greyadm/` (Python source)
- `/usr/share/applications/greyadm.desktop` (desktop entry)

No sudoers rule is installed: GreyADM never auto-grants privileges.
Non-root privileged operations need an admin-authorized rule (opt in:
`python3 /usr/lib/greyadm/greyadm/core/helper.py --install-sudo` as
admin, or visudo); root invocation works directly. Refused or cancelled
elevation performs nothing and reports an informative error.

Upgrading from the pre-rename `yaist` package replaces it
(`yaist (<< 0.4.5)` is broken/replaced); user configuration
`~/.config/yaist` is migrated to `~/.config/greyadm` automatically
(greyadm wins when both exist; older data is left intact).

### From RPM (Fedora / openSUSE)

```bash
./packaging/build-rpm.sh 0.4.5        # Fedora 45 container build
sudo dnf install build/rpm/greyadm-0.4.5-1*.noarch.rpm
# openSUSE: same spec, native build -> greyadm-0.4.5-1.noarch.rpm
sudo zypper install greyadm-0.4.5-1.noarch.rpm
```

### AppImage

```bash
./packaging/build-appimage.sh 0.4.5   # -> build/appimage/GreyADM-0.4.5-x86_64.AppImage
chmod +x GreyADM-0.4.5-x86_64.AppImage
./GreyADM-0.4.5-x86_64.AppImage       # or --appimage-extract, then squashfs-root/AppRun
```

### Verify Installation

```bash
greyadm modules
greyadm report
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
greyadm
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
greyadm partitioner    # Expert Partitioner
greyadm software       # Software management
greyadm services       # Systemd services
greyadm network        # Network configuration
greyadm users          # Users & security
greyadm bootloader     # Bootloader & kernel
greyadm system         # System administration
greyadm zfs            # ZFS storage
greyadm btrfs          # Btrfs storage
greyadm hardware       # Hardware information
greyadm apps           # Virtualisation & containers
```

### Read-Only Commands

```bash
greyadm report         # Plain-text inventory report
greyadm json           # Machine-readable snapshot
greyadm tui            # Read-only NCurses inventory viewer
greyadm ops            # List all 234 allow-listed operations
greyadm modules        # List available modules
```

### Operation Preview (No Execution)

```bash
greyadm prepare <op> '<json-args>'
```

Example:
```bash
greyadm prepare apt_update '{}'
greyadm prepare hostname_set '{"hostname":"new-hostname"}'
greyadm prepare zpool_scrub '{"pool":"examplepool","action":"status"}'
```

Returns JSON with preview, description, warnings, and rollback hint.

### Operation Execution

```bash
greyadm execute '<json-plan>'
```

Example:
```bash
greyadm execute '{"root_check":"yes","confirm":"YES","plan":[{"op":"apt_update","args":{}}]}'
```

Requires sudo access. The helper validates arguments, shows preview, asks for confirmation, executes, and logs to `/var/log/greyadm.log`.

---

## Operation Execution Flow

1. **Prepare:** Validate arguments, generate preview (no execution).
2. **Preview:** Show commands, file edits, warnings, rollback hints.
3. **Confirm:** User confirms with explicit "YES" (irreversible operations require double confirmation with typed "YES").
4. **Execute:** Helper runs commands via sudo, applies file edits atomically with backups, creates ephemeral secret files (0600 mode), logs to `/var/log/greyadm.log`.
5. **Verify:** Optional post-execution verification.
6. **Result:** Report success/failure and any verification errors.

---

## Security Model

- **Allow-listed operations only:** 234 typed operations; no arbitrary shell commands.
- **Validated arguments:** All inputs validated with regex patterns, length limits, and control-character checks.
- **Sudo-only execution:** Helper requires root; GreyADM never auto-grants privileges — non-root privileged ops need an admin-authorized sudoers rule (helper-only opt-in via `--install-sudo` or visudo).
- **Audit logging:** All operations logged to `/var/log/greyadm.log` with redacted arguments.
- **Secret handling:** Passwords/passphrases passed via stdin or temporary 0600 files; redacted in logs and previews.
- **Atomic file edits:** Configuration files written atomically with timestamped backups in `/var/backups/greyadm/`.
- **No automatic grants / no NOPASSWD for arbitrary commands:** Packages install no sudoers rules; the admin opt-in rule grants access only to `/usr/bin/python3 /usr/lib/greyadm/greyadm/core/helper.py`.

---

## Module Details

### Expert Partitioner (`greyadm partitioner`)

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

### ZFS (`greyadm zfs`)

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

### Btrfs (`greyadm btrfs`)

**Inventory:**
- Filesystems (btrfs filesystem show)
- Subvolumes and snapshots

**Operations:**
- Subvolume creation/deletion/snapshots
- Balance, scrub, property management
- Device add/remove
- Send/receive

**Status:** IMPLEMENTED — UNTESTED (per storage safety directive)

### Zoned / SMR (`greyadm zoned`)

**Prerequisite — blkzone:** zone reports and resets use `blkzone`
(util-linux sys-utils). Note that blkzone is **not packaged for
Debian/Ubuntu-based systems (including Linux Mint)** — build it from the
util-linux sources (`sys-utils/blkzone.c`) and place it in your PATH.
When zoned devices are present but blkzone is missing, the module shows
this guidance instead of failing with a bare op error.

**Inventory:** zoned block devices (host-managed/host-aware, real SMR or
null_blk emulation), zone report, zone-range reset (irreversible).

### Software Management (`greyadm software`)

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

### Services (`greyadm services`)

**Inventory:**
- Systemd services, timers, unit files

**Operations:**
- Start/stop/restart/enable/disable services
- Unit file management
- Daemon reload

**Status:** IMPLEMENTED

### Network (`greyadm network`)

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

### Users & Security (`greyadm users`)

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

### Bootloader (`greyadm bootloader`)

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

### System (`greyadm system`)

**Inventory:**
- Hostname, timezone, locale, sysctl, cron, logs, power, firmware

**Operations:**
- Hostname/timezone/locale setting
- sysctl management
- Cron job management
- Log viewing (journalctl, syslog, dmesg)
- CPU governor, RTC wake, firmware updates

**Status:** IMPLEMENTED

### Hardware (`greyadm hardware`)

**Inventory:**
- CPU, USB, PCI, sensors
- GPU (nvidia-smi)
- Disks (lsblk)

**Operations:**
- Hardware information display
- GPU monitoring

**Status:** IMPLEMENTED

### Virtualisation (`greyadm apps`)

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
ls -l /usr/lib/greyadm/greyadm/core/helper.py

# Verify the helper's sudo rule (admin opt-in; never auto-installed)
cat /etc/sudoers.d/99-greyadm 2>/dev/null || echo "no rule installed (opt in via helper.py --install-sudo as admin)"

# Test helper
sudo -n /usr/bin/python3 /usr/lib/greyadm/greyadm/core/helper.py --self-test
```

### Permission Denied

GreyADM never auto-grants privileges: if elevation is refused, the user
needs an admin-authorized rule (or run GreyADM as root). Install the
narrow opt-in rule as admin:

```bash
sudo python3 /usr/lib/greyadm/greyadm/core/helper.py --install-sudo
# or verify an existing admin rule:
cat /etc/sudoers.d/99-greyadm
# Shows: <username> ALL=(root) NOPASSWD: <helper path> (helper only)
```

### Module Not Found

```bash
greyadm modules  # List available modules
```

### Audit Log

All operations are logged to `/var/log/greyadm.log`:
```bash
sudo tail -f /var/log/greyadm.log
```

---

## Uninstallation

```bash
sudo dpkg -r greyadm
```

This removes:
- `/usr/bin/greyadm`
- `/usr/lib/greyadm/`
- `/usr/share/applications/greyadm.desktop`

Admin-managed sudoers rules (`/etc/sudoers.d/99-greyadm` or rules the
admin added) are NOT removed — removal never drops admin-managed
authorization; remove such rules manually if desired.

Backups in `/var/backups/greyadm/` are preserved. Migrated user
configuration (`~/.config/greyadm/`) is preserved.

---

## Development

### Repository

```bash
cd /path/to/greyadm-source
git log --oneline -10
```

### Build and Test

```bash
# Build DEB package
./packaging/build-deb.sh 0.4.5

# Run unit tests
python3 -m unittest discover -s tests -v

# Test control centre (pty smoke test)
PYTHONPATH=src timeout 10 python3 -m greyadm
```

### Add New Operation

1. Add operation to `src/greyadm/core/ops_*.py` using `@register("op_name")` decorator.
2. Validate arguments with `v_*` helpers from `util.py`.
3. Return `Prepared` object with commands, file edits, warnings, rollback hint.
4. Test with `greyadm prepare <op> '<args>'`.
5. Update `docs/OPERATIONS.md`.

---

## Support

- **Documentation:** `docs/OPERATIONS.md`, `ROADMAP.md`, `FEATURES.md`
- **Issue tracking:** the GreyADM source repository (local git checkout)
- **Audit log:** `/var/log/greyadm.log`
- **Backups:** `/var/backups/greyadm/`
