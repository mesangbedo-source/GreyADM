#!/bin/bash
# Build a local Fedora RPM (noarch) + SRPM for greyadm.
#
# Privacy (permanent): RPM BuildHost must carry the neutral project value
# "greyadm-build", never a machine hostname. Container builds set it inside
# the container; native VM builds must wrap rpmbuild in a neutral UTS
# namespace (unshare -Uru + hostname greyadm-build), as the 1.0.1 release
# builds did. Source tarballs are packed with --owner=0 --group=0 so
# archive metadata never carries build-machine ownership.
#
# Clean source tree: `git archive HEAD src/ assets/ LICENSE NOTICE LICENSING.md` — tracked files only, so the
# tarball never contains .venv, __pycache__, QA artifacts, screenshots,
# legacy/ or the packaged binaries (deb/rpm/AppImage) the repo carries.
# assets/ is included because the spec installs the official icon set.
# The build runs inside registry.fedoraproject.org/fedora:45 via rootless
# podman; nothing is installed on the host (same isolation as build-deb).
#
# Egress note: where direct outbound is blocked, the image pull and the
# in-container dnf go through a SOCKS5 proxy you supply. Override/disable
# with GREYADM_RPM_PROXY
# (YAIST_RPM_PROXY still honoured as a fallback), e.g.:
#   GREYADM_RPM_PROXY= bash packaging/build-rpm.sh 1.0
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-1.0.2}"
PROXY="${GREYADM_RPM_PROXY-${YAIST_RPM_PROXY-}}"
IMAGE=registry.fedoraproject.org/fedora:45
OUT=build/rpm

# 1. stage: clean tree + spec at tarball top level (rpmbuild -tb expects it)
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/greyadm-$VERSION"
git archive HEAD src/ assets/ LICENSE NOTICE LICENSING.md | tar -x -C "$STAGE/greyadm-$VERSION"
cp packaging/rpm/greyadm.spec "$STAGE/greyadm-$VERSION/"
TARBALL="$STAGE/greyadm-$VERSION.tar.gz"
tar --owner=0 --group=0 -czf "$TARBALL" -C "$STAGE" "greyadm-$VERSION"
mkdir -p "$OUT"
cp "$TARBALL" "$OUT/"   # provenance: exact source tarball of this build

# sanity: the staged tree must not carry anything outside src/ + spec + license files
if [ -n "$(git -C . status --porcelain)" ]; then
  echo "note: worktree differs from HEAD; building from committed HEAD (reproducible)" >&2
fi

# 2. build inside the container (pull + dnf + rpmbuild), artifacts -> build/rpm
mkdir -p "$OUT"
rm -f "$OUT"/greyadm-*.rpm
RUN_ENV=()
DNF_OPTS=()
if [ -n "$PROXY" ]; then
  RUN_ENV=(-e "HTTPS_PROXY=$PROXY" -e "HTTP_PROXY=$PROXY")
  DNF_OPTS=(--setopt "proxy=$PROXY")
fi
podman run --rm --hostname greyadm-build "${RUN_ENV[@]}" \
  -v "$TARBALL:/tmp/$(basename "$TARBALL"):Z" -v "$PWD/$OUT:/out:Z" "$IMAGE" \
  bash -c "dnf -y ${DNF_OPTS[*]} install rpm-build tar && \
    rpmbuild -ta /tmp/$(basename "$TARBALL") --define '_topdir /tmp/rb' && \
    cp /tmp/rb/RPMS/noarch/*.rpm /tmp/rb/SRPMS/*.rpm /out/"

echo "built: $OUT/greyadm-$VERSION-1*.rpm (+ .src.rpm)"
