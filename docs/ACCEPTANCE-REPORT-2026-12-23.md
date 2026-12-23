# YaIST Acceptance Report — 2026-12-23

Agent B (independent QA & acceptance). Subject: commit `3773352`
("storage: monitoring gaps — btrfs device stats op, RAID sync monitoring,
mdadm replace TUI") plus full regression; re-verification of A's fixes
`12353a5` (QA-D1/D2/D4/D6/D7) and `d122dbb` (QA-D8 + EBUSY retry).
Environment: KVM guest `yaistDebian` (systemd-detect-virt=kvm), repo
`/home/woxi/yaist`, master at `d122dbb`, nothing pushed.

Status: FINAL — verdict in §4.

## 1. Test Results

| Stage | Suite / command | Executed | Passed | Failed | Skipped | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | `tests/test_tw_round1.py` (tuiwright, dedicated process, 12:00) | 58 | 52 | 1 | 5 | Sole failure = QA-D3 (test-side premise, fixed test-side, re-run passes). Skips: ZFS×3 (by design), btrfs-fs premise (unprivileged), virsh (absent). Evidence: `/tmp/opencode/yaist-qa-evidence/tw-round1-acceptance.log` |
| 2-sup | `tests/test_tw_acceptance_stage1.py` (tuiwright, root, own process) | 6 | 5 | 1 | 0 | Sole failure = QA-D1 E2E-confirmed (Device stats counters not displayed). Evidence: `tw-acceptance-stage1.log` |
| 3 | `tests/test_pe_round2.py` (pexpect, dedicated process, 11:01) | 56 | 52 | 0 | 4 | Skips: ZFS×3 + virsh absent. No product defects from pexpect mechanism. Evidence: `pe-round2-acceptance.log` |
| 3.5 | `tests/integration_acceptance_raid.py` (sdg/QM00031) — first pass @ 3773352 | 1 | 1 | 0 | 0 | 259s, replace_via=fallback-remove-add (QA-D7 defect path; version-contaminated by 12353a5 landing mid-run). Evidence: `integration-raid.log` |
| 3.5-r1 | same, @ 12353a5 | — | — | — | — | Killed mid-run: A's `d122dbb` landed during execution (mixed-version state); log kept as D7-era evidence only. QA-D8 refusal signature + transient EBUSY reproduced on it. |
| 3.5-r2 | same, @ d122dbb (identity gate passed) | 1 | 1 | 0 | 0 | **258s, `replace_via=yaist-op`** — QA-D8 fix verified E2E (same-disk p1→p3 via product op); negative checks (old==new, kernel-letter) rejected; recovery/members/integrity verified. Evidence: `integration-raid-d122dbb.log` |
| 3.5-x | scratch QA-D6/D8 verification (sda/sdb/sdc, root, `scratch-d8-d6.py`) | 6 checks | 6 | 0 | 0 | probe detail MD_* keys; report state=active/degraded(+sdc1(F)); cross-disk replace via op OK; teardown clean. Evidence: `scratch-d8-d6.log` |
| 3.5-y | EBUSY retry verification (`retry-verify.py`, 15 checks) | 15 | 15 | 0 | 0 | persistent busy fails after exactly 4 attempts (0.31s, unmasked); transient absorbed; non-busy single-attempt; default one-shot; wiring fail/add=0, remove=3. Evidence: `retry-verify.log` |
| 3.5-b | `tests/integration_btrfs_replication.py` (sda/YAISTSATA2 + sdg/QM00031, distinct sizes) | 1 | 1 | 0 | 0 | full send→receive (sha256), incremental (RO parent, smaller stream), btrfs_restore recovery. 0.97s. Teardown clean. Evidence: `integration-replication.log` |
| 3.5-c | `tests/integration_luks.py` (sdb/YAISTSATA3) | 1 | 1 | 0 | 0 | format/open/mkfs/mount/payload/passphrase-change/header-backup lifecycle. 62.3s. Teardown clean (no mapper residue). Evidence: `integration-luks.log` |
| 3.5-d | `tests/integration_health.py` (virtual: scsi_debug + loop) | 2 | 2 | 0 | 0 | SMART op vs direct smartctl consistency; badblocks read/write via ops. 1.42s. Evidence: `integration-health.log` |
| 3.5-e | `tests/integration_zoned.py` (null_blk EMULATED zoned — NOT physical SMR) | 2 | 2 | 0 | 0 | zoned probe + ops on host-managed emulated device. 0.38s. Teardown verified (no nullb*, modules gone). Evidence: `integration-zoned.log` |
| 2-sup-r | `tests/test_tw_acceptance_stage1.py` (root) re-run @ d122dbb | 8 | 8 | 0 | 0 | QA-D1 counters displayed (E2E); QA-D2 partition-level path + letter refusals; QA-D4 warning-before-confirm. First pass 7/8 (test-side: message_box dismisses on Esc, not Enter — fixed test-side). Evidence: `tw-acceptance-stage1-d122dbb.log` |
| 5-a | non-PTY unit batch @ d122dbb (all tests except modules/tw×2/pe) | 283 | 283 | 0 | 0 | + 10 subtests passed. A's claim "259+10" verified modulo batch composition (B's batch includes test_tui*/storage_safety/health_ops). 69s. Evidence: `regression-units-d122dbb.log` |
| 5-b | `tests/test_modules.py` @ d122dbb (own process) | 25 | 21 | 0 | 4 | + 63 subtests passed. 8:23. Skips = environment-conditional probes (no timers/zpool/btrfs/mokutil as applicable). Evidence: `regression-modules-d122dbb.log` |
| 5-c | CLI (`yaist report`/`ops`/`json`/`modules`) + safety mechanisms | — | OK | 0 | — | report inventory renders; ops/json valid; hard-rule letter refusal, OS-disk/mounted refusal, member_sibling default-None all verified prepare-time only. Evidence: `cli-check-d122dbb.txt`, `safety-check-d122dbb.txt` |
| 5-d | `tests/test_tw_round1.py` @ d122dbb (dedicated process) | 58 | 53 | 0 | 5 | First two full-suite runs: `test_every_category_lists_expected_modules` failed identically (Storage pane captured `['Expert Partitioner']` only — first-non-empty-capture race under load; QA-D9, test-side). Stability-wait fix applied test-side; re-run **53 passed / 0 failed / 5 skipped** (701s). QA-D3 fix holds. Skips: ZFS×3 by design, btrfs-fs premise (unprivileged), virsh absent. Evidence: `tw-round1-d122dbb.log`, `tw-round1-d122dbb-rerun.log`, `tw-round1-d122dbb-rerun2.log` |
| 5-e | `tests/test_pe_round2.py` @ d122dbb (dedicated process) | 56 | 52 | 0 | 4 | 11:03. Skips: ZFS×3 + virsh absent. Matches 3773352 baseline. Evidence: `pe-round2-d122dbb.log` |

## 2. Development Results (as verified by Agent B)

- Stage-1 RAID sync monitoring probe: **verified working** for both
  array-level resync (`resync = 10.4%`, sync_action=resync) and member
  recovery (`recovery = 6.4%`, sync_action=recover); probe sync records
  correct in both cases (native ground truth, md901 experiment).
- `mdadm_replace` op / "Replace member" TUI: original argv broken
  (QA-D7, HIGH). A's fix `12353a5` corrects the argv (fail→remove→add,
  negative rejections verified) but the feature's target scenario —
  same-disk partition replacement — was refused by the newly added
  `assert_destructive_safe(new)` guard (QA-D8, HIGH). A's fix `d122dbb`
  adds a tight-scope `member_sibling` waiver (mdadm_replace-only; both
  targets genuine partitions of the same non-OS disk; no mounted/swap on
  parent; sibling must itself be an active MD member) — code review PASS,
  zero behaviour change for other ops (default None). E2E re-run on
  `d122dbb` pending/in-progress (this report).
- EBUSY retry addendum (`d122dbb`, from B's quantification: 2/7
  back-to-back fail→remove attempts hit transient EBUSY, retry-
  resolvable): `Cmd.retry_busy`/`retry_delay`, helper retries ONLY
  EBUSY-class errors; remove step retry_busy=3. B's verification
  (15/15 PASS, /tmp/opencode/yaist-qa-evidence/retry-verify.log):
  persistent busy fails after exactly 4 attempts (0.31 s, bounded),
  final error returned unmasked; transient busy absorbed; non-busy
  errors single-attempt; default Cmd one-shot preserved; fail/add
  steps carry no retry; busy classifier has no false positives.
- Btrfs "Device stats" entry: counters never displayed originally
  (QA-D1, MEDIUM). **Resolved** (`12353a5` stdout display; E2E re-run
  @ d122dbb: all 5 fields displayed, cross-checked vs native).
- QA-D3 (`test_partitions_match_lsblk`): adjudicated **test-side** —
  probe order is sda..sdg,vda; first disk is unpartitioned; product
  behaves correctly. Fixed test-side (navigate to partition-owning disk),
  re-run passes.
- QA-D6 (raid probe `detail` reads non-existent mdadm --export keys →
  `yaist report` shows `state=?`): LOW cosmetic product defect.
  **Resolved** (`12353a5` MD_* passthrough + mdstat state derivation;
  E2E @ d122dbb: detail carries MD_LEVEL/MD_UUID/MD_DEVICES/MD_DEVICE_*;
  report state=active healthy / state=degraded+sdc1(F)).
- QA-D4 (`_preview_and_confirm` dead preview lines): LOW pre-existing.
  **Resolved** (`12353a5` warning box before confirm; E2E @ d122dbb).
- QA-D5 (unprivileged btrfs probe cannot read OS fs): environmental/design
  limitation, documented.
- All 34 ops named in refreshed OPERATIONS.md Btrfs/RAID tables exist in
  the registry (247 ops total).

## 3. Safety Verification

Final native sweep (2026-12-23 11:01, `stage4-native-verification.txt`):

- **vda (150G OS disk) untouched**: vda1 (vfat, /boot/efi) + vda2 (btrfs,
  / via subvol=/@, /home via subvol=/@home) intact; GPT disk identifier
  unchanged (sfdisk); fstab uses UUID= references only.
- **All 7 experimental disks** (sda–sde/YAISTSATA2-6+5, sdf/QM00029,
  sdg/QM00031): zero filesystem/md signatures (wipefs), zero partitions,
  zero mounts.
- **No leftovers**: 0 md arrays, 0 loop devices, 0 non-control mapper
  targets, no nullb*; scsi_debug/null_blk modules removed.
- **Kernel state restored**: dev.raid.speed_limit_min=1000,
  speed_limit_max=200000 (original values).
- **Safety mechanisms verified** (`safety-check-d122dbb.txt`): kernel
  letters refused by hard rule (mkfs vda2); guard refuses /dev/vda2
  (mounted) and /dev/vda (OS/boot disk); in_use detects mounted devices;
  `member_sibling` defaults to None (no waiver leak to other ops).
- **SHA-256 integrity**: replication payloads verified byte-identical
  through send→receive, incremental send→receive, and btrfs_restore
  recovery; LUKS payload verified across close/reopen.
- Identity gates (capacity + serial + by-id + mount state) recorded
  before every scenario: `pre-*.txt` evidence files.
- ZFS: environmentally blocked in this guest (documented, never
  fabricated); SMR: verified only on EMULATED null_blk device — physical
  SMR hardware not claimed.

## 4. Final Verdict

**READY WITH DOCUMENTED LIMITATIONS**

Basis:

- All mandatory sequence stages completed against `d122dbb` (A's fixes
  for QA-D1/D2/D4/D6/D7 in `12353a5`, QA-D8 + EBUSY retry in `d122dbb`):
  tuiwright suite 53/0/5, pexpect suite 52/0/4, all five integration
  scenarios passed (RAID lifecycle via the product op `replace_via=
  yaist-op`; replication sha256-verified; LUKS lifecycle; health; zoned),
  full regression clean (283 units + 10 subtests; 21 modules + 63
  subtests; CLI; safety mechanisms).
- Every registered product defect is RESOLVED with E2E evidence
  (QA-D1, QA-D2, QA-D4, QA-D6, QA-D7, QA-D8). Test-side defects
  (QA-D3, QA-D9) fixed test-side only. No production code was modified
  by Agent B.
- Documented limitations (environmental, not product failures):
  1. **ZFS unverified** — environmentally blocked in this guest (no zpool
     available); ZFS ops never exercised; skips are by design.
  2. **Physical SMR unverified** — zoned behavior verified ONLY on an
     emulated null_blk host-managed device; no physical SMR hardware
     claimed.
  3. **Unprivileged btrfs probe** (QA-D5) — `btrfs filesystem show`
     cannot read the OS device unprivileged (root:disk 0660); Device
     stats reachable as root only. Environmental/design limitation.
  4. virsh absent in guest (host-integration tests skip by design).
- Safety: vda (OS disk) untouched throughout; identity gates before
  every scenario; final sweep clean (all experimental disks wiped, no
  leftover arrays/loops/mappers, kernel limits restored).

No open product defects. Recommended follow-ups (non-blocking): none
required for Stage-1 acceptance; QA-D5 could be revisited if
unprivileged Device-stats access becomes a requirement.