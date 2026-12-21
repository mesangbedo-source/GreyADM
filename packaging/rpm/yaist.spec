# RPM spec for yaist (YaST-style NCurses administration suite).
# Build (from repo root):
#   mkdir -p /tmp/stage/yaist-0.4.3
#   cp -a src /tmp/stage/yaist-0.4.3/ && cp packaging/rpm/yaist.spec /tmp/stage/yaist-0.4.3/
#   tar czf /tmp/yaist-0.4.3.tar.gz -C /tmp/stage yaist-0.4.3
#   podman run --rm -v /tmp/yaist-0.4.3.tar.gz:/tmp/st.tar.gz:Z \
#       registry.fedoraproject.org/fedora:45 bash -c \
#       "dnf install -y rpm-build tar && rpmbuild -tb /tmp/st.tar.gz --define '_topdir /tmp/rb' && \
#        cp /tmp/rb/RPMS/noarch/*.rpm /tmp/rb/SRPMS/*.rpm /tmp/"
#
# License note: the project has no LICENSE file; the SPDX custom reference
# below is used deliberately (no license is claimed on the project's
# behalf). Adding a real license is recommended.

Name:           yaist
Version:        0.4.3
Release:        1%{?dist}
Summary:        YaiST - Yet another Intelligent Setup Tool
License:        LicenseRef-Project-License-Undeclared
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
Name=YaiST System Administration
Comment=Yet another Intelligent Setup Tool - NCurses administration centre
Exec=/usr/bin/yaist
Icon=utilities-system-settings
Terminal=true
Categories=System;Settings;
Keywords=yast;system;administration;storage;
DESKTOP

%files
/usr/lib/yaist
/usr/bin/yaist
/usr/share/applications/yaist.desktop

%changelog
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