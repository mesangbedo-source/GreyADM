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

VERSION="${1:-0.4.5}"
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
python3 - "$STAGE/AppDir/greyadm.png" <<'ICON'
import struct, sys, zlib
# 64x64 solid teal tile with a lighter border; valid PNG, no deps.
w = h = 64
rows = []
for y in range(h):
    row = b"\x00"
    for x in range(w):
        border = x < 3 or y < 3 or x >= w - 3 or y >= h - 3
        row += bytes((0x2e, 0xa4, 0xa6) if border else (0x1b, 0x5e, 0x63))
    rows.append(row)
raw = b"".join(rows)

def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))

png = (b"\x89PNG\r\n\x1a\n"
       + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(raw, 9))
       + chunk(b"IEND", b""))
open(sys.argv[1], "wb").write(png)
ICON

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

ARCH=$ARCH "$TOOL" "$STAGE/AppDir" "$AI" 2>&1 | tail -3
chmod +x "$AI"
echo "built $AI"
