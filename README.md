# GreyADM
**Grey Administration Manager**
*Administration with less CLI.*

Repository: <https://github.com/mesangbedo-source/GreyADM>

## Rebranding notice

GreyADM was formerly known as **YaIST**. The project has been renamed to
distinguish it from an earlier, independently developed project using the
same name. We thank that project for its work and wish it continued
success. This is a name change only in spirit of clarity — no legal claims
are made or implied by either side.

**Continuity:** GreyADM *is* the YaIST project — the same codebase, the
same maintainer and the same development line, continuing from version
0.4.4. With 0.4.5 the package, executable and configuration names change
from `yaist` to `greyadm`; existing user configuration is migrated
automatically on upgrade (see [Migration](#migration-from-yaist)).

## Introduction

**GreyADM** is an open-source, AI-assisted Linux system administration
control panel inspired by YaST and the practical system administration
utilities of MX Linux. It brings existing Linux command-line tools
together within a unified, keyboard-driven ncurses interface, making
local and remote system administration more accessible without requiring
users to memorize numerous commands, arguments and configuration
procedures.

![GreyADM demonstration](docs/screenshots/yaist-demonstration.gif)

GreyADM combines modern Linux storage administration, including dedicated
zoned/SMR storage management, with AI-assisted system administration
through configurable large language models.

![GreyADM — Storage Management](docs/screenshots/yaist-storage.png)

**Modern Storage Administration**

GreyADM extends traditional Linux storage administration with dedicated
support for zoned storage devices, including applicable Shingled
Magnetic Recording (SMR) drives, alongside ZFS, Btrfs, partitioning,
disk health monitoring and storage performance analysis.

![GreyADM — Artificial Intelligence](docs/screenshots/yaist-artificial-intelligence.png)

**AI-Assisted System Administration**

GreyADM integrates configurable large language models into Linux system
administration workflows, including software updates, kernel management
and dependency resolution.

## Installation

Tested on Debian, Fedora and openSUSE (these are the only distributions
with verified evidence; no other distribution is claimed).

Native package-manager installation and automatic updates (openSUSE
Leap/Tumbleweed, Fedora 45, Debian 13, Ubuntu 24.04) are published on the
openSUSE Build Service — see [docs/OBS-DISTRIBUTION.md](docs/OBS-DISTRIBUTION.md)
for verified repository setup, update/uninstall instructions and known
limitations. The instructions below cover the static GitHub release
artifacts.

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

**AppImage** (`GreyADM-0.4.5-x86_64.AppImage`, any x86_64 Linux with
python3 + curses):

```sh
chmod +x GreyADM-0.4.5-x86_64.AppImage
./GreyADM-0.4.5-x86_64.AppImage          # run (needs FUSE)
./GreyADM-0.4.5-x86_64.AppImage --appimage-extract   # or extract & run squashfs-root/AppRun
```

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

Privileged operations run as your user through a validated helper; the
Debian/Fedora/openSUSE packages install a narrow sudoers rule for the
helper only (no broad NOPASSWD). For manual or source installations,
install the rule with `python3 /usr/lib/greyadm/greyadm/core/helper.py
--install-sudo` (as root) or run `sudo greyadm …` for privileged
commands. Every privileged operation is previewed, explicitly confirmed
and audit-logged.

## Migration from YaIST

Upgrading from the `yaist` package replaces it (`yaist` << 0.4.5 is
broken/replaced by `greyadm` on DEB; obsoleted on RPM). User
configuration (`~/.config/yaist`, `~/.local/state/yaist`) is migrated to
`~/.config/greyadm` / `~/.local/state/greyadm` automatically by the
package scripts. The migration never overwrites an existing greyadm
configuration; if both are present, greyadm wins and the older data is
left intact (not deleted). The old `yaist` executable is not kept.

## Motivation

I started using openSUSE in 2011 and remained loyal to the distribution
for more than a decade, primarily because of two outstanding tools: YaST
and Snapper. These tools made Linux system administration, maintenance
and recovery remarkably convenient.

However, the decision to move away from YaST left me deeply disappointed
and pushed me to start distribution hopping again. During this journey,
I discovered that Timeshift, combined with Btrfs and grub-btrfs, provided
an excellent alternative to Snapper for my workflow. Unfortunately, I
could not find an equally satisfactory replacement for YaST.

Rather than continue searching, I decided to build my own through vibe
coding. This decision gave birth to the project now known as GreyADM.

## Philosophy

Linux already has an abundance of powerful command-line utilities. The
challenge is often not the absence of functionality but the difficulty of
remembering how to access and use it.

GreyADM is built on a simple philosophy: do not reinvent the wheel.
Instead, make mature Linux administration tools accessible through a
centralized control panel, reuse existing open-source solutions where
appropriate, and introduce artificial intelligence where it provides
genuine practical value.

GreyADM aims to support both conventional system administration and
AI-assisted problem resolution. With **OK**, users can perform
conventional administration operations. With **AI OK**, a configured
large language model can investigate errors, resolve dependencies, adapt
its execution strategy and verify whether the requested objective has
been achieved.

The project also aims to support agentless remote administration through
SSH, allowing users to manage multiple Linux machines from a single
terminal.

## Safety Principles

AI-assisted administration must respect two fundamental boundaries:

- Never destroy user data.
- Never modify the communication infrastructure upon which remote
  administration and AI connectivity depend.

The administrator must remain in control of critical system operations.

## Vision

GreyADM aims to preserve the convenience of centralized Linux system
administration while extending it into the era of artificial intelligence.

It is not an official continuation of YaST, nor is it affiliated with
SUSE, openSUSE or MX Linux. It is an independent project inspired by
their contributions to the Linux ecosystem and motivated by the practical
problems encountered during my own Linux journey.

**Inspired by YaST. Built upon existing Linux tools. Reimagined for the AI era.**
