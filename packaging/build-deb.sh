#!/bin/bash
# Build a local Debian package for stadmin.
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-0.2.0}"
PKG="stadmin_${VERSION}_all.deb"
BUILD="build/deb"

rm -rf "$BUILD"
mkdir -p "$BUILD/DEBIAN" "$BUILD/usr/lib/stadmin" "$BUILD/usr/bin" "$BUILD/usr/share/applications"

# copy source tree
cp -a src/stadmin "$BUILD/usr/lib/stadmin/"
find "$BUILD/usr/lib/stadmin" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$BUILD/usr/lib/stadmin" -name '*.pyc' -delete 2>/dev/null || true

# entry points
cat > "$BUILD/usr/bin/yast" <<'LAUNCH'
#!/bin/bash
export PYTHONPATH=/usr/lib/stadmin:$PYTHONPATH
exec /usr/bin/python3 -m stadmin "$@"
LAUNCH
chmod 755 "$BUILD/usr/bin/yast"
ln -sf yast "$BUILD/usr/bin/yast2"
ln -sf yast "$BUILD/usr/bin/stadmin"

# desktop entry: launch NCurses centre in a terminal
cat > "$BUILD/usr/share/applications/stadmin-yast.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=YaST System Administration
Comment=YaST-style NCurses system administration centre
Exec=xfce4-terminal --title="YaST System Administration" -x /usr/bin/python3 -m stadmin
Icon=utilities-system-settings
Terminal=false
Categories=System;Settings;
Keywords=yast;system;administration;storage;
DESKTOP

# control file
cat > "$BUILD/DEBIAN/control" <<EOF
Package: stadmin
Version: $VERSION
Section: admin
Priority: optional
Architecture: all
Depends: python3 (>= 3.8), python3-apt | python3-aptdaemon, util-linux, lvm2, cryptsetup, btrfs-progs | btrfs, openssh-client
Maintainer: local <root@localhost>
Description: YaST-style NCurses system administration suite
 This package provides a YaST-inspired NCurses control centre and
 storage/system administration modules for Debian and Ubuntu based
 systems. All privileged operations go through a validated helper
 with explicit confirmation and audit logging.
EOF

# postinst: register sudoers rule for the helper (narrow, no shell)
USER_NAME="${SUDO_USER:-root}"
HELPER_PATH="/usr/lib/stadmin/stadmin/core/helper.py"
cat > "$BUILD/DEBIAN/postinst" <<POSTINST
#!/bin/bash
set -e
cat > /etc/sudoers.d/99-stadmin <<EOF
# stadmin: narrow sudo rules for the helper and the iotop monitor
# NOTE: a sudoers command spec without arguments only matches argument-less
# invocations, so the helper rule must allow arguments explicitly.
$USER_NAME ALL=(root) NOPASSWD: /usr/bin/python3 $HELPER_PATH *
$USER_NAME ALL=(root) NOPASSWD: /usr/sbin/iotop
EOF
chmod 0440 /etc/sudoers.d/99-stadmin
visudo -cf /etc/sudoers.d/99-stadmin || true
exit 0
POSTINST
chmod 755 "$BUILD/DEBIAN/postinst"

# prerm: remove sudoers rule
cat > "$BUILD/DEBIAN/prerm" <<'PRERM'
#!/bin/bash
rm -f /etc/sudoers.d/99-stadmin
exit 0
PRERM
chmod 755 "$BUILD/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "$BUILD" "$PKG"
echo "built $PKG"
