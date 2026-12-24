# AGENTS.md — GreyADM repository rules

## MANDATORY ISOLATION POLICY (non-negotiable, overrides everything)

The dedicated KVM virtual machine **`woxi@192.168.122.218` (hostname
`yaistDebian`)** is the **exclusive development, testing, debugging and
execution environment for GreyADM**. This applies to Pi, OpenCode, all
subagents, automated tests and development scripts.

- All GreyADM development, testing, debugging and disk manipulation must
  take place **inside this VM**. The Ryzen host (`ryzen`) provides only
  the LLM inference service (basalt endpoint, `192.168.1.151:11434`) and
  serves as the backup location of this repository.
- **No disk manipulation is permitted on the Ryzen host** — no disk,
  partition, filesystem, RAID, LVM or storage-pool operations of any kind
  on the host or any other machine, including by the agent, subagents,
  tests, or scripts.
- Do not expose physical host disks, host storage pools, host filesystem
  passthrough, or the host libvirt socket to the VM. The VM's disks are
  virtual disks only (`vda`–`vdh`).
- Do not create or transfer SSH credentials that grant access from the
  VM back to the Ryzen host (no host private keys on the VM, no VM keys
  in the host's `authorized_keys`).
- Before any storage manipulation, verify the execution environment and
  the target device (hostname, kernel, block device identities by size and
  path, mount state).
- If SSH connectivity to the VM is lost, or the environment cannot be
  verified, stop all storage operations immediately and never fall back
  to local execution.
- This policy overrides YOLO mode, automatic approvals, and all other
  project instructions.

### Migrated repository location (VM)

- Repo: `/home/woxi/yaist` (full clone with git history; venv at
  `/home/woxi/yaist/.venv`).
- Backup/original: `/home/woxi/github/yast` on Ryzen (do not delete).

### VM storage map (verified 2026-06-26 by lsblk on the VM)

| Device | Size | Role | Policy |
| --- | --- | --- | --- |
| `vda` | 150 GiB | VM OS disk (`vda1` /boot/efi, `vda2` / and /home) | **STRICTLY PROTECTED — never touch** |
| `vdb`–`vdg` | 6 × 10 GiB | partitioning / filesystem development and testing | writable test targets |
| `vdh` | 70 GiB | single-disk, multiple-partition RAID development/testing | writable test target |

Device names must never be assumed: always identify disks by actual
capacity and verify mount status before operating.

## Testing policy

- End-to-end TUI tests run **in the VM**: Round A with the TUIwright
  harness, Round B with Pexpect. Unit tests may run anywhere (they do not
  touch disks), but any test that manipulates storage must execute on the
  VM only.
- Existing destructive-free test suites must keep passing.
- Independent verification with native Linux storage utilities
  (`lsblk`, `blkid`, `findmnt`, `mdadm`, `parted`, `wipefs`) is required
  after every storage operation claimed as successful.