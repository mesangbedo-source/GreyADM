# YaIST VM Migration — Handover

Date: 2026-12-22. This VM (`woxi@192.168.122.218`, yaistDebian, Debian 13) is the
**exclusive** YaIST development / testing / execution environment (see AGENTS.md).

## Repository
- Active repo: `/home/woxi/yaist` (full clone: git history, branches, uncommitted changes preserved; HEAD `3ea74c5`).
- Backup (do not delete): `/home/woxi/github/yast` on the Ryzen host.
- venv: `/home/woxi/yaist/.venv` (pytest 9.2.0, pytest-asyncio 1.5.0, tuiwright 0.2.1, pexpect 4.9.0, pyte 0.8.2).

## AI agents (both point at Ryzen LLM: basalt `http://192.168.1.151:11434/v1`, model `Qwen4-35b-A3b`)
- PATH (already in `~/.bashrc`): `~/.local/node24/bin`, `~/.npm-global/bin`, `~/.local/bin`, plus `/usr/sbin:/sbin`.
- **Pi 1.4.0** (Node v24.24.0): config `~/.pi/agent/{models.json,settings.json}`. Launch: `cd ~/yaist && pi`.
- **OpenCode v2.6.6**: config `~/.config/opencode/opencode.json`, binary `~/.local/bin/opencode`.
  - Launch: `cd ~/yaist && opencode`
  - **YOLO mode: `cd ~/yaist && opencode --auto`** (auto-approves permissions not explicitly denied).
- Skills: `~/.agents/skills` (80 skills). No MCP servers, no real API keys, no host-specific providers copied.

## Storage dev disks (virtual only; NEVER touch vda)
- `vda` 150 GiB — OS disk, **strictly protected**. `vdb`–`vdg` 6 × 10 GiB — partitioning/FS testing.
  `vdh` 70 GiB — single-disk multi-partition RAID testing.
- Tools: mdadm 4.4, parted 3.6, e2fsprogs 1.47.2, xfsprogs 6.13, dosfstools 4.2, cryptsetup 2.7.5,
  util-linux 2.41 (sfdisk/blkid/wipefs/lsblk), btrfs-progs, mokutil. OpenZFS and virsh are NOT installed.

## Test results in the VM (2026-12-22)
- Main suite (14 files): **120 passed, 4 skipped, 0 failed** (73 subtests).
- TUIwright round 1 (`tests/test_tw_round1.py`): **50 passed, 4 skipped** (gated: zpool, btrfs premise, virsh).
- Pexpect round 2 (`tests/test_pe_round2.py`): **50 passed, 2 skipped** (gated: zpool, virsh).
- Fixes applied during migration: software.py dpkg-query fallback + error handling (both agents of that bug
  pre-date migration), zfs test gating, TUIwright/Pexpect ground-truth tests de-hardcoded from host disks
  (nvme0n1p2/nvme/sd → lsblk-derived) and tool-gated (zpool/virsh/btrfs/mokutil stderr).

## Isolation audit (verified)
- Block devices: virtio `vda`–`vdh` + 2 virtual CD-ROMs only; no `/dev/sd*`, no host passthrough.
- No libvirt socket, no NFS/CIFS/9p/virtiofs/ZFS mounts, no host storage-pool visibility.
- No VM→Ryzen credentials: Ryzen `authorized_keys` contains no VM key; VM has no Ryzen SSH config entry.
- Only network service used toward Ryzen: TCP 11434 (LLM inference).

## Limitations
- OpenCode install had to be copied over LAN (GitHub/opencode.ai unreachable from VM); npm `opencode-ai` maxes at 1.19.6.
- zpool/virsh-dependent tests are skipped, not deleted — they re-activate where those tools exist.
- System apt nodejs (v20.19.2) remains but is shadowed by `~/.local/node24` in PATH.
- Destructive operations must still go through `yaist/core/helper.py` allow-list + sudo (VM sudoers drop-in `/etc/sudoers.d/90-woxi-test`).
