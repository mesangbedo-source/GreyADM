# RPM spec for yaist (YaST-style NCurses administration suite).
# Build: use packaging/build-rpm.sh (repo root) — it stages a clean source
# tree via `git archive HEAD src/` (tracked files only: no venv,
# __pycache__, QA artifacts, screenshots, legacy/ or packaged binaries),
# adds this spec at the tarball top level, and runs rpmbuild -ta inside
# registry.fedoraproject.org/fedora:45 via rootless podman:
#   bash packaging/build-rpm.sh 0.4.4        # -> build/rpm/*.rpm
#
# License note: the project has no LICENSE file; the SPDX custom reference
# below is used deliberately (no license is claimed on the project's
# behalf). Adding a real license is recommended.

Name:           yaist
Version:        0.4.4
Release:        1%{?dist}
Summary:        YaIST - Yet another Intelligent Setup Tool
License:        LicenseRef-Project-License-Undeclared
Packager:       Moses Olabhele Esangbedo <moses@esangbedo.com>
BuildArch:      noarch
Source0:        %{name}-%{version}.tar.gz
Requires:       python3

%description
YaST-inspired NCurses control centre and system administration modules
for Linux. Pure-Python (standard library) application with AI-assisted
operations (multi-provider LLM), SSH remote administration, libvirt over
SSH, interactive monitors (nvtop/htop/iotop) and MX-inspired utilities.

%prep
%setup -q

%install
rm -rf %{buildroot}
install -d %{buildroot}/usr/lib/yaist
cp -a %{_builddir}/%{name}-%{version}/src/yaist %{buildroot}/usr/lib/yaist/
find %{buildroot} -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find %{buildroot} -name '*.pyc' -delete 2>/dev/null || true
# shebang-bearing modules: upstream ships them 644 (invoked via
# "python3 <file>"), but the shebang declares them directly executable —
# align the mode (rpmlint non-executable-script).
chmod 755 %{buildroot}/usr/lib/yaist/yaist/core/helper.py \
          %{buildroot}/usr/lib/yaist/yaist/ui/control_centre.py
install -d %{buildroot}/usr/bin
cat > %{buildroot}/usr/bin/yaist <<'LAUNCH'
#!/bin/bash
export PYTHONPATH=/usr/lib/yaist:$PYTHONPATH
exec /usr/bin/python3 -m yaist "$@"
LAUNCH
chmod 755 %{buildroot}/usr/bin/yaist
install -d %{buildroot}/usr/share/applications
cat > %{buildroot}/usr/share/applications/yaist.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=YaIST System Administration
Comment=Yet another Intelligent Setup Tool - NCurses administration centre
Exec=/usr/bin/yaist
Icon=utilities-system-settings
Terminal=true
Categories=System;Settings;
Keywords=yast;system;administration;storage;
DESKTOP

%post
# Stale-bytecode cleanup on (re)install (rebuild #3): runtime-created,
# root-owned __pycache__ under /usr/lib/yaist from a previous install can
# shadow refreshed sources on same-NVR reinstalls (RPM mtime normalisation
# defeats pyc invalidation) — the root cause of the stale-title incident.
# Remove it; this is the spec's only scriptlet.
find /usr/lib/yaist -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

%files
/usr/lib/yaist
/usr/bin/yaist
/usr/share/applications/yaist.desktop

%changelog
* Thu Dec 24 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.4-1 (rebuild #4)
- Maintainer metadata correction: official Packager tag added
  (Moses Olabhele Esangbedo <moses@esangbedo.com>); matching DEB
  Maintainer correction in packaging/build-deb.sh (removes the
  "local <root@localhost>" placeholder). No functional changes;
  src/ untouched.
* Wed Dec 23 2026 woxi <woxi@localhost> - 0.4.4-1 (rebuild #3)
- Rebuild including: YaIST branding capitalisation + operational-UI
  inspiration-reference removal; distribution-aware install guidance
  (apt/dnf/zypper); and a %post stale-bytecode cleanup (removes
  root-owned __pycache__ under /usr/lib/yaist on install so same-NVR
  reinstalls cannot serve stale bytecode — root cause of the stale-
  title incident). This ADDS the spec's first scriptlet (%post);
  previously there were none.
- Supersedes rebuild #2 (same NVR, never externally published; present
  in git history); artifacts replaced, checksums updated.
- Fedora work developed and tested on kernel 7.3.10-300.fc45.x86_64.
* Wed Dec 23 2026 woxi <woxi@localhost> - 0.4.4-1 (rebuild)
- Rebuild of the 0.4.4-1 tree including the TUI rendering/visual-
  regression fixes F45-R01..R06: system-information row normalization
  (R01), keyhints/status_line frame clearance (R02, R06), line-aware
  truncation (R03), adaptive list_view columns (R04), search-input
  activation + search_menu sparse-filter fix (R05).
- Supersedes the earlier same-NVR local build (never externally
  published; present in git history); artifacts replaced, checksums
  updated.
- Fedora work developed and tested on kernel 7.3.10-300.fc45.x86_64.
* Wed Dec 23 2026 woxi <woxi@localhost> - 0.4.4-1
- Version bump 0.4.3 -> 0.4.4: the spec was stale against the established
  0.4.4 release tree (deb built at d4613e1); this is the first Fedora RPM
  of the 0.4.4 line.
- Fedora 45 compatibility work (F45-D01..D10): dnf/rpm backends for the
  software, timers, services, bootloader and AI dependency/kernel/update
  flows; Fedora grub path detection and backend-aware initramfs/rollback
  handling; rpm-host repo GPG inventory; per-tool mkfs flag mapping for
  vfat/exfat/f2fs; MD-member parent-disk protection scoped to members.
- Source tarball is now produced with git archive (tracked files only):
  excludes .venv, __pycache__, QA artifacts, screenshots and the legacy/
  packaged binaries (deb/rpm/AppImage) the repo carries.
- Fedora work developed and tested on kernel 7.3.10-300.fc45.x86_64.
* Sun Dec 20 2026 Pi <pi@localhost> - 0.4.3-1
- Module-level end-to-end PTY test suite (tui_harness, test_modules).
- software: read section from pkg.candidate; guard None candidate.
- Unified YaiST branding across docs and packaging.
* Fri Dec 18 2026 woxi <woxi@localhost> - 0.4.0-1
- Project naming unification: package yaist, command yaist, config
  ~/.config/yaist (supersedes stadmin; Conflicts/Replaces handled by
  the DEB package; RPM systems: remove the old stadmin package first).
* Fri Dec 18 2026 woxi <woxi@localhost> - 0.3.1-1
- Initial RPM packaging (noarch, pure Python).