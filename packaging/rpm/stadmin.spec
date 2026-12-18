# RPM spec for stadmin (YaST-style NCurses administration suite).
# Build (from repo root):
#   mkdir -p /tmp/stage/stadmin-0.3.0
#   cp -a src /tmp/stage/stadmin-0.3.0/ && cp packaging/rpm/stadmin.spec /tmp/stage/stadmin-0.3.0/
#   tar czf /tmp/stadmin-0.3.0.tar.gz -C /tmp/stage stadmin-0.3.0
#   podman run --rm -v /tmp/stadmin-0.3.0.tar.gz:/tmp/st.tar.gz:Z \
#       registry.fedoraproject.org/fedora:45 bash -c \
#       "dnf install -y rpm-build tar && rpmbuild -tb /tmp/st.tar.gz --define '_topdir /tmp/rb' && \
#        cp /tmp/rb/RPMS/noarch/*.rpm /tmp/rb/SRPMS/*.rpm /tmp/"
#
# License note: the project has no LICENSE file; the SPDX custom reference
# below is used deliberately (no license is claimed on the project's
# behalf). Adding a real license is recommended.

Name:           stadmin
Version:        0.3.1
Release:        1%{?dist}
Summary:        YaST-style NCurses system administration suite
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
install -d %{buildroot}/usr/lib/stadmin
cp -a %{_builddir}/%{name}-%{version}/src/stadmin %{buildroot}/usr/lib/stadmin/
find %{buildroot} -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find %{buildroot} -name '*.pyc' -delete 2>/dev/null || true
install -d %{buildroot}/usr/bin
cat > %{buildroot}/usr/bin/yast <<'LAUNCH'
#!/bin/bash
export PYTHONPATH=/usr/lib/stadmin:$PYTHONPATH
exec /usr/bin/python3 -m stadmin "$@"
LAUNCH
chmod 755 %{buildroot}/usr/bin/yast
ln -s yast %{buildroot}/usr/bin/yast2
ln -s yast %{buildroot}/usr/bin/stadmin
install -d %{buildroot}/usr/share/applications
cat > %{buildroot}/usr/share/applications/stadmin-yast.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=YaST System Administration
Comment=YaST-style NCurses system administration centre
Exec=/usr/bin/yast
Icon=utilities-system-settings
Terminal=true
Categories=System;Settings;
Keywords=yast;system;administration;storage;
DESKTOP

%files
/usr/lib/stadmin
/usr/bin/yast
/usr/bin/yast2
/usr/bin/stadmin
/usr/share/applications/stadmin-yast.desktop

%changelog
* Fri Dec 18 2026 woxi <woxi@localhost> - 0.3.1-1
- Initial RPM packaging (noarch, pure Python).