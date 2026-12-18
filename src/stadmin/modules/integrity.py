"""Software integrity module.

Adopts the verification approaches of MX Linux's verify-iso-sig and
checkaptgpg tools (GPL-3.0; idea/command-level adoption, no code copied):
hash verification of downloaded files (ISOs, kernel tarballs, AppImages,
packages) against sibling checksum files, GPG signature verification, and
read-only verification of APT repository release signatures with the
system keyrings.
"""
from __future__ import annotations

import glob
import hashlib
import os

from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, have, menu, message_box, run, text_input,
)

HASH_SUFFIXES = (".sha256", ".sha512", ".sha1", ".md5")


def compute_hashes(path: str) -> dict[str, str]:
    out = {}
    for algo in ("sha256", "sha512"):
        h = hashlib.new(algo)
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        out[algo] = h.hexdigest()
    return out


def find_checksum_file(path: str) -> str | None:
    for suf in HASH_SUFFIXES:
        cand = path + suf
        if os.path.exists(cand):
            return cand
    return None


def verify_against_file(path: str) -> tuple[bool, list[str]]:
    """Compare a file's hashes with its sibling checksum file."""
    lines = []
    cfile = find_checksum_file(path)
    if not cfile:
        hashes = compute_hashes(path)
        lines.append(f"computed {hashes['sha256']}  {os.path.basename(path)}")
        lines.append("no sibling checksum file "
                     f"({'|'.join(HASH_SUFFIXES)}); computed hashes above")
        return True, lines
    want = open(cfile).read().split()
    want_hex = want[0].lower() if want else ""
    algo = "sha256" if cfile.endswith(".sha256") else \
        "sha512" if cfile.endswith(".sha512") else \
        "sha1" if cfile.endswith(".sha1") else "md5"
    if algo == "md5":
        import subprocess
        p = subprocess.run(["md5sum", path], capture_output=True, text=True)
        got = p.stdout.split()[0] if p.stdout else ""
    else:
        got = hashlib.new(algo, open(path, "rb").read()).hexdigest()
    ok = got == want_hex
    lines.append(f"checksum file: {cfile}")
    lines.append(f"expected: {want_hex}")
    lines.append(f"computed: {got}")
    lines.append("OK: match" if ok else "MISMATCH: file differs from checksum")
    return ok, lines


def verify_signature(path: str) -> tuple[bool, list[str]]:
    """gpg --verify path against its sibling .asc/.sig/.sign file."""
    sig = None
    for suf in (".asc", ".sig", ".sign"):
        if os.path.exists(path + suf):
            sig = path + suf
            break
    if not sig:
        return False, ["no sibling signature file (.asc/.sig/.sign) found"]
    if not have("gpg"):
        return False, ["gpg not installed"]
    rc, out, err = run(["gpg", "--verify", sig, path], timeout=60)
    text = (out + err).strip()
    ok = rc == 0
    lines = text.splitlines()[:12]
    lines.append("OK: signature verified" if ok else
                 "NOT VERIFIED: signature check failed (see above; the "
                 "signing key may not be in the keyring)")
    return ok, lines


def _apt_release_targets() -> list[str]:
    """Release file paths APT knows about (indextargets), best effort."""
    rc, out, _ = run(["apt-get", "indextargets", "--format", "$(URI)"],
                     timeout=30)
    if rc == 0 and out.strip():
        return [ln.strip() for ln in out.splitlines() if ln.strip()]
    # fallback: parse sources lists for deb lines (file URIs only)
    files = ["/etc/apt/sources.list"] + sorted(
        glob.glob("/etc/apt/sources.list.d/*.list"))
    paths = []
    for f in files:
        try:
            for ln in open(f, errors="replace"):
                ln = ln.strip()
                if ln.startswith("deb ") and "file:" in ln:
                    paths.append(ln.split()[1])
        except OSError:
            continue
    return paths


def verify_apt_repos(ctx: ModuleContext) -> list[str]:
    """Read-only: verify InRelease/Release signatures with apt keyrings."""
    colors_ok = ctx._colors
    keyrings = sorted(glob.glob("/etc/apt/trusted.gpg.d/*.gpg") +
                      glob.glob("/usr/share/keyrings/*.gpg") +
                      ["/etc/apt/trusted.gpg"])
    keyrings = [k for k in keyrings if os.path.exists(k)]
    lines = [f"keyrings: {len(keyrings)}"]
    targets = _apt_release_targets()
    if not targets:
        lines.append("no APT release targets found")
        return lines
    ok_count = 0
    for t in targets[:40]:
        release = t if t.endswith(("Release", "InRelease")) else \
            os.path.join(os.path.dirname(t.rstrip("/")), "InRelease")
        if not os.path.exists(release):
            continue
        verified = False
        for kr in keyrings:
            rc, out, err = run(["gpgv", "--keyring", kr, release], timeout=30)
            if rc == 0:
                verified = True
                break
        name = os.path.basename(os.path.dirname(release)) or release
        lines.append(f"{'OK ' if verified else 'UNVERIFIED'}: {release}")
        ok_count += 1 if verified else 0
    lines.append(f"summary: {ok_count}/{len(targets)} release files verified")
    return lines


def run_integrity(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        items = [("Verify file hash", "ISO/tarball/AppImage/package"),
                 ("Verify GPG signature", "file + .asc/.sig"),
                 ("Verify APT repo signatures", "read-only, keyrings"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Software Integrity", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            path = text_input(ctx.stdscr, "File path:", False, "", colors_ok)
            if not path:
                continue
            path = os.path.expanduser(path.strip())
            if not os.path.isfile(path):
                message_box(ctx.stdscr, "Verify hash",
                            [f"not a file: {path}"], colors_ok)
                continue
            try:
                ok, lines = verify_against_file(path)
            except OSError as e:
                ok, lines = False, [f"ERROR: {e}"]
            message_box(ctx.stdscr, "Verify hash", lines, colors_ok)
        elif idx == 1:
            path = text_input(ctx.stdscr, "File path (signature sibling):",
                              False, "", colors_ok)
            if not path:
                continue
            path = os.path.expanduser(path.strip())
            if not os.path.isfile(path):
                message_box(ctx.stdscr, "Verify signature",
                            [f"not a file: {path}"], colors_ok)
                continue
            ok, lines = verify_signature(path)
            message_box(ctx.stdscr, "Verify signature", lines, colors_ok)
        elif idx == 2:
            message_box(ctx.stdscr, "APT repository signatures",
                        verify_apt_repos(ctx), colors_ok)


register_module("integrity", "Software", "Software Integrity",
                "Hash/signature/repo-signature verification", run_integrity)