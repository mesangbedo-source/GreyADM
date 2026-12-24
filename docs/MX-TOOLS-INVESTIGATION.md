# MX Linux / antiX tools investigation & adoption (0.3.0)

Date: 2026-12-18. Cloned (depth 1) into ref/mxlinux/ — investigation only;
no MX repositories or packages were installed on this system.

## Repository inventory

| Repository | URL | HEAD | Language | License | Size |
|---|---|---|---|---|---|
| apt-mx | https://github.com/MX-Linux/apt-mx | 226ef5add329 | Shell | GPL-3.0 | 481K |
| checkaptgpg | https://github.com/MX-Linux/checkaptgpg | 9174723d4d3b | Shell | (none) | 707K |
| chroot-rescue-mx | https://github.com/MX-Linux/chroot-rescue-mx | a144cd1242d5 | Shell | GPL-3.0 | 1.5M |
| deb-installer | https://github.com/MX-Linux/deb-installer | 16577868505f | C++ | GPL-3.0 | 1.6M |
| disk-manager | https://github.com/MX-Linux/disk-manager | 61b8fae1ec9b | Python | NOASSERTION | 1.3M |
| job-scheduler | https://github.com/MX-Linux/job-scheduler | 9019785eb2fd | C++ | GPL-3.0 | 2.8M |
| live-usb-maker | https://github.com/antiX-Linux/live-usb-maker | 60c4f256bad1 | Shell | GPL-2.0+ | 459K |
| live-usb-maker-cli | https://github.com/MX-Linux/live-usb-maker-cli | f33d5bd9460d | Shell | GPL-3.0 | 584K |
| mx-bashrc-config | https://github.com/MX-Linux/mx-bashrc-config | 5a1922cd20a4 | C++ | GPL-3.0 | 1.4M |
| mx-boot-options | https://github.com/MX-Linux/mx-boot-options | 5025f347c46f | C++ | GPL-3.0 | 2.6M |
| mx-bootrepair | https://github.com/MX-Linux/mx-bootrepair | 9089378d779e | C++ | GPL-3.0 | 7.8M |
| mx-cleanup | https://github.com/MX-Linux/mx-cleanup | c15007e73681 | C++ | GPL-3.0 | 3.9M |
| mx-codecs | https://github.com/MX-Linux/mx-codecs | 612b812acdb1 | C++ | GPL-3.0 | 1.6M |
| mx-datetime | https://github.com/MX-Linux/mx-datetime | 63ebcd26f035 | C++ | Apache-2.0 | 2.0M |
| mx-findshares | https://github.com/MX-Linux/mx-findshares | 0d318dd4dc19 | C | NOASSERTION | 1.1M |
| mx-live-usb-maker | https://github.com/MX-Linux/mx-live-usb-maker | b1dd7dde2c4c | C++ | GPL-3.0 | 2.2M |
| mx-packageinstaller | https://github.com/MX-Linux/mx-packageinstaller | 29857a2f5560 | C++ | GPL-3.0 | 5.3M |
| mx-packageinstaller-pkglist | https://github.com/MX-Linux/mx-packageinstaller-pkglist | 77dd867b9e24 | Raku | GPL-3.0 | 3.9M |
| mx-repo-manager | https://github.com/MX-Linux/mx-repo-manager | 9f8e16ce268a | C++ | GPL-3.0 | 2.1M |
| mx-samba-config | https://github.com/MX-Linux/mx-samba-config | a8b6f8de9788 | C++ | LGPL-3.0 | 2.0M |
| mx-select-sound | https://github.com/MX-Linux/mx-select-sound | 81d013e87990 | Shell | GPL-3.0 | 1.9M |
| mx-service-manager | https://github.com/MX-Linux/mx-service-manager | 4e2aaf6a915a | C++ | GPL-3.0 | 2.0M |
| mx-snapshot | https://github.com/MX-Linux/mx-snapshot | 70924336a470 | C++ | GPL-3.0 | 4.2M |
| mx-system | https://github.com/MX-Linux/mx-system | f7021564035e | Shell | GPL-3.0 | 726K |
| mx-timeset | https://github.com/MX-Linux/mx-timeset | 256a133b27a4 | Python | GPL-3.0 | 1.4M |
| mx-tools | https://github.com/MX-Linux/mx-tools | 396ba3c1b9fe | C++ | GPL-3.0 | 2.2M |
| mx-tweak | https://github.com/MX-Linux/mx-tweak | 5fa3b0303702 | C++ | GPL-3.0 | 4.3M |
| mx-updater | https://github.com/MX-Linux/mx-updater | 53e36ba72ef6 | Python | GPL-3.0 | 2.1M |
| mx-user | https://github.com/MX-Linux/mx-user | 8a1a330ee1e9 | C++ | Apache-2.0 | 2.7M |
| partition-info | https://github.com/MX-Linux/partition-info | 40f3f3aec3a0 | Shell | GPL-3.0 | 476K |
| pipewire-setup-mx | https://github.com/MX-Linux/pipewire-setup-mx | f4867644d15f | Shell | GPL-3.0 | 429K |
| quick-system-info-gui | https://github.com/MX-Linux/quick-system-info-gui | 1fcc18fd9947 | C++ | GPL-3.0 | 2.3M |
| system-antix | https://github.com/antiX-Linux/system-antix | 41bba780f1c8 | Shell | GPL-3.0 | 605K |
| user-installed-packages | https://github.com/MX-Linux/user-installed-packages | 26e5556066ce | Shell | GPL-3.0 | 13M |
| user-management-antix | https://github.com/antiX-Linux/user-management-antix | 0fb773747c18 | Shell | GPL-3.0 | 736K |
| verify-iso-sig | https://github.com/MX-Linux/verify-iso-sig | 327c2d8c707f | Shell | GPL-3.0 | 1.9M |

## Source adoption matrix

| MX Tool | Repo | License | Reusable components | Required adaptations | Portability blockers | Adoption decision |
|---|---|---|---|---|---|---|
| Quick System Info | quick-system-info-gui | GPL-3.0 | inxi-based report approach; journalctl error tail | original Python/ncurses impl; inxi fallback chain | none | Adopt idea — implemented (sysinfo module) |
| User Installed Packages | user-installed-packages | GPL-3.0 | apt-mark showmanual export; dpkg-query formatting | profile export/import via existing apt ops | none | Adopt idea + reuse CLI backend (software package profile) |
| MX Package Installer | mx-packageinstaller(+pkglist) | GPL-3.0 | category data; apt/flatpak backends | none | Qt GUI | Already implemented (software module + ops) |
| MX Updater | mx-updater | GPL-3.0 | apt update detection flow | none | GUI | Already implemented (ai_updates, apt ops) |
| DEB Installer | deb-installer | GPL-3.0 | dpkg -i flow | none | Qt | Already implemented (dpkg_install_local op) |
| MX Repo Manager | mx-repo-manager | GPL-3.0 | sources.list management | none | Qt | Already implemented (software repositories) |
| Check APT GPG | checkaptgpg | no license file | gpgv InRelease verification approach | read-only repo signature check | no license -> no code copying | Adopt idea (integrity module) |
| MX Snapshot | mx-snapshot | GPL-3.0 | snapshot workflow design | btrfs/zfs snapshot ops exist | ISO creation needs write target | Partial: snapshot ops exist; ISO documented untested |
| MX Boot Repair | mx-bootrepair | GPL-3.0 | repair command sequences (chroot+grub-install) | diagnostics-first gating | risky privileged ops | Adopt idea for bootloader diagnostics (documented) |
| MX Boot Options | mx-boot-options | GPL-3.0 | GRUB option management | none | - | Already implemented (bootloader ops); documented |
| Chroot Rescue Scan | chroot-rescue-mx | GPL-3.0 | read-only Linux-install detection | findmnt parsing; no chroot | chroot out of scope | Adopt idea (rescuescan module, read-only) |
| MX Job Scheduler | job-scheduler | GPL-3.0 | cron management | none | Qt | Already implemented (cron_job_write/remove ops) |
| MX Service Manager | mx-service-manager | GPL-3.0 | systemctl operations | none | Qt | Already implemented (services module + systemd ops) |
| MX NVIDIA Driver Installer | mx-system (dkms scripts) | GPL-3.0 | DKMS key handling concepts | none | DKMS signing complexity | Partial: hardware module + apt/dkms; standalone installer not adopted |
| MX AMD/ATI Driver | (no standalone repo) | - | - | none | - | Documented |
| MX Samba Config | mx-samba-config | LGPL-3.0 | smbd config flow | none | Qt | Partial (network samba check); documented |
| MX Find Shares | mx-findshares | NOASSERTION (unclear) | smbclient scan commands | read-only scan concept | unclear license -> no code copying | Adopt idea only (documented) |
| ISO Signature Verifier | verify-iso-sig | GPL-3.0 | gpg verify flow | hash+signature verification | none | Adopt idea (integrity module) |
| MX User Manager | mx-user | Apache-2.0 | useradd/groupadd flows | none | Qt | Already implemented (users module + ops) |
| Bash Config | mx-bashrc-config | GPL-3.0 | .bashrc alias editing | none | low value for GreyADM | Documented (not adopted) |
| MX Tweak | mx-tweak | GPL-3.0 | desktop settings | none | desktop-specific | N/A (documented) |
| MX Disk Manager | disk-manager / partition-info | NOASSERTION / GPL-3.0 | lsblk-based read-only info | none | - | Already implemented (storage probes); partition-info validates approach |
| MX Cleanup | mx-cleanup | GPL-3.0 | read-only usage analysis | du scan, no deletion | deletion restricted | Adopt idea (diskusage module, read-only) |
| MX Codecs | mx-codecs | GPL-3.0 | codec package sets | distro-aware package names | name differences Mint/Debian | Adopt idea (software codecs via apt op) |
| MX Select Sound | mx-select-sound | GPL-3.0 | pactl default-sink selection | none | PipeWire variance | Documented (not adopted this cycle) |
| MX Date & Time | mx-datetime / mx-timeset | Apache-2.0 / GPL-3.0 | timedatectl flows | none | - | Already implemented (system ops timezone_set/time_set) |
| MX Live USB Maker | mx-live-usb-maker + live-usb-maker-cli (+antiX upstream) | GPL-3.0 | CLI backend (live-usb-maker-cli) | none | physical-device writes untestable safely | Reuse CLI backend idea; documented untested |

## Attribution & licensing

GreyADM adopts ideas, command sequences and approaches from the MX Linux
and antiX projects above. No MX source code is copied into the GreyADM
tree; all implemented code is original. Repositories without a clear
license (checkaptgpg, mx-findshares, disk-manager) informed ideas only.
MX Linux, antiX and their contributors are credited via this document and
module docstrings. See ref/mxlinux/ for the cloned sources (investigation
only; not installed, not referenced at runtime).
