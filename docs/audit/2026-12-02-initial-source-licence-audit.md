# YaST-to-Debian NCurses Port: Initial Source and Licence Audit

- **Audit date:** 2 December 2026
- **Scope:** Public upstream repositories and package/build metadata reviewed for a Debian-native, YaST-inspired NCurses storage administrator.
- **Status:** Initial source-level assessment, not a complete file-by-file Software Bill of Materials (SBOM) or legal opinion.

## Executive conclusion

The project is feasible. The strongest approach is to reuse the upstream NCurses widget toolkit (libyui), reuse or adapt the storage engine (libstorage-ng), and write a Debian-native application layer. Do not attempt to run the complete YaST module framework on Debian as the first milestone.

The storage module is especially relevant: upstream documents the Expert Partitioner as supporting disks, partitions, filesystems, LVM and MD RAID.

## 1. Repository and licence findings

| Repository/component | Upstream licence evidence | Assessment |
| --- | --- | --- |
| yast/yast-storage-ng | GitHub identifies GPL-2.0; current RPM spec says GPL-2.0-only OR GPL-3.0-only | Reusable under one of the offered licence alternatives, subject to file-level notices and dependency review |
| openSUSE/libstorage-ng | GitHub identifies GPL-2.0; RPM spec says GPL-2.0-only | Reusable, but a distributed derivative/combined work must comply with GPL-2.0-only |
| libyui/libyui | Repository contains GPL-3.0 and LGPL-3.0 licence texts; also includes an LGPL-2.1 text | Reuse is possible, but inspect the exact subproject and source-file headers before deciding the obligations |
| yast/yast-core | GitHub identifies GPL-2.0 | Reusable subject to GPL-2.0 and dependency review |

### Important licence cautions

1. Do not label all YaST repositories "GPL-2.0". They do not all have the same licence.
2. The yast2-storage-ng package metadata currently offers GPL-2.0-only OR GPL-3.0-only. Record which alternative is selected for copied/derived material and preserve notices.
3. libstorage-ng is marked GPL-2.0-only; do not assume it can be relicensed as GPL-3.0.
4. The libyui repository is multi-licence. Determine the licence of the actual libyui base, libyui-ncurses plugin, and any copied files individually. The presence of several COPYING files is not enough to assign one licence to every file.
5. Preserve copyright notices, licence texts and modification notices. For distributed binaries, satisfy the applicable source-code and corresponding-source obligations.
6. Avoid SUSE/openSUSE/YaST trademarks or presentation that implies endorsement. Open-source copyright permissions do not grant trademark rights.
7. This is an engineering-oriented preliminary audit, not legal advice. Before commercial distribution, obtain a file-level scan and legal review.

## 2. What can be reused

### A. libyui and libyui-ncurses

**Purpose:** native terminal UI widgets and the familiar YaST-style interaction model.

The upstream README says libyui provides Qt and NCurses frontends and can be used by independent projects. It also explains that YaST uses its own YCP bindings rather than the generic SWIG bindings.

**Recommendation:** Build a small independent C++ proof of concept using libyui's public API and NCurses plugin. Do not make the Debian application depend on the YaST YCP runtime.

### B. libstorage-ng

**Purpose:** storage discovery and device-graph model.

Upstream describes it as the successor to libstorage and a C++ storage-management library. Its build documentation lists dependencies including GCC/C++, Boost, json-c, libxml2, libtool, Doxygen, Graphviz, Python 3, Ruby, SWIG and test tooling.

The package specification also identifies runtime relationships with tools/libraries such as coreutils, device-mapper, lsscsi, parted, util-linux and udev; it suggests cryptsetup, LVM2, mdadm and multipath-tools.

**Recommendation:** First build libstorage-ng on Debian in an isolated development environment. Confirm whether the current source builds cleanly and which optional SUSE-specific assumptions need patches. Do not connect it to real destructive operations until its device discovery and read-only reporting are validated.

### C. yast-storage-ng

**Purpose:** reference implementation of the Expert Partitioner workflow and storage semantics.

The package spec shows direct YaST ecosystem dependencies, including:

- libstorage-ng-ruby
- yast2
- yast2-devtools
- yast2-ruby-bindings
- yast2-xml
- Ruby D-Bus and YaST rake tooling

This is the main portability obstacle. The storage module is not a standalone Debian application. It is Ruby code integrated into YaST's module framework and package environment.

**Recommendation:** Reuse selected storage algorithms, workflow concepts, tests and UI behaviour. Port or reimplement the YaST-specific integration layer against Debian services and the libstorage-ng API.

### D. yast-core

**Purpose:** YaST component system, agents and YCP language compatibility.

**Recommendation:** Do not port this for the first release. It adds a legacy runtime and distribution-specific integration that is unnecessary for an independent storage administrator.

## 3. Debian-native dependency mapping

| Required capability | Debian-side interface/tool | Initial approach |
| --- | --- | --- |
| Disk discovery | lsblk, udev, libudev, lsscsi | Read-only discovery first |
| Partition tables | libparted / parted, sfdisk | Prefer library/API where practical |
| MD RAID | mdadm, /proc/mdstat, sysfs | Query first; guarded mutations later |
| LVM | LVM2 command tools and device-mapper | Query first; guarded mutations later |
| LUKS | cryptsetup | Read metadata first |
| Btrfs | btrfs-progs | Query subvolumes, devices and usage |
| ZFS | OpenZFS CLI and libzfs where appropriate | Optional backend; do not assume installed |
| Mounts | findmnt, mount, /etc/fstab | Generate preview and validate |
| Device events | udev / D-Bus | Refresh device graph |
| Privilege separation | Polkit or a narrow privileged helper | No arbitrary LLM root shell |
| Terminal interface | libyui NCurses | Independent application |

## 4. Recommended architecture

1. **NCurses UI:** libyui where Debian packaging and build tests succeed. Keep the application independent of YCP.
2. **Application/domain layer:** our own storage workflow and validation code.
3. **Storage adapter:** initially read-only adapter over libstorage-ng; fallback to Debian-native discovery if the library cannot be built or maintained reliably.
4. **Operation planner:** converts user choices into a typed plan with explicit target devices, preconditions and expected effects.
5. **Privileged executor:** small allow-listed helper; no arbitrary shell command execution from the UI or LLM.
6. **Audit and recovery:** log plans, approvals, commands/API calls, exit codes and post-operation state.
7. **AI integration (later):** AI may explain state and draft a typed plan; deterministic validation and explicit human approval remain mandatory.

## 5. Build and porting risks

| Risk | Severity | Mitigation |
| --- | --- | --- |
| YaST module depends on YCP/YaST Ruby bindings | High | Do not port the whole runtime; extract storage logic and write Debian adapter |
| libstorage-ng build differences on Debian | Medium-high | Build in clean Debian VM/container; document patches and package versions |
| libyui subproject licensing varies | Medium | Audit exact source files and subproject licence metadata |
| SUSE-specific package/service assumptions | Medium-high | Search source for zypp, YaST agents, SUSE paths, system roles and installer hooks |
| Destructive storage operations | Critical | Read-only MVP, plan/confirm/execute/verify, device identity checks, test VMs |
| ZFS is not universally installed in Debian | Medium | Optional backend and capability detection |
| RAID metadata edge cases | High | Test degraded arrays, stale superblocks, reshape, recovery and mixed device sizes in disposable VMs |

## 6. Recommended project decision

Proceed with a hybrid port.

- Reuse libyui NCurses if it builds cleanly on Debian and the chosen subproject licence is acceptable.
- Reuse libstorage-ng if a Debian build and runtime test succeeds.
- Use yast-storage-ng as the authoritative reference for storage workflows, labels, state transitions and edge cases.
- Do not port yast-core or YCP for the initial application.
- Implement Debian-specific integration for APT, systemd, udev, mdadm, LVM, cryptsetup, Btrfs, ZFS and /etc/fstab.

### First milestone

Build a read-only ncurses prototype that:

- Lists physical disks and stable identifiers (WWN/serial/by-id).
- Displays partition tables and filesystems.
- Shows MD RAID arrays and member state.
- Shows LVM, LUKS, Btrfs and ZFS where available.
- Displays mount points and free space.
- Makes no changes to disks.

Only after the read-only inventory is accurate should the project implement create/modify/delete operations.

## 7. Primary upstream references

- YaST Storage NG: https://github.com/yast/yast-storage-ng
- YaST Storage NG package spec: https://github.com/yast/yast-storage-ng/blob/master/package/yast2-storage-ng.spec
- YaST Storage NG feature status: https://github.com/yast/yast-storage-ng/blob/master/doc/status.md
- libstorage-ng: https://github.com/openSUSE/libstorage-ng
- libstorage-ng package spec: https://github.com/openSUSE/libstorage-ng/blob/master/libstorage-ng.spec.in
- libyui: https://github.com/libyui/libyui
- libyui NCurses subproject: https://github.com/libyui/libyui/tree/master/libyui-ncurses
- YaST core: https://github.com/yast/yast-core

## 8. Audit boundary

This report checks the upstream repository metadata, visible package specifications and project documentation. It does not yet establish:

- a complete SPDX/CycloneDX SBOM;
- the licence of every source file, vendored file or generated file;
- a complete transitive dependency licence graph;
- a successful Debian build;
- ABI compatibility or production readiness;
- a legal opinion on a particular distribution model.

A full release audit should clone pinned commit hashes, run ScanCode or REUSE tooling, inspect all vendored/generated content, generate an SBOM, and build/test in a clean Debian environment.
