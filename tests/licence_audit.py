#!/usr/bin/env python3
"""Licence-inclusion verifier for GreyADM distribution artifacts.

Public helper (no private paths, no network, no package installation).
Used by tests/test_licence_inclusion.py and by the release gate.

GreyADM distribution policy (stricter than Apache-2.0's minimum): every
official distribution must PHYSICALLY contain readable copies of LICENSE,
NOTICE and LICENSING.md taken from the exact source revision being
packaged.  A hyperlink, a metadata identifier or a system-wide licence
reference does NOT satisfy this policy.

Exit status: 0 when every supplied artifact passes, 1 otherwise.
An empty artifact directory is a FAILURE, never a pass.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

REQUIRED_DOCS = ("LICENSE", "NOTICE", "LICENSING.md")

# Structural markers of the COMPLETE Apache License 2.0 text.  A file that
# merely mentions "Apache License" must not pass.
_APACHE_SECTIONS = (
    r"^\s*1\.\s+Definitions\.",
    r"^\s*2\.\s+Grant of Copyright License\.",
    r"^\s*3\.\s+Grant of Patent License\.",
    r"^\s*4\.\s+Redistribution\.",
    r"^\s*5\.\s+Submission of Contributions\.",
    r"^\s*6\.\s+Trademarks\.",
    r"^\s*7\.\s+Disclaimer of Warranty\.",
    r"^\s*8\.\s+Limitation of Liability\.",
    r"^\s*9\.\s+Accepting Warranty or Additional Liability\.",
)
_APACHE_APPENDIX = r"APPENDIX:\s+How to apply the Apache License"
_OBSOLETE_LICENSE_IDS = ("LicenseRef-Project-License-Undeclared",)


def apache_complete(text: str) -> bool:
    """True only when all nine sections and the appendix are present."""
    if not any(re.search(p, text, re.M) for p in _APACHE_SECTIONS):
        return False
    if sum(1 for p in _APACHE_SECTIONS if re.search(p, text, re.M)) < len(_APACHE_SECTIONS):
        return False
    return bool(re.search(_APACHE_APPENDIX, text))


def _run(argv, **kw):
    return subprocess.run(argv, capture_output=True, text=True, **kw)


def _have(tool: str) -> bool:
    return shutil.which(tool) is not None


def _extract_tar(path: str, dest: str) -> bool:
    try:
        with tarfile.open(path) as tf:
            tf.extractall(dest, filter="data")
        return True
    except (tarfile.TarError, OSError, EOFError, ValueError):
        return False


def _read(root: str, rel: str):
    p = os.path.join(root, rel)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def _rpm_docdir(root: str, base: str):
    """Locate an RPM doc/licenses directory, allowing the NEVRA suffix.

    RPM installs %doc/%license under <name>-<version>; the exact suffix is
    version-dependent, so any greyadm* directory is accepted.
    """
    p = os.path.join(root, base)
    if not os.path.isdir(p):
        return None
    if os.path.isdir(os.path.join(p, "greyadm")):
        return os.path.join(base, "greyadm")
    for name in sorted(os.listdir(p)):
        if name.startswith("greyadm") and os.path.isdir(os.path.join(p, name)):
            return os.path.join(base, name)
    return None


def _decompress(data: bytes) -> bytes:
    """Distribution-standard doc compression is legitimate; decompress it.

    Debian compresses /usr/share/doc payloads.  A compressed licence is
    still a physically present, readable copy once decompressed.
    """
    import gzip
    if data[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(data)
        except OSError:
            return data
    return data


# ----------------------------------------------------------------------
# per-format inspectors: each returns a list of finding strings
# ----------------------------------------------------------------------
def _find_doc_path(base: str, name: str):
    """Locate a document, allowing distribution-standard .gz compression."""
    for cand in (name, name + ".gz"):
        p = os.path.join(base, cand)
        if os.path.isfile(p):
            return p
    return None


def _validate_doc(name: str, data: bytes, expected: dict, out: list,
                  where: str) -> None:
    """Content checks shared by the single-directory and union checks."""
    if not data:
        out.append(f"{name}: EMPTY in {where}")
        return
    plain = _decompress(data)
    exp = expected.get(name)
    if exp is not None and plain != exp:
        out.append(f"{name}: content does not match the source revision "
                   f"(sha256 {hashlib.sha256(plain).hexdigest()[:12]} != "
                   f"{hashlib.sha256(exp).hexdigest()[:12]}) in {where}")
    if name == "LICENSE":
        txt = plain.decode("utf-8", "replace")
        if not apache_complete(txt):
            out.append("LICENSE: incomplete Apache License 2.0 text")
        if "Moses Olabhele Esangbedo" not in txt and "Copyright" not in txt:
            out.append("LICENSE: no copyright/attribution marker")


def _check_docs(root: str, prefix: str, expected: dict, out: list,
                docdir: str, extra: tuple = ()) -> None:
    """Verify each required document under <root>/<prefix>/<docdir>."""
    base = os.path.join(root, prefix, docdir) if prefix else os.path.join(root, docdir)
    for name in REQUIRED_DOCS + extra:
        path = _find_doc_path(base, name)
        if path is None:
            out.append(f"{name}: MISSING from {docdir}")
            continue
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            out.append(f"{name}: UNREADABLE at {path}")
            continue
        _validate_doc(name, data, expected, out, docdir)


def _check_union(root: str, dirs: list, expected: dict, out: list) -> None:
    """Require each document in at least one of `dirs`.

    RPM deliberately splits %license and %doc across two directories, so
    presence anywhere in the union satisfies the requirement.
    """
    for name in REQUIRED_DOCS:
        hit = None
        for d in dirs:
            p = _find_doc_path(os.path.join(root, d), name)
            if p:
                hit = (p, d)
                break
        if hit is None:
            out.append(f"{name}: MISSING from all RPM license/doc directories")
            continue
        path, where = hit
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            out.append(f"{name}: UNREADABLE at {path}")
            continue
        _validate_doc(name, data, expected, out, where)


def check_source_archive(path: str, expected: dict) -> list:
    out = []
    try:
        readable = tarfile.is_tarfile(path)
    except (tarfile.TarError, OSError, ValueError):
        readable = False
    if not readable:
        return [f"{path}: not a readable tar archive (corrupt or truncated)"]
    try:
        with tarfile.open(path) as tf:
            members = tf.getmembers()
            symlinked = {m.name.rsplit("/", 1)[-1] for m in members
                         if m.issym() or m.islnk()}
            # a symlink/hardlink is NOT physical inclusion
            for name in REQUIRED_DOCS:
                if name in symlinked:
                    out.append(f"{name}: symlink/link member, not a physical file")
            safe = [m for m in members if not (m.issym() or m.islnk())]
    except (tarfile.TarError, OSError, EOFError, ValueError):
        return [f"{path}: corrupted archive"]
    with tempfile.TemporaryDirectory(prefix="greyadm-lic-") as td:
        try:
            with tarfile.open(path) as tf:
                tf.extractall(td, members=safe, filter="data")
        except (tarfile.TarError, OSError):
            return [f"{path}: corrupted archive"]
        tops = [d for d in os.listdir(td) if os.path.isdir(os.path.join(td, d))]
        if not tops:
            return [f"{path}: archive has no top-level directory"]
        top = tops[0]
        # licensing docs must sit at the archive root, beside the sources
        _check_docs(td, top, expected, out, "")
    return out


def check_deb(path: str, expected: dict) -> list:
    out = []
    if not _have("dpkg-deb"):
        return [f"{path}: dpkg-deb unavailable — cannot inspect (FAIL, not PASS)"]
    if _run(["dpkg-deb", "--info", path]).returncode != 0:
        return [f"{path}: not a readable DEB"]
    with tempfile.TemporaryDirectory(prefix="greyadm-lic-") as td:
        data, ctrl = os.path.join(td, "data"), os.path.join(td, "ctrl")
        os.makedirs(data); os.makedirs(ctrl)
        if _run(["dpkg-deb", "-x", path, data]).returncode != 0:
            return [f"{path}: corrupted payload"]
        if _run(["dpkg-deb", "-e", path, ctrl]).returncode != 0:
            return [f"{path}: corrupted control archive"]
        _check_docs(data, "", expected, out, "usr/share/doc/greyadm",
                    extra=("copyright",))
        # Debian copyright file must identify the project and licence
        cop = _read(ctrl, "copyright")
        if cop is None:
            out.append("copyright: MISSING from DEBIAN control archive")
        else:
            t = cop.decode("utf-8", "replace")
            for needle, label in (("greyadm", "Upstream-Name"),
                                  ("Moses Olabhele Esangbedo", "copyright holder"),
                                  ("Apache-2.0", "SPDX licence"),
                                  ("2026", "copyright year")):
                if needle not in t:
                    out.append(f"copyright: {label} not identified ({needle!r})")
        ctl = _run(["dpkg-deb", "-f", path, "Package", "Version"]).stdout
        if not ctl.strip():
            out.append("control: Package/Version metadata unreadable")
    return out


def check_rpm(path: str, expected: dict) -> list:
    out = []
    if not (_have("rpm2cpio") and _have("cpio")):
        return [f"{path}: rpm2cpio/cpio unavailable — cannot inspect (FAIL, not PASS)"]
    with tempfile.TemporaryDirectory(prefix="greyadm-lic-") as td:
        root = os.path.join(td, "r")
        os.makedirs(root)
        p = subprocess.run(f"rpm2cpio {path} | cpio -idm --quiet", shell=True,
                           cwd=root, capture_output=True, text=True)
        if p.returncode != 0 or not os.listdir(root):
            return [f"{path}: corrupted RPM payload"]
        # %license LICENSE -> /usr/share/licenses/<pkg>[-<version>]/ ;
        # %doc NOTICE LICENSING.md -> /usr/share/doc/<pkg>[-<version>]/.
        # RPM appends a version suffix and deliberately splits the documents
        # across the two directories, so require the UNION of all three.
        # openSUSE relocates the doc tree to /usr/share/doc/packages (its
        # distribution-standard %_docdir), so probe both layouts before
        # reporting the directory missing.  The union requirement is
        # unchanged: all three documents must still be found.
        dirs = []
        for base, alts in (("usr/share/licenses", ("usr/share/licenses",)),
                           ("usr/share/doc",
                            ("usr/share/doc", "usr/share/doc/packages"))):
            d = None
            for b in alts:
                d = _rpm_docdir(root, b)
                if d is not None:
                    break
            if d is None:
                out.append(f"RPM: no directory under {base}/")
            else:
                dirs.append(d)
        _check_union(root, dirs, expected, out)
    if _have("rpm"):
        q = _run(["rpm", "-qp", "--nosignature", "--qf", "%{LICENSE}", path])
        lic = q.stdout.strip()
        if not lic:
            out.append("RPM License metadata: unreadable")
        for bad in _OBSOLETE_LICENSE_IDS:
            if bad in lic:
                out.append(f"RPM License metadata is undeclared placeholder: {bad}")
        if "Apache-2.0" not in lic:
            out.append(f"RPM License metadata is not Apache-2.0 (got {lic!r})")
    else:
        out.append("rpm tool unavailable — licence metadata UNVERIFIED")
    return out


def check_appimage(path: str, expected: dict) -> list:
    out = []
    listing = None
    if _have("7z"):
        listing = _run(["7z", "l", "-slt", path]).stdout
    elif _have("unsquashfs"):
        listing = _run(["unsquashfs", "-l", path]).stdout
    if not listing:
        return [f"{path}: no AppImage inspection tool (7z/unsquashfs) — FAIL, not PASS"]
    paths = {l.split(" = ", 1)[1].strip() for l in listing.splitlines()
             if l.startswith("Path = ")}
    if not paths:
        return [f"{path}: corrupted or unreadable AppImage"]
    joined = "\n".join(paths)
    for name in REQUIRED_DOCS:
        if not any(x.endswith("usr/share/doc/greyadm/" + name) for x in paths):
            out.append(f"{name}: MISSING from AppImage usr/share/doc/greyadm/")
    if "usr/share/doc/greyadm" not in joined and not any(
            "share/doc/greyadm" in x for x in paths):
        out.append("AppImage ships no doc directory")
    # Extract to verify physical, readable, non-empty contents.
    # AppImage type 2 prepends an ELF runtime, so unsquashfs cannot find the
    # superblock at offset 0; 7z handles both layouts.  Try 7z first and only
    # call the artifact corrupt when neither extractor works.
    extracted = False
    with tempfile.TemporaryDirectory(prefix="greyadm-lic-") as td:
        if _have("7z"):
            r = _run(["7z", "x", "-y", "-bso0", f"-o{td}", path])
            if r.returncode == 0 and os.path.isdir(
                    os.path.join(td, "usr", "share", "doc", "greyadm")):
                extracted = True
        if not extracted and _have("unsquashfs"):
            r = _run(["unsquashfs", "-f", "-quiet", "-d", td, path])
            sq = os.path.join(td, "squashfs-root")
            base = sq if os.path.isdir(sq) else td
            if os.path.isdir(os.path.join(base, "usr", "share", "doc", "greyadm")):
                extracted = True
                td = base
        if not extracted:
            return [f"{path}: AppImage filesystem could not be extracted "
                    f"(no usable 7z/unsquashfs) — cannot verify contents"]
        _check_docs(td, "", expected, out, "usr/share/doc/greyadm")
    return out


def check_srpm(path: str, expected: dict) -> list:
    """SRPM carries the spec plus the original source tarball.

    The licensing documents live inside that inner tarball, and the spec
    must declare Apache-2.0 — the installed-layout check used for binary
    RPMs does not apply here.
    """
    out = []
    if not (_have("rpm2cpio") and _have("cpio")):
        return [f"{path}: rpm2cpio/cpio unavailable — cannot inspect (FAIL, not PASS)"]
    with tempfile.TemporaryDirectory(prefix="greyadm-lic-") as td:
        p = subprocess.run(f"rpm2cpio {path} | cpio -idm --quiet", shell=True,
                           cwd=td, capture_output=True, text=True)
        if p.returncode != 0:
            return [f"{path}: corrupted SRPM"]
        names = os.listdir(td)
        inner = [f for f in names if f.endswith((".tar.gz", ".tgz", ".tar.xz", ".tar"))]
        if not inner:
            return [f"{path}: SRPM contains no source tarball"]
        specs = [f for f in names if f.endswith(".spec")]
        if not specs:
            out.append("SRPM: no spec file found")
        else:
            with open(os.path.join(td, specs[0]), encoding="utf-8",
                      errors="replace") as fh:
                st = fh.read()
            m = re.search(r"^License:\s*(.+)$", st, re.M)
            lic = m.group(1).strip() if m else ""
            if not lic:
                out.append("SRPM spec: no License: field")
            for bad in _OBSOLETE_LICENSE_IDS:
                if bad in lic:
                    out.append(f"SRPM spec License is an undeclared placeholder: {bad}")
            if "Apache-2.0" not in lic:
                out.append(f"SRPM spec License is not Apache-2.0 (got {lic!r})")
        sub = tempfile.mkdtemp(dir=td)
        try:
            with tarfile.open(os.path.join(td, inner[0])) as tf:
                tf.extractall(sub, filter="data")
        except (tarfile.TarError, OSError, EOFError, ValueError):
            return out + [f"{path}: inner source tarball is unreadable"]
        tops = [d for d in os.listdir(sub) if os.path.isdir(os.path.join(sub, d))]
        _check_docs(sub, tops[0] if tops else "", expected, out, "")
    return out


_INSPECTORS = {
    "source-archive": check_source_archive,
    "deb": check_deb,
    "rpm": check_rpm,
    "srpm": check_srpm,
    "appimage": check_appimage,
}


def detect_format(path: str) -> str:
    low = path.lower()
    if low.endswith((".deb",)):
        return "deb"
    if low.endswith((".rpm",)) and ".src." in low:
        return "srpm"
    if low.endswith(".rpm"):
        return "rpm"
    if low.endswith((".appimage",)):
        return "appimage"
    if low.endswith((".tar.xz", ".tar.gz", ".tgz", ".tar", ".tar.bz2")):
        return "source-archive"
    return "unknown"


def verify_artifact(path: str, expected: dict) -> list:
    fmt = detect_format(path)
    if fmt == "unknown":
        return [f"{path}: unrecognised distribution format"]
    if not os.path.isfile(path):
        return [f"{path}: artifact does not exist"]
    if os.path.getsize(path) == 0:
        return [f"{path}: artifact is empty"]
    return _INSPECTORS[fmt](path, expected)


def verify_inventory(directory: str, expected: dict,
                     required_formats: tuple = ("source-archive", "deb", "rpm",
                                                "srpm", "appimage")) -> list:
    """Complete-release verification.  Empty directory is a FAILURE."""
    if not os.path.isdir(directory):
        return [f"artifact directory does not exist: {directory}"]
    found = {}
    for name in sorted(os.listdir(directory)):
        p = os.path.join(directory, name)
        if os.path.isfile(p):
            found.setdefault(detect_format(name), []).append(p)
    out = []
    if not found:
        return [f"artifact directory is EMPTY: {directory}"]
    for fmt in required_formats:
        if fmt not in found:
            out.append(f"required distribution format missing: {fmt}")
    for fmt, paths in found.items():
        if fmt == "unknown":
            out.extend(f"{p}: unrecognised format" for p in paths)
            continue
        for p in paths:
            out.extend(verify_artifact(p, expected))
    return out


def load_expected(root: str) -> dict:
    """Authoritative documents from the source revision being packaged."""
    exp = {}
    for name in REQUIRED_DOCS:
        p = os.path.join(root, name)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                exp[name] = fh.read()
    return exp


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--artifacts", help="directory of built artifacts")
    ap.add_argument("--artifact", action="append", default=[],
                    help="single artifact (repeatable)")
    ap.add_argument("--source", default=os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), help="source tree providing authoritative docs")
    args = ap.parse_args(argv)
    expected = load_expected(args.source)
    if not expected:
        print("FAIL: authoritative licensing documents not found in source")
        return 1
    if not args.artifacts and not args.artifact:
        print("FAIL: no artifact supplied; release verification requires artifacts")
        return 1
    findings = []
    if args.artifact:
        for p in args.artifact:
            findings.extend(verify_artifact(p, expected))
    else:
        findings.extend(verify_inventory(args.artifacts, expected))
    if findings:
        for f in findings:
            print("FAIL:", f)
        return 1
    print("PASS: licence inclusion verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
