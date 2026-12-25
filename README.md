# GreyADM

**Grey Administration Manager**

*Administration with less CLI.*

Repository: <https://github.com/mesangbedo-source/GreyADM>

## Introduction

GreyADM is an open-source Linux system administration control panel developed
using agentic AI-assisted software engineering. Inspired by YaST and the
practical administration utilities of MX Linux, it integrates existing Linux
command-line tools into a unified, keyboard-driven terminal interface for
conventional and AI-assisted system administration.

Two distinct roles of artificial intelligence are involved, and they should
not be confused:

- **AI in development** — GreyADM is built through human-directed, agentic
  AI-assisted software engineering (see
  [Development and Quality Assurance](#development-and-quality-assurance)).
- **AI in administration** — GreyADM optionally integrates configurable
  large language models into administration workflows; this is a
  user-configured application feature, not part of how the software was
  built.

GreyADM combines modern Linux storage administration, including dedicated
zoned/SMR storage management, with AI-assisted system administration through
configurable large language models.

## Demonstration

![GreyADM demonstration](docs/screenshots/yaist-demonstration.gif)

## Key features

![GreyADM — Storage Management](docs/screenshots/yaist-storage.png)

**Modern Storage Administration**

GreyADM extends traditional Linux storage administration with dedicated
support for zoned storage devices, including applicable Shingled Magnetic
Recording (SMR) drives, alongside ZFS, Btrfs, partitioning, disk health
monitoring and storage performance analysis.

![GreyADM — Artificial Intelligence](docs/screenshots/yaist-artificial-intelligence.png)

**AI-Assisted System Administration**

GreyADM integrates configurable large language models into Linux system
administration workflows, including software updates, kernel management and
dependency resolution.

**Administration modules** — software management, storage (partitioning,
Btrfs, ZFS, zoned/SMR, health, performance), users and groups, services and
timers, network configuration, hardware inventory, bootloader management,
MOK/secure-boot enrollment, disk usage, application/VM management (libvirt
QEMU, Docker, Podman), system information, rescue scanning and integrity
checks.

Functionality status is tracked honestly: the implemented feature matrix is
maintained in [FEATURES.md](FEATURES.md), and planned functionality (for
example GPU/PCIe passthrough modules and additional UI workflows) is listed
in [ROADMAP.md](ROADMAP.md) and explicitly marked as not yet implemented.

## Installation

**Recommended: native packages from the openSUSE Build Service (OBS).**
Repository-based installation lets your native package manager install
GreyADM and deliver subsequent updates automatically:

- OBS project: <https://build.opensuse.org/project/show/home:woximoxi>
- OBS package: <https://build.opensuse.org/package/show/home:woximoxi/greyadm>
- Downloads: <https://software.opensuse.org/download.html?project=home%3Awoximoxi&package=greyadm>

[docs/OBS-DISTRIBUTION.md](docs/OBS-DISTRIBUTION.md) is the authoritative
source for repository setup, updates and uninstallation on every published
target. The verified openSUSE Leap 16.1 procedure:

```sh
sudo curl -fsSL -o /etc/zypp/repos.d/greyadm-obs.repo \
  https://download.opensuse.org/repositories/home:/woximoxi/16.1/home:woximoxi.repo
sudo zypper --gpg-auto-import-keys refresh home_woximoxi
sudo zypper install greyadm
```

Launch with `sudo greyadm` (administration tasks require root).

**Standalone GitHub release artifacts** are static snapshots of the same
version. They install manually and are not tracked by a repository, so
updates are manual:

**Debian** (package `greyadm_0.4.5_all.deb`):

```sh
sudo apt install ./greyadm_0.4.5_all.deb
# or: sudo dpkg -i greyadm_0.4.5_all.deb && sudo apt-get -f install
```

**Fedora** (package `greyadm-0.4.5-1.fc45.noarch.rpm`):

```sh
sudo dnf install ./greyadm-0.4.5-1.fc45.noarch.rpm
```

**openSUSE** (package `greyadm-0.4.5-1.noarch.rpm`):

```sh
sudo zypper install ./greyadm-0.4.5-1.noarch.rpm
```

**AppImage** (`GreyADM-0.4.5-x86_64.AppImage`):

```sh
chmod +x GreyADM-0.4.5-x86_64.AppImage
./GreyADM-0.4.5-x86_64.AppImage          # run (needs FUSE)
./GreyADM-0.4.5-x86_64.AppImage --appimage-extract   # or extract & run squashfs-root/AppRun
```

AppImage prerequisites and limitations: an x86_64 Linux host with python3
and ncurses support; direct execution needs FUSE (or use `--appimage-extract`
to run without it). System administration utilities (lscpu, virsh, docker,
sudo, interactive monitors) are not bundled — the host's native tools are
used. Privileged operations use the host's sudo mechanism (the Debian package
installs a narrow sudoers rule; on other systems run GreyADM with sudo). The
AppImage is not validated on every x86_64 distribution; the verified test
environments are listed in the v0.4.5 release notes.

## Supported distributions and validation status

Validated as of the OBS commissioning (2026-12-25); no newer validation
evidence exists.

| Distribution | OBS build | OBS published | Native installation verified |
|---|---|---|---|
| openSUSE Leap 16.1 | Passed | Yes | Yes |
| openSUSE Tumbleweed | Passed | Yes | Pending |
| Fedora 45 | Passed | Yes | Yes |
| Debian 13 | Passed | Yes | Yes |
| Ubuntu 24.04 LTS | Passed | Yes | Pending |
| Linux Mint | Not a separate build target | Compatible package base only | Pending |

Validation levels, kept distinct:

1. **Compilation** — the package builds successfully on OBS.
2. **Publication** — the built package is downloadable from the public OBS
   repository.
3. **Native installation verification** — the package-manager install and
   uninstall cycle was exercised on a matching test system.
4. **Smoke testing** — a read-only application check (`greyadm modules`)
   after installation.
5. **Full functional testing** — the application QA suites (module, TUI and
   storage end-to-end runs), performed on the approved release artifacts in
   dedicated KVM environments. Levels 1–4 were verified on openSUSE Leap
   16.1, Fedora 45 and Debian 13; Tumbleweed and Ubuntu 24.04 reached
   levels 1–2 (build and publication).

A successful OBS build is not proof of complete runtime compatibility.
Linux Mint is served through the Ubuntu/Debian-based `.deb` package only; no
native Mint validation is claimed.

## Usage

```sh
greyadm                 # open the NCurses control centre (GreyADM Control Centre)
greyadm <module>        # open one module directly (e.g. greyadm partitioner)
greyadm report          # read-only inventory to stdout
greyadm json            # machine-readable snapshot
greyadm tui             # read-only ncurses inventory viewer
greyadm ops             # list allow-listed privileged operations
greyadm modules         # list available modules
```

Privileged operations run as your user through a validated helper. The
Debian package installs a narrow sudoers rule for the validated helper and
the iotop monitor (no broad NOPASSWD); on RPM-based systems and manual
installs, run privileged commands with sudo (`sudo greyadm …`) or install
the rule with `python3 /usr/lib/greyadm/greyadm/core/helper.py
--install-sudo` (as root). Every privileged operation is previewed,
explicitly confirmed and audit-logged.

## Safety principles

GreyADM supports potentially destructive storage operations and makes no
promise of absolute data safety. The following principles govern it:

- Never perform destructive operations without explicit administrator
  authorization.
- Preview privileged operations before execution.
- Preserve network connectivity during remote administration unless the
  administrator explicitly authorizes a change.
- Restrict privileged execution to validated operations.
- Maintain audit records of privileged actions.
- Keep the administrator in control of critical system decisions.

Implemented safeguards (verified in code and test evidence):

- Every privileged operation runs through an allow-listed, shell-free
  command pipeline, and the helper re-validates all arguments before
  execution.
- Operations are previewed before execution; destructive ones are flagged
  irreversible and require explicit confirmation (ZFS pool/dataset
  destruction additionally requires name confirmation); rollback hints are
  shown where available.
- Privileged activity is audit-logged with redacted arguments
  (`/var/log/greyadm.log`).
- Privileged execution is restricted to the validated operation pipeline;
  the narrow sudoers rule installed by the Debian package covers the
  validated helper and the iotop monitor (no broad NOPASSWD); secrets are
  passed via stdin or temporary 0600 files and are never logged.

Design principle (not an enforced mechanism): network-affecting operations on
remote hosts go through the same allow-listed, confirmed flow, but GreyADM
does not currently detect or block changes that could drop the
administrator's own remote session.

**Storage warning:** partitioning, formatting, RAID and filesystem operations
can destroy data irreversibly. Use them only on the intended devices, verify
device identity before confirming, and exercise destructive workflows in
disposable environments first.

## Development and Quality Assurance

GreyADM is developed through human-directed, agentic AI-assisted software
engineering. Development and independent quality assurance responsibilities
are separated through a multi-agent workflow.

Release validation includes automated testing, distribution-specific
virtual-machine testing, packaging verification, source provenance checks and
independent acceptance reviews. Destructive storage tests are restricted to
designated test environments.

GitHub serves as the authoritative source repository, while the openSUSE
Build Service provides package building, signing and distribution.

Responsibilities:

- **Human project maintainer** — direction, decisions, approvals, and
  acceptance of releases and documentation.
- **Agent A (development)** — software development, packaging and build
  commissioning.
- **Agent B (quality assurance)** — independent testing, verification and
  acceptance review, separate from development.

The OBS build and publication infrastructure is operational. Automatic
GitHub-release-triggered OBS builds (CI/CD integration) have not been
configured; OBS package updates are submitted by the maintainer.

## Migration from YaIST

Upgrading from the `yaist` package replaces it (`yaist` << 0.4.5 is
broken/replaced by `greyadm` on DEB; obsoleted on RPM). User configuration
(`~/.config/yaist`, `~/.local/state/yaist`) is migrated to
`~/.config/greyadm` / `~/.local/state/greyadm` automatically by the package
scripts. The migration never overwrites an existing greyadm configuration;
if both are present, greyadm wins and the older data is left intact (not
deleted). The old `yaist` executable is not kept.

## Motivation

I started using openSUSE in 2011 and remained loyal to the distribution for
more than a decade, primarily because of two outstanding tools: YaST and
Snapper. These tools made Linux system administration, maintenance and
recovery remarkably convenient.

However, the decision to move away from YaST left me deeply disappointed and
pushed me to start distribution hopping again. During this journey, I
discovered that Timeshift, combined with Btrfs and grub-btrfs, provided an
excellent alternative to Snapper for my workflow. Unfortunately, I could not
find an equally satisfactory replacement for YaST.

Rather than continue searching, I decided to develop my own alternative,
combining human-directed software engineering with agentic artificial
intelligence. This decision gave birth to the project now known as GreyADM.

## Philosophy and Vision

Linux already has an abundance of powerful command-line utilities. The
challenge is often not the absence of functionality but the difficulty of
remembering how to access and use it.

GreyADM is built on a simple philosophy: do not reinvent the wheel. Instead,
make mature Linux administration tools accessible through a centralized
control panel, reuse existing open-source solutions where appropriate, and
introduce artificial intelligence where it provides genuine practical value.

### Why Grey?

The name GreyADM is inspired by Grey Systems Theory, in which grey
represents incomplete information rather than a visual colour.

Software systems exist within continuously evolving environments.
Technologies change, knowledge expands, user requirements develop, and new
operational challenges emerge. Consequently, no software application can
reasonably claim absolute completeness or anticipate every possible future
requirement.

GreyADM embraces this reality through continuous improvement, practical
reliability and verified functionality within the defined scope of each
release.

Recognizing incompleteness does not mean accepting defects, poor engineering
or unreliable software. A release should satisfy its declared requirements,
even when the broader vision remains open to further development.

The Grey philosophy therefore distinguishes between being complete within a
defined scope and being absolutely complete in an evolving world.

GreyADM aims to support both conventional system administration and
AI-assisted problem resolution. With **OK**, users can perform conventional
administration operations. With **AI OK**, a configured large language model
can investigate errors, resolve dependencies, adapt its execution strategy
and verify whether the requested objective has been achieved.

The project also aims to support agentless remote administration through SSH,
allowing users to manage multiple Linux machines from a single terminal.

GreyADM aims to preserve the convenience of centralized Linux system
administration while extending it into the era of artificial intelligence.

It is not an official continuation of YaST, nor is it affiliated with SUSE,
openSUSE or MX Linux. It is an independent project inspired by their
contributions to the Linux ecosystem and motivated by the practical problems
encountered during my own Linux journey.

## Maintainer

**Dr. Moses Olabhele Esangbedo**

Applied AI Researcher, AI-Assisted Software Developer and Open-Source
Maintainer.

Email: <moses@esangbedo.com>

Development interests include agentic artificial intelligence, Linux system
administration, software engineering and engineering management.

## License and contribution

GreyADM does not currently ship a LICENSE file; packaging metadata records
the deliberate placeholder `LicenseRef-Project-License-Undeclared` (no
license is claimed on the project's behalf). Licensing decisions are pending
with the maintainer. Bug reports and feature suggestions are welcome via
GitHub issues.

## Rebranding notice

GreyADM was formerly known as YaIST. The project was renamed in version
0.4.5 to establish a distinct identity and avoid confusion with another
independently developed project.

GreyADM continues the same codebase, maintainership and development history.
Existing YaIST configurations are migrated during supported package upgrades
(see [Migration from YaIST](#migration-from-yaist)).

---

**Inspired by YaST. Built upon existing Linux tools. Reimagined for the AI era.**
