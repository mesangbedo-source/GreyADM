#!/bin/bash
# Build a self-contained GreyADM AppImage.
#
# The AppImage carries the pure-Python greyadm package plus a launcher, so it
# runs on any x86_64 Linux with python3 + curses, independent of the host
# Python version.
#
# Usage:
#   packaging/build-appimage.sh [VERSION]
#
# Requires: appimagetool (downloaded automatically if absent).
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-1.0.2}"
ARCH=x86_64
NAME=GreyADM
APPID=org.greyadm.GreyADM
STAGE="build/appimage"
AI="$STAGE/${NAME}-${VERSION}-${ARCH}.AppImage"
TOOLS="$STAGE/tools"

rm -rf "$STAGE"
mkdir -p "$TOOLS" "$STAGE/AppDir/usr/lib/greyadm" "$STAGE/AppDir/usr/bin"

# --- application payload -------------------------------------------------
cp -a src/greyadm "$STAGE/AppDir/usr/lib/greyadm/"
find "$STAGE/AppDir" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$STAGE/AppDir" -name '*.pyc' -delete 2>/dev/null || true

# licensing and attribution documents — world-readable (644) so they are
# readable by every user regardless of the source checkout's modes.
mkdir -p "$STAGE/AppDir/usr/share/doc/greyadm"
install -m 644 LICENSE NOTICE LICENSING.md "$STAGE/AppDir/usr/share/doc/greyadm/"

cat > "$STAGE/AppDir/usr/bin/greyadm" <<'LAUNCH'
#!/bin/bash
# GreyADM launcher: run the bundled package with the host python3.
here="$(dirname "$(readlink -f "$0")")"
export PYTHONPATH="$here/../lib/greyadm:$PYTHONPATH"
exec python3 -m greyadm "$@"
LAUNCH
chmod 755 "$STAGE/AppDir/usr/bin/greyadm"

cat > "$STAGE/AppDir/greyadm.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=GreyADM
Comment=Administration with less CLI.
Exec=greyadm
Icon=greyadm
Categories=System;Settings;
Keywords=greyadm;system;administration;storage;
Terminal=true
DESKTOP

cat > "$STAGE/AppDir/AppRun" <<'APPRUN'
#!/bin/bash
# AppImage entry point: GreyADM is a terminal application, so every argument is
# forwarded to the bundled package.
here="$(dirname "$(readlink -f "$0")")"
export PYTHONPATH="$here/usr/lib/greyadm:$PYTHONPATH"
exec python3 -m greyadm "$@"
APPRUN
chmod 755 "$STAGE/AppDir/AppRun"

# --- icon ------------------------------------------------------------------
# Official GreyADM Grey Prompt symbol.  Application icons use the symbol
# without the wordmark; copied byte-for-byte from the repo asset set so the
# AppImage carries the approved artwork rather than a generated placeholder.
cp assets/icons/512x512/greyadm.png "$STAGE/AppDir/greyadm.png"

# --- appimagetool ----------------------------------------------------------
if ! command -v appimagetool >/dev/null 2>&1; then
    if [ ! -x "$TOOLS/appimagetool" ]; then
        echo "fetching appimagetool..." >&2
        curl -fsSL -o "$TOOLS/appimagetool" \
            "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-${ARCH}.AppImage" \
            || { echo "ERROR: could not download appimagetool" >&2; exit 1; }
        chmod +x "$TOOLS/appimagetool"
    fi
    TOOL="$TOOLS/appimagetool"
else
    TOOL=appimagetool
fi

# --- ownership normalisation (privacy) ------------------------------------
# The packed payload must not carry build-machine ownership metadata
# (PRIV-020 class). Root ownership is required; fail closed otherwise.
if [ "$(id -u)" -eq 0 ]; then
    chown -R root:root "$STAGE/AppDir"
else
    sudo -n chown -R root:root "$STAGE/AppDir" 2>/dev/null \
        || { echo "ERROR: root ownership of AppDir required (run as root or grant sudo)" >&2; exit 1; }
fi

ARCH=$ARCH "$TOOL" "$STAGE/AppDir" "$AI" 2>&1 | tail -3
chmod +x "$AI"
echo "built $AI"
