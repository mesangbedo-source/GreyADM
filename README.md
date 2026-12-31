<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/branding/GreyADM-Signature-Reverse.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/branding/GreyADM-Signature-Primary.svg">
    <img alt="GreyADM" src="assets/branding/GreyADM-Signature-Primary.svg" width="260">
  </picture>
</p>

<h1 align="center">GreyADM — Grey Administration Manager</h1>

<p align="center">
  <strong>Administration with less CLI.</strong>
</p>

<p align="center">
  <a href="https://github.com/profmoses/GreyADM/releases">Downloads</a> ·
  <a href="#installation">Installation</a> ·
  <a href="FEATURES.md">Features</a> ·
  <a href="ROADMAP.md">Roadmap</a> ·
  <a href="LICENSE">Apache 2.0</a>
</p>

## Introduction

GreyADM is an open-source, keyboard-driven Linux system administration control panel that brings existing Linux administration utilities together in a unified terminal interface.

It supports software management, storage administration, networking, system services, virtualisation, containers and hardware management. GreyADM also provides optional AI-assisted administration through configurable large language models.

Inspired by openSUSE's YaST and the administration utilities of MX Linux, GreyADM aims to simplify Linux administration while retaining the flexibility of native Linux tools.

## Demonstration

The following demonstration illustrates the GreyADM terminal interface and its system administration workflow.

![GreyADM demonstration](docs/screenshots/yaist-demonstration.gif)

## Key features

| Category | Capabilities |
|---|---|
| Software management | Package installation, updates, removal and dependency management |
| Storage administration | Partitioning, filesystems, mounting and disk usage |
| Advanced storage | ZFS, Btrfs and Linux software RAID |
| Zoned storage | Zoned block devices and applicable SMR drives |
| Disk monitoring | Storage health and performance analysis |
| User administration | Local users and groups |
| System services | Services and timers |
| Networking | Network configuration and administration |
| Virtualisation | Virtual machine management through libvirt and QEMU |
| Containers | Docker and Podman management |
| Hardware | Hardware inventory and system information |
| Boot management | Bootloader configuration and Secure Boot key enrolment |
| Recovery | Rescue scanning and integrity checks |
| Artificial intelligence | Optional AI-assisted administration and troubleshooting |

### Storage administration

![GreyADM storage administration](docs/screenshots/demonstration.gif)

GreyADM provides a central interface for managing conventional filesystems, advanced storage technologies and zoned storage devices.

Linux software RAID support includes RAID 0, RAID 1, RAID 5, RAID 6 and RAID 10 through `mdadm`. Administrators can create arrays, inspect their health, manage members and perform supported recovery and rebuild operations.

These RAID levels have been tested using Linux kernel software RAID arrays in isolated virtual environments. Btrfs RAID profiles and ZFS RAIDZ are managed separately.

### AI-assisted administration

![GreyADM artificial intelligence](docs/screenshots/yaist-artificial-intelligence.png)

GreyADM integrates configurable large language models into supported administration workflows, including software updates, kernel management and dependency resolution.

AI assistance is optional. Conventional administration remains available without a configured language model.

See the [feature matrix](FEATURES.md) for implemented functionality and the [roadmap](ROADMAP.md) for planned development.

## Supported distributions

GreyADM 1.0 provides native packages for the following Linux distributions.
Linux Mint is validated through the compatible Debian package rather than a
separate native build target.

| Distribution | Native package | Installation verified | AppImage launch verified |
|---|---|:---:|:---:|
| Debian 13 | DEB | Yes | Yes |
| Ubuntu 27.04 (development release) | DEB | Yes | Yes |
| Fedora 45 | RPM | Yes | Yes |
| openSUSE Leap 16.1 | RPM | Yes | Yes |
| openSUSE Tumbleweed (snapshot 20261224) | RPM | Yes | Yes |
| Linux Mint 27 | via Debian/Ubuntu DEB | Yes | Yes |

The packages share a common application source tree. GreyADM detects available system capabilities at runtime.

Installation and launch verification do not guarantee that every administration operation is available on every system. Functionality depends on the installed utilities, hardware, kernel and distribution configuration.

### Additional compatibility

Linux Mint 27 is a tested GreyADM environment. Installation and operation of GreyADM 1.0 (DEB package, architecture `all`) on Linux Mint 27 are confirmed by the project maintainer. Package installation, application launch, same-version upgrade and removal were additionally verified in a Linux Mint 27 virtual machine, as were the automated acceptance suites: unit, TUI, integration, storage administration and the RAID 0/1/5/6/10 acceptance tests.

Linux Mint is served through the compatible Debian/Ubuntu `.deb` package. It is not a separate native package build target, and GreyADM 1.0 has no dedicated OBS repository — 1.0 is distributed through GitHub Releases. Owner-confirmed installation and operation, automated acceptance testing in a Linux Mint virtual machine, AppImage compatibility and dedicated OBS repository availability are distinct matters and are not used interchangeably here.

## Downloads

Release packages for the current release are published on the [GreyADM releases](https://github.com/profmoses/GreyADM/releases) page:

| File | Distribution |
|---|---|
| `greyadm-1.0.1.tar.xz` | Source archive |
| `greyadm-1.0.1-debian13.deb` | Debian 13 (trixie) |
| `greyadm-1.0.1-ubuntu27.04.deb` | Ubuntu 27.04 (development) |
| `greyadm-1.0.1-fedora45.rpm` | Fedora 45 |
| `greyadm-1.0.1-opensuse-leap16.1.rpm` | openSUSE Leap 16.1 |
| `greyadm-1.0.1-opensuse-tumbleweed-20261224.rpm` | openSUSE Tumbleweed (snapshot 2026-12-24) |
| `GreyADM-1.0.1-x86_64.AppImage` | AppImage (x86-64) |

Each release also publishes `SHA256SUMS`, its detached signature `SHA256SUMS.asc` and the public signing certificate `GreyADM-public-key.asc`.

## Verify downloads

GreyADM release packages are covered by an OpenPGP-signed SHA-256 checksum manifest. The public signing certificate, the checksum manifest and its detached signature are published alongside every release; the verification procedure below applies to those files.

### Signing identity

**Moses Olabhele Esangbedo**

Primary OpenPGP fingerprint

```text
23BA CAB8 B04D CCF2 8351 7E89 5CCB 0F4D C680 C902
```

GreyADM 1.0.1 signing subkey fingerprint

```text
5161 0F00 7C63 5D0C 58E5 33FD 796B BB00 B5AE 4CAE
```

### 1. Inspect the public certificate

```bash
gpg --show-keys --with-subkey-fingerprint GreyADM-public-key.asc
```

Confirm the primary fingerprint through an independently trusted source before relying on the certificate.

### 2. Import the public certificate

```bash
gpg --import GreyADM-public-key.asc
```

### 3. Verify the checksum manifest

```bash
gpg --verify SHA256SUMS.asc SHA256SUMS
```

Confirm that GnuPG reports a good signature from the expected signing key.

### 4. Verify the downloaded package

Run the following command in the directory containing the downloaded package and the signed checksum manifest.

```bash
sha256sum --check --ignore-missing SHA256SUMS
```

Confirm that the exact package you intend to install is listed with an `OK` result.

Do not install a package if signature verification fails, the signing fingerprint is unexpected, the package is absent from the verified results or its checksum does not match.

## Installation

Download and verify the package for your distribution before installation.

### Debian 13

```bash
sudo apt install ./greyadm-1.0.1-debian13.deb
```

### Ubuntu 27.04

```bash
sudo apt install ./greyadm-1.0.1-ubuntu27.04.deb
```

### Fedora 45

```bash
sudo dnf install ./greyadm-1.0.1-fedora45.rpm
```

### openSUSE Leap 16.1

```bash
sudo zypper install ./greyadm-1.0.1-opensuse-leap16.1.rpm
```

### openSUSE Tumbleweed

```bash
sudo zypper install ./greyadm-1.0.1-opensuse-tumbleweed-20261224.rpm
```

### AppImage

Make the downloaded AppImage executable and launch it.

```bash
chmod +x GreyADM-1.0.1-x86_64.AppImage
./GreyADM-1.0.1-x86_64.AppImage
```

The AppImage requires an x86-64 Linux system with Python 3 and ncurses support. Direct execution requires FUSE.

Where FUSE is unavailable, extract and run the AppImage.

```bash
./GreyADM-1.0.1-x86_64.AppImage --appimage-extract
./squashfs-root/AppRun
```

GreyADM uses native administration utilities provided by the host operating system. Some features require additional system packages.

### Updates

Packages downloaded directly from GitHub do not configure an automatic GreyADM update repository. Download and verify subsequent releases before upgrading.

### openSUSE Build Service

Earlier GreyADM packages were distributed through the openSUSE Build Service.

- [OBS project](https://build.opensuse.org/project/show/home:woximoxi)
- [GreyADM package](https://build.opensuse.org/package/show/home:woximoxi/greyadm)
- [OBS distribution documentation](docs/OBS-DISTRIBUTION.md)

GitHub Releases is the official distribution channel for GreyADM 1.0.

## Usage

Launch the GreyADM control centre.

```bash
greyadm
```

### Command-line interface

| Command | Description |
|---|---|
| `greyadm` | Open the control centre |
| `greyadm partitioner` | Open the partitioning module |
| `greyadm modules` | List available modules |
| `greyadm report` | Display a system inventory report |
| `greyadm json` | Generate a machine-readable system snapshot |
| `greyadm tui` | Open the read-only terminal inventory viewer |
| `greyadm ops` | List supported privileged operations |

### Administrative privileges

Some administration operations require elevated privileges.

For a full administrative session, run:

```bash
sudo greyadm
```

GreyADM does not automatically install sudoers rules. Non-root execution of privileged operations requires appropriate administrator-authorised permissions.

## Security and safety

GreyADM provides access to system administration operations that can modify operating system configuration, storage devices and filesystems.

Its safeguards include:

- Validation of supported privileged operations and arguments.
- Operation previews and confirmation prompts.
- Additional confirmation for selected destructive operations.
- Audit logging with sensitive argument redaction.
- Administrator-controlled privilege elevation.

> [!WARNING]
> Partitioning, formatting, RAID configuration and filesystem destruction can permanently erase data. Maintain current backups and verify the identity of every target device before confirming an operation.

> [!CAUTION]
> Network configuration changes can interrupt remote administration sessions. Ensure that an alternative recovery method is available before modifying remote connectivity.

## Documentation

| Document | Description |
|---|---|
| [Features](FEATURES.md) | Implemented functionality |
| [Roadmap](ROADMAP.md) | Planned development |
| [Changelog](CHANGELOG.md) | Release history |
| [Branding guidelines](docs/BRANDING.md) | Official GreyADM visual identity |
| [OBS distribution](docs/OBS-DISTRIBUTION.md) | Historical repository installation and distribution |
| [Licensing and attribution](LICENSING.md) | Licensing information and attribution requirements |

## Project history

### Motivation

I began using openSUSE in 2011 and remained with the distribution for more than a decade, largely because of YaST and Snapper. These tools made Linux administration, maintenance and recovery remarkably convenient.

As the role of YaST changed, I began exploring other distributions. Timeshift, combined with Btrfs and grub-btrfs, provided a practical alternative to Snapper for my workflow. Finding an equally satisfactory alternative to YaST proved more difficult.

That experience motivated me to develop GreyADM, combining existing Linux administration utilities with a unified terminal interface and human-directed, AI-assisted software development.

## Philosophy

Linux already provides a rich collection of system administration utilities. Remembering the commands, arguments and dependencies associated with each utility can make routine administration unnecessarily difficult.

GreyADM brings these capabilities together through a consistent interface, allowing administrators to concentrate on the task they want to accomplish.

### Why Grey?

The name GreyADM draws inspiration from Grey Systems Theory, which addresses systems characterised by incomplete information.

Linux administration takes place in an evolving environment of changing hardware, software, dependencies and operational requirements. GreyADM embraces this uncertainty through continuous improvement, practical reliability and verification within the defined scope of each release.

### Vision

GreyADM aims to make Linux administration more accessible while preserving administrator control.

Its long-term direction includes conventional administration through **OK**, AI-assisted problem resolution through **AI OK**, and agentless remote administration through SSH.

See the [roadmap](ROADMAP.md) for the development status of planned capabilities.

GreyADM is an independent project inspired by YaST and the administration utilities of MX Linux. It is not affiliated with SUSE, openSUSE or MX Linux.

## Contributing

Bug reports, feature suggestions and contributions are welcome through [GitHub Issues](https://github.com/profmoses/GreyADM/issues) and pull requests.

When reporting a problem, please include the GreyADM version, Linux distribution, relevant system information and steps required to reproduce the issue.

Remove passwords, private keys, access tokens and other sensitive information from diagnostic output before sharing it.

## Author and Maintainer

**[Moses Olabhele Esangbedo](https://esangbedo.com)**

Associate Professor in Management Science and Engineering

Editor-in-Chief, [International Journal of Grey Systems](https://publish.thescienceinsight.com/index.php/ijgs/about/editorialTeam)

- Grey Systems Theory
- Decision Support Systems
- Multi-Criteria Decision-Making
- Agile and Digital Transformation

**Website:** [esangbedo.com](https://esangbedo.com)
**Email:** [moses@esangbedo.com](mailto:moses@esangbedo.com)

## Licence and attribution

Copyright © 2026 Moses Olabhele Esangbedo.

GreyADM is licensed under the [Apache License, Version 2.0](LICENSE).

You may use, modify and redistribute GreyADM, including for commercial purposes, subject to the terms of the licence.

When distributing derivative works, preserve the applicable copyright and attribution notices in accordance with the licence.

See [LICENSE](LICENSE), [NOTICE](NOTICE) and [Licensing and Attribution](LICENSING.md).

---

<p align="center">
  <strong>Administration with less CLI.</strong>
</p>
