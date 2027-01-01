# Changelog

All notable changes to this project will be documented in this file.

## [1.0.2] - 2027-01-01

Maintenance release focused on terminal rendering fidelity, helper
compatibility and release integrity. No new application features.

### Fixed

- Control-centre labels and descriptions that no longer fit are marked with
  an ellipsis instead of being cut mid-word.
- Input cursors are placed inside the input field; stray block cursors are
  hidden on non-input screens.
- Framed-dialog titles are truncated with an ellipsis at the frame budget.
- Truncation budgets are display-width aware: wide Unicode (2-cell)
  characters no longer break column alignment.
- `helper.cmd_install_sudo` resolves sudo rules on tty-less hosts via a lazy
  guarded `getlogin()` fallback.

### Internal (test/harness, not user-facing)

- Owned-process visual-capture lifecycle and condition-based capture
  acceptance; capture virtual screen sized to the terminal window;
  environment-gated RAID sync coverage; condition-based render synchronisation
  in module end-to-end checks; permanent licence-inclusion and visual-baseline
  regression suites.

## [1.0.1] - 2026-12-30

Maintenance release focused on software distribution, licensing,
documentation and release integrity. This release introduces no new
application features.

### Added

- The complete Apache License 2.0 and the project attribution documents
  (`LICENSE`, `NOTICE`, `LICENSING.md`) are now physically included in
  every official distribution package.
- Permanent automated licence inclusion verification
  (`tests/licence_audit.py`, `tests/test_licence_inclusion.py`) covering
  source archives, DEB, RPM, SRPM and AppImage artifacts, with negative
  regression fixtures for missing, incomplete, corrupted or inconsistent
  licensing documents.
- Official GreyADM "Grey Prompt" branding: SVG masters under
  `assets/branding/` and the hicolor application icon set under
  `assets/icons/`, installed by the DEB, RPM and AppImage packaging
  paths; desktop entries reference `Icon=greyadm`.
- `docs/BRANDING.md`: the approved symbol, colours, variants, icon usage
  and terminal identity.
- Permanent Linux software RAID acceptance coverage for RAID 0, 1, 5, 6
  and 10 (`tests/integration_acceptance_raid_levels.py`): real kernel
  mdadm arrays built through GreyADM's own operations on disposable
  loop-backed devices, verifying creation, member and level
  identification, status and health, filesystem creation and mounting,
  SHA-256 data integrity, degradation, replacement and rebuild, and
  removal.

### Changed

- Packaging documentation is installed world-readable, and the Debian
  copyright file is now installed alongside the documentation.
- Package-level licence verification commands, expected installation
  locations, required inspection tools and release acceptance
  requirements are documented in `docs/PACKAGING.md`.
- Updated author and maintainer information and official repository
  links.
- Desktop entries are distribution-neutral: the Debian launcher no
  longer hardcodes a terminal emulator, so the application launcher also
  works on desktop editions that do not ship it.
- Zoned/SMR modules surface actionable guidance when `blkzone` is
  missing, and the prerequisite is documented for Debian-family hosts
  where it is not packaged.

## [1.0] - 2026-12-27

### Added

- Official release — promotion from the accepted v0.7 security-corrected
  line (commit eff0ec6, v0.7 tag).
- Unified cross-distribution source (Leap/Tumbleweed/Ubuntu/Debian/Fedora
  validated; native packages built per distribution).
- Six integrated product corrections from the worker campaigns:
  TW-001 (mdstat RAID-level parsing), TW-002/TW-003 (distribution-portable
  GRUB command resolution), TW-007 (parted 3.8 extended/logical,
  sector-exact), TW-008 (exfat label flag portability) and UB-004
  (deterministic canonical module registration order).
- Security model: installing GreyADM never auto-grants privileges —
  admin-controlled authorization (opt-in `--install-sudo` or visudo);
  refused/cancelled elevation performs nothing and reports an informative
  error.
- Note: the historical [1.0] - 2026-12-26 entry records the premature
  1.0 bump of the 0.4.5 line (kept as history); this entry is the
  official 1.0 release.

## [0.7] - 2026-12-27

### Added

- Security milestone — installing GreyADM no longer auto-grants
  administrative privileges to any user (mission §4):
  - DEB (build-deb.sh), OBS (packaging/debian) and RPM (%post) packaging
    create NO sudoers rules; legacy packaging-era auto-grants are retired
    only on exact template match (migration notice), admin-customized
    content is preserved, uncertain-era drop-ins (99-yaist/99-stadmin/
    yaist-*) are untouched with a notice; prerm/removal never removes
    admin-managed sudoers files.
  - execute.py: informative error when privilege elevation is unavailable
    or refused — admin opt-in via `helper.py --install-sudo` or visudo;
    root invocation works directly; refused/cancelled elevation performs
    nothing.
  - Docs (README, PACKAGING, ARCHITECTURE, INSTALLATION,
    OBS-DISTRIBUTION) aligned to the admin-controlled privilege model.
- Note: version 0.6 is the accepted integration baseline (its entries are
  preserved in history); version 1.0 remains reserved for the future
  official release.

## [0.6] - 2026-12-26

### Added

- Integrated development candidate: Tumbleweed and Ubuntu worker-campaign
  fixes integrated into master, test harness reconciled.
  - TW-001: mdstat RAID-level parsing fix — state tokens
    ((auto-read-only)/(frozen)) no longer captured as the level.
  - TW-002/TW-003: distribution-portable GRUB command resolution
    (grub-*/grub2-* tool families, sbin-aware detection) for the
    default-entry/reboot-once ops and the _grub_cmd preview.
  - TW-007: parted 3.8 MBR extended/logical partitioning, sector-exact
    (final correction: extended container at the sector-exact start,
    logical one sector later; exact-unit positions only, fail-fast
    otherwise).
  - TW-008: exfat label flag portability across exfatprogs/exfat-utils.
  - UB-004: deterministic canonical module registration order in
    load_all (+ regression test).
  - UB-001..UB-003 + QA-D9: test-harness reconciliation — condition-based
    navigation, exact frame titles, stable identities.
- Note: version 0.6 is a LOCAL development candidate; version 1.0 is
  reserved for the future official release.

## [0.5] - 2026-12-26

### Added

- Pre-integration development baseline: the uncorrected 1.0-bump source
  re-versioned to 0.5; Ubuntu and Tumbleweed campaign corrections pending
  integration (see provenance audit).

## [1.0] - 2026-12-26

### Added

- Version milestone: 0.4.5 -> 1.0. No functional changes since 0.4.5;
  stable-release packaging of the 0.4.5 tree (GreyADM rebrand, storage
  monitoring gaps closed, QA acceptance fixes). Release artifacts are
  distro-named: greyadm-1.0.tar.xz, greyadm-1.0-debian13.deb,
  greyadm-1.0-ubuntu27.04.deb, greyadm-1.0-fedora45.rpm,
  greyadm-1.0-leap16.1.rpm,
  greyadm-1.0-tumbleweed-snapshot20261224.rpm,
  GreyADM-1.0-x86_64.AppImage.

## [0.4.5] - 2026-12-24

### Added

- Storage monitoring gaps closed: read-only `btrfs_device_stats` op
  (per-device read/write/corruption error counters) with a Btrfs menu
  entry; MD RAID sync monitoring in the raid probe (sysfs `sync_action`
  merged with `/proc/mdstat` progress — recovery/rebuild/reshape/check
  percent) shown in the partitioner's MD RAID table; `mdadm --replace`
  exposed in the partitioner TUI (op already existed).
- Docs: `btrfs_send` incremental/resume semantics documented (no
  mid-stream resume in btrfs-progs; incremental `-p` is the resume
  pattern); OPERATIONS.md Btrfs table refreshed (was missing mkfs,
  restore, device replace, subvolume list).

### Fixed

QA acceptance defects (docs/DEFECT-REGISTER.md):

- QA-D7 (HIGH): `mdadm_replace` built an argv that cannot work on
  mdadm 4.4 (`--replace` marks existing members; `--with` needs a
  pre-added spare; failed members cannot be marked, and mdadm marks
  the old device before failing). The op now composes the canonical
  fail → remove → add flow (natively verified by QA), rejects
  old == new, guards the new device with `assert_destructive_safe`,
  and carries a warning + rollback hint. The partitioner flow notes
  the ACTIVE-member precondition.
- QA-D1 (MEDIUM): `run_operation` (modules/base.py) dropped the
  helper's captured stdout, so read-only ops with data output (e.g.
  `btrfs_device_stats`) showed nothing. Result boxes now include the
  op's stdout under a separator line.
- QA-D2 (MEDIUM): partitioner "Replace member" could only pick whole
  disks for the new member; it now also accepts any device with a
  stable ID via the `_stable_ref` mapping — partition-level members
  (single-disk multi-partition RAID) are selectable.
- QA-D4 (LOW): `_preview_and_confirm` built preview/warning lines it
  never displayed; warnings are now shown in a message box before
  confirmation (dead code removed).
- QA-D6 (LOW): raid probe `detail` read mdadm --export keys that
  mdadm 4.4 never emits (`Raid_Disks`/`State`/`UUID`), so detail was
  always empty and `yaist report` rendered `state=?`. The probe now
  passes the real `mdadm --detail --export` key=value pairs through
  verbatim, and the renderer derives state from mdstat (`degraded`
  when a member is marked failed).
- QA-D8 (HIGH): `assert_destructive_safe`'s parent-disk rule refused
  same-disk partition member replacement — single-disk multi-partition
  RAID is a supported target. `mdadm_replace` now passes the removed
  member as `member_sibling`; the guard waives the MD-member-parent
  protection only when both targets are partitions of the same disk,
  that disk is not an OS/boot disk, backs no mounted or swap device,
  and the sibling is the active member. OS disks, mounted/swap targets
  and whole-disk operations stay refused; `v_diskid` hard rule intact.
- QA-D8 addendum: the `mdadm_replace` internal `--remove` step retries
  a bounded number of times (~1 s apart) on transient "Device or
  resource busy" only — the kernel's md fail→remove transition is
  racy (intermittent, quantified by QA). `Cmd` gained `retry_busy` /
  `retry_delay` fields, implemented in the helper's `_run_cmd`; every
  other error fails immediately and is never masked.

### Tests

- `tests/test_raid_probe.py`: /proc/mdstat parsing + sync-state merge
  (modern and legacy progress formats, sysfs degradation); export
  detail passthrough with real MD_* keys (QA-D6).
- `tests/test_btrfs_ops.py`: `btrfs_device_stats` argv/read-only flag.
- `tests/test_partitioner_ops.py`: `mdadm_replace` corrected
  fail → remove → add argv + warning/rollback + old==new rejection
  (QA-D7) + hard-rule kernel-letter rejection.
- `tests/test_ui.py`: `run_operation` surfaces helper stdout
  (QA-D1) and shows warnings before confirming (QA-D4).
- `tests/test_probes.py`: report renders real RAID state
  (`state=active`/`state=degraded`, never `state=?`) (QA-D6).

### Changed

- **Rebrand: YaIST -> GreyADM** (Grey Administration Manager; tagline
  "Administration with less CLI."). Project, repository, packages and
  executable renamed `yaist` -> `greyadm`; Python namespace
  `yaist.*` -> `greyadm.*`; env vars `YAIST_*` -> `GREYADM_*` (older
  names kept as fallbacks where they gate user data). TUI title is
  "GreyADM Control Centre" with the tagline and version displayed on
  the title bar (when terminal width allows) and in the terminal
  title. Historical docs, changelog entries, screenshots and the
  `legacy/` archive keep their original names.
- **Packages:** DEB `greyadm_0.4.5_all.deb` (Conflicts/Replaces/
  Breaks `yaist (<< 0.4.5)`; stadmin relationships retained), RPM
  `greyadm-0.4.5-1.*` (Obsoletes `yaist < 0.4.5`, Provides
  `yaist = 0.4.5`), AppImage `GreyADM-0.4.5-x86_64.AppImage`
  (APPID `org.greyadm.GreyADM`). Dependency structure unchanged
  (lvm2 Recommends, cryptsetup/btrfs alternations).
- **Config migration on upgrade:** DEB postinst / RPM %post migrate
  `~/.config/yaist` -> `~/.config/greyadm` and
  `~/.local/state/yaist` -> `~/.local/state/greyadm` (and the
  stadmin-era sources when no newer era exists), plus the app-managed
  system paths (`/var/log/yaist*`, `/var/backups/yaist`, apt-proxy,
  pwquality, `cron.d/yaist-*`, `sudoers.d/yaist-*` drop-ins). Rules:
  greyadm wins when both eras are present; older data is left intact
  (never deleted); ownership/modes preserved; repeatable. The `yaist`
  executable is not kept.
- Rebuilt `YaIST-0.4.4-x86_64.AppImage` from current 0.4.4 source:
  `packaging/build-appimage.sh` default VERSION 0.4.3 -> 0.4.4 and
  desktop-entry branding aligned to YaIST ("YaIST System
  Administration"), matching the DEB/RPM entries. `SHA256SUMS`
  regenerated to list only the four current 0.4.4 packages.

### Removed

- Obsolete install packages dropped from the repo tree (0.4.0/0.4.2/
  0.4.3 AppImage/DEB/RPM artifacts); they remain recoverable from git
  history, tags and GitHub releases. The `legacy/` stadmin-era archive
  is deliberately retained.

## [0.4.4] - 2026-12-23

### Added

- Storage management suite (8 modules in the Storage category): Expert
  Partitioner with full op exposure (mkpart/mklabel/mkfs/mount/fstab/
  LVM/MD-RAID/LUKS), unified Btrfs snapshot manager, Btrfs replication
  (send/receive) and recovery (restore), Disk Health (SMART + badblocks),
  Zoned/SMR support, Storage Inspector with stable object IDs, Storage
  Performance (iostat).
- Btrfs: multi-device/profile mkfs (incl. RAID1C3/C4, RAID5/6, mixed),
  device replace, unified snapshot creation/deletion.
- LUKS: format/open/close, key management, header ops — verified
  end-to-end (7-phase integration).
- HARD RULE: all disk manipulation targets stable disk IDs
  (`/dev/disk/by-id|by-uuid`), never volatile kernel letters — enforced by
  the `v_diskid()` validator on every disk-targeting op; disks without a
  stable ID are refused (scsi_debug test emulation exempt).
- Safety: OS-disk/mounted/swap/in-use guards re-verify by capacity and
  mount state before every destructive op.
- Monitoring: Btrfs device-stats op + TUI entry; MD RAID sync/resilver
  monitoring (sysfs `sync_action` + `/proc/mdstat` parsing) with a sync
  column in the partitioner RAID table; `mdadm --replace` TUI flow incl.
  partition-level member replacement via stable-ID mapping.
- QA acceptance suite: tuiwright/pexpect acceptance tests, single-disk
  multi-partition RAID integration test, defect register and acceptance
  report (docs/DEFECT-REGISTER.md, docs/ACCEPTANCE-REPORT-2026-12-23.md).

### Changed

- Software module: dpkg-query fallback parsing (no shell, control chars
  via argv).
- Storage Performance module: menu-first UI so it opens instantly.
- Probes: disk/zoned records carry udev by-id links; RAID probe passes
  real `mdadm --detail --export` keys through verbatim, array state
  derived from mdstat (`degraded` on `(F)` members).
- `mdadm_replace` follows correct mdadm 4.4 semantics (fail → remove →
  add composition) with a bounded retry on transient EBUSY at the remove
  step; rejects old == new; warns about non-redundancy before confirm.
- Safety guard: tightly-scoped exemption allowing same-disk partition
  member replacement for mdadm replace only (`member_sibling`); OS-disk,
  mounted and swap protection unchanged.
- TUI: operation results display helper stdout; op warnings are shown
  before the confirmation prompt.

## [0.4.3] - 2026-12-20

### Added

- `tests/tui_harness.py`, `tests/test_tui_control_centre.py` and
  `tests/test_modules.py`: PTY-driven end-to-end tests for the real
  ncurses interface (navigation, all 20 modules, ground-truth checks
  against `systemctl`/`lsblk`/`zpool`/`findmnt`/`mokutil`/`dpkg`).
- `tests/tw_helpers.py` and `tests/test_tw_round1.py`: second,
  independent end-to-end driver built on **tuiwright** (Playwright-style
  PTY + keyboard injection), including an ACS/terminfo compatibility
  note and a catalogue of deliberately untested destructive operations.
- `packaging/build-appimage.sh`: reproducible AppImage build (staging
  tree, generated icon, `AppRun`, automatic `appimagetool` download).

### Fixed

- `src/yaist/modules/software.py`: package *section* is read from
  `pkg.candidate` (python-apt `Package` has no `section` attribute) and a
  `None` candidate is guarded against; this crashed the software module
  list view.

### Packaging

- `yaist_0.4.3_all.deb`, `yaist-0.4.3-1.noarch.rpm`,
  `YaiST-0.4.3-x86_64.AppImage`; spec bumped 0.4.0 -> 0.4.3.

## [0.4.0] - 2026-12-18

### Changed

- **Project naming unification: YaiST — Yet another Intelligent Setup
  Tool.** Python package `stadmin` -> `yaist` (src/yaist), command
  `yast`/`stadmin` -> `yaist`, config `~/.config/stadmin` ->
  `~/.config/yaist` (with transparent read fallback to the old path and
  DEB postinst migration), state dir `~/.local/state/stadmin` ->
  `~/.local/state/yaist`, sudoers rule `99-yaist` (old `99-stadmin`
  removed on upgrade), desktop entry `yaist.desktop` (Name: YaiST
  System Administration), packages `yaist_0.4.0_all.deb`,
  `yaist-0.4.0-1.fc45.noarch.rpm`/`.src.rpm`,
  `YaiST-0.4.0-x86_64.AppImage`. The DEB declares
  `Conflicts/Replaces: stadmin (<< 0.4.0)` for a clean takeover.
- Historical STAdmin packages (0.2.x/0.3.x) moved to `legacy/`
  (superseded; kept for history, not presented as current packages).

## [0.3.1] - 2026-12-18

### Added

- **Secure Boot and MOK module** (Security category): native mokutil
  backend — Secure Boot status, enrolled/pending MOK listings, confirmed
  enrollment request (`mokutil --import` with the native password prompt
  on the terminal, ncurses suspended, passwords never captured or
  logged), post-reboot verification (`mokutil --test-key`). UEFI/mokutil
  absence handled gracefully; enrollment is conventional OK only (AI OK
  never authorizes it); no delete/reset/revoke/reboot actions exposed.
- **Packaging** (docs/PACKAGING.md): AppImage (bundled CPython 3.12
  runtime, manual appimagetool toolchain via mirrors), Fedora 45 RPM
  (noarch, via rootless podman; packaging/rpm/stadmin.spec) + SRPM, DEB
  via existing build-deb.sh; SHA256SUMS for all artifacts. Isolated
  install/startup/removal tests: Fedora 45 (dnf, python3 dependency
  resolution) passed; Debian/Ubuntu container images via mirror.gcr.io
  (docker.io unreachable from this network).

### Notes

- RPM `License: LicenseRef-Project-License-Undeclared` (the repository
  has no LICENSE file; none is claimed on the project's behalf).
- Unsigned RPMs install with `--nosignature`/dnf local warning (no GPG
  signing key configured for these artifacts).

## [0.3.0] - 2026-12-18

### Added

- **MX Linux / antiX tools investigation** (Phase 1-3): 36 repositories
  cloned into ref/mxlinux/ (gitignored, investigation only); full source
  adoption matrix + inventory + attribution in
  docs/MX-TOOLS-INVESTIGATION.md. No MX code copied; ideas/commands
  adapted only.
- **Quick System Info module** (sysinfo): inxi-based report with
  read-only fallback, services/logs/storage views, AI diagnostics via
  the shared run_ai_ok mechanism (credentials never collected).
- **Software Integrity module** (integrity): file hash verification
  (ISO/tarball/AppImage/package vs sibling checksum files), GPG
  signature verification, read-only APT repository release-signature
  verification (checkaptgpg-inspired).
- **Disk Usage Analysis module** (diskusage): strictly read-only du/df
  analysis + AI explanation (mx-cleanup-inspired; deletion excluded).
- **Rescue Scan module** (rescuescan): read-only detection of Linux
  installations via findmnt + os-release (chroot-rescue-inspired; no
  chroot/mount operations).
- **Software module**: package profile export/import (MX user-installed-
  packages-inspired; apt-mark showmanual, chunked apt_install, OK and
  AI OK modes) and distro-aware multimedia codec installation (approved
  apt op).
- **tests:** test_mx_adoption.py (74 total).

## [0.2.9] - 2026-12-18

### Added

- **Remote host management (SSH):** host registry (~/.config/stadmin/hosts.json,
  0600; name/hostname/port/user/key), control-centre host selector ([h]),
  prominent title-bar host display, connection testing, connect/disconnect.
  Host-aware `base.run()`: read-only module listings execute on the remote
  machine over SSH; host key verification is never disabled and the user's
  ~/.ssh/config applies. Privileged operations stay on the local backend.
- **Remote libvirt:** Virtualisation module "Remote VM host" — virsh
  connection URIs (qemu+ssh://user@host/system) for VM list/dominfo/start/
  shutdown/etc. (virt ops gained an optional validated `uri`), plus remote
  networks and storage pools; no virt-manager/STAdmin needed remotely;
  libvirt/permission/connection failures reported informatively.
- **AI Configuration: multi-provider.** Built-in presets (OpenAI,
  Anthropic, Google Gemini, DeepSeek, Ollama, LM Studio, Custom) with
  editable URLs; protocols openai/openai-compatible/anthropic/gemini
  (verified against official API docs); model discovery + manual entry;
  multiple saved providers; keys 0600, masked, redacted from logs/audit.
- **OK / AI OK modes:** conventional OK (LLM proposes allow-listed ops,
  per-op approval, existing backend) and AI OK (iterative
  investigate-propose-execute-verify loop with duplicate-attempt rejection,
  round cap, history-fed corrections, final verdict, audit). Wired into
  APT/Flatpak/dependency flows; kernel build failures get AI investigation.
- **tests:** test_remote.py, test_ai_ok.py, extended test_ai.py (63 total).
- **packaging fix:** sudoers helper rule now allows arguments — a
  sudoers spec without arguments matches only argument-less invocations,
  so every privileged helper call previously failed with
  "sudo: a password is required" under `sudo -n`.

## [0.2.8] - 2026-12-18

### Fixed

- **bootloader crash:** text_input called the nonexistent module-level
  `curses.move()`; now uses `stdscr.move()`. Entering a kernel parameter
  (GRUB module) no longer crashes. All text_input callers benefit.
- **menu label/description overlap:** _item_row computes the description
  offset from the actual label length.

### Added

- **Artificial Intelligence category** with four modules: Software Updates
  (APT/Flatpak/AppImage), Kernel Management, Dependency Resolution, AI
  Configuration.
- **core/ai.py:** OpenAI-compatible LLM client (endpoint/model/credential
  from ~/.config/stadmin/ai.json, mode 0600, nothing hardcoded; model
  discovery + connection test), allow-listed ops extraction from LLM
  replies (the LLM never receives a shell), context gathering and a
  JSONL audit trail. AI-assisted operations execute only through the
  existing prepare/confirm/helper backend after explicit approval;
  destructive removals are never executed automatically.
- **Kernel Management workflow:** kernel discovery, runtime fetch of the
  latest official releases from kernel.org (no hardcoded version),
  download/extract, user-supplied patches with mandatory documented
  purpose, baseline config + olddefconfig, build-dependency check via
  approved apt ops, logged long build (curses suspended), installation of
  built debs alongside existing kernels via dpkg_install_local +
  initramfs_update (default GRUB entry/timeout untouched, no auto-reboot),
  Secure Boot/signing status, storage/net/GPU driver option comparison,
  logs & rollback instructions.
- **tests:** test_text_input.py (pty: insert/delete/accept/cancel at the
  crash site), test_ai.py (config round-trip + 0600, ops allow-list
  extraction, releases parsing, registration).

## [0.2.7] - 2026-12-18

### Added

- **Hardware module: interactive monitors.** New menu entries GPU Monitor
  (nvtop), CPU and Memory Monitor (htop) and Disk I/O Monitor (iotop)
  run the native executables: the ncurses screen is suspended with
  `curses.endwin()`, the tool gets the terminal directly, curses is
  restored on exit and the Hardware menu reopens with the selection
  preserved. Missing binaries and missing root privileges (iotop, via a
  narrow `sudo -n` sudoers rule added by the package) show informative
  messages instead of crashing. Existing Hardware Information, GPU
  Information (nvidia-smi) and Disks entries unchanged.
- **tests:** tests/test_hardware.py (menu order, registration).

## [0.2.6] - 2026-12-18

### Changed

- **ncurses interface: classic YaST blue theme.** Full-screen blue
  background, white text, cyan selection bar, yellow key hints, white bold
  frame titles (active frame bold white, inactive cyan); monochrome
  fallback without color support.
- **Control centre: two-frame YaST main window.** Categories frame (left)
  and modules-of-active-category frame (right), title bar, bottom key-hint
  bar; Tab/arrows switch frames, Enter opens a module, Esc/q backs out.
  Minimum terminal size 60x12 with a friendly message below it.

### Fixed

- **menu() start bug:** the 4th positional parameter was `start`, so every
  caller passing `colors_ok` positionally (`True` -> 1) opened menus with
  the first item skipped. Signature reordered to
  `menu(stdscr, title, items, colors_ok=True, start=0)`.
- **search_menu/list_view column overlap:** long labels ran into the
  description column; label/description columns are now computed and
  truncated per cell.
- **Widget resize handling:** menu, search_menu, list_view, message_box,
  confirm and _double_confirm now redraw on KEY_RESIZE.
- **tests:** added tests/test_ui.py (signature regression, category order,
  pane geometry).

## [0.2.5] - 2026-12-18

### Fixed

- **core/util.py `run()`:** passing `capture_output=True` together with an
  explicit `stdout` raised `ValueError: stdout and stderr arguments may not be
  used with capture_output` on Python >= 3.10.1, crashing every interactive
  module listing that goes through `modules.base.run` (Virtualisation
  Docker/Podman, Hardware, Network, Services, Software, System, Bootloader,
  Users, ZFS). The function now uses `capture_output=True` when capturing and
  explicit `stdout`/`stderr=PIPE` for the `stdout_file` branch; stderr is
  captured and returned there instead of leaking to the terminal.
- **tests:** added `tests/test_util_run.py` regression tests covering the
  reported exception, stderr capture, exit codes, timeout, stdin input and
  `stdout_file` behaviour.

## [0.2.4] - 2026-12-16

### Added

- **Core infrastructure:** operation registry, typed operations, validated helper, client-side execution
- **234 privileged operations** across 6 operation modules:
  - Storage: partitions, filesystems, mounts, LVM, RAID, LUKS, ZFS, Btrfs
  - Software: APT, dpkg, Flatpak, repositories, PPA, keys
  - Users: users, groups, password policy, sudo, ACL, UFW, AppArmor, Secure Boot, certificates
  - System: systemd, GRUB, EFI, kernel modules, hostname, timezone, locale, sysctl, cron, logging, power, firmware
  - Network: NetworkManager, ip, WireGuard, proxy, SSH, NFS, Samba, WoL
  - Virtualisation: libvirt/QEMU, Docker/Podman, compose, backups, replication
- **11 NCurses modules** across 7 categories:
  - Storage: partitioner, zfs, btrfs
  - Software: software
  - System: services, bootloader, system
  - Network: network
  - Security: users
  - Hardware: hardware
  - Virtualisation: apps
- **UI components:** control centre, menu, search_menu, list_view, text_input, confirm, message_box
- **CLI entry points:** `yast`, `yast2`, `stadmin` with direct module invocation and read-only commands
- **Local DEB package** with Xfce desktop entry, narrow sudoers rule, symlinks
- **Documentation:** ROADMAP.md, FEATURES.md, PROGRESS.md, CHANGELOG.md

### Verified

- 13/13 unit tests pass
- Helper self-test: 234 operations registered, audit log writable
- Control centre pty smoke test: categories, modules, quit
- Module list: 11 modules across 7 categories
- Installed on Linux Mint 22.3: yast, yast2, stadmin commands operational
- Sudo helper: narrow sudoers rule, root execution verified

### Known Limitations

- Storage operations (partition resizing, filesystem creation, LUKS, ZFS/Btrfs destructive operations) implemented but not live-tested per safety directive
- All destructive features marked **IMPLEMENTED — UNTESTED — MANUAL VALIDATION REQUIRED**

---

## [0.1.0] - 2026-12-15

### Added

- Read-only inventory prototype with 8 storage probes (disks, filesystems, mounts, raid, lvm, luks, btrfs, zfs)
- Snapshot orchestrator (`inventory.py`)
- Plain-text report renderer (`render.py`)
- Read-only NCurses inventory viewer (`ui/ncurses.py`)
- Unit tests: test_parsers.py, test_probes.py, test_tui.py
- Verified on host: all probes collect data, report renders, TUI starts

### Verified

- Disks: 8 SATA disks, 3 NVMe disks, 16 ZVOLs
- ZFS: 3 pools (raidz2, mirror, apple)
- Btrfs: multiple subvolumes
- LVM: no VGs
- Network: NetworkManager active
- Packages: apt, dpkg, flatpak, python3-apt available

---

## [0.0.x] - 2026-12-15

### Added

- Initial audit of upstream YaST source and licence posture
- Debian portability validation in unprivileged containers
- Decision: custom Python implementation with NCurses UI; libstorage-ng/libyui not reused
