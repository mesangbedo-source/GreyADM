"""Secure Boot and MOK management module (native mokutil backend).

Wraps the installed mokutil (no replacement utility): status, enrolled /
pending listings, enrollment request (--import, native password prompt on
the terminal with the ncurses screen suspended) and post-reboot
verification (--test-key). Enrollment is conventional OK with explicit
confirmation only — AI OK never authorizes it. Read-only views are safe
on any machine; enrollment additionally requires UEFI firmware and
mokutil.
"""
from __future__ import annotations

import os
import re

from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, have, menu, message_box, run, text_input, confirm,
)

FP_RE = re.compile(r"^SHA1 Fingerprint:\s*([0-9A-Fa-f:]+)", re.M)
ISSUER_RE = re.compile(r"^\s*Issuer:\s*(.+)$", re.M)


def is_uefi() -> bool:
    return os.path.isdir("/sys/firmware/efi")


def parse_sb_state(text: str) -> str:
    t = text.strip()
    return t or "(unknown)"


def parse_mok_blocks(text: str) -> list[dict]:
    """mokutil --list-enrolled/--list-new output -> per-key dicts."""
    blocks = []
    for chunk in re.split(r"^\[key \d+\]\s*$", text, flags=re.M)[1:]:
        fp = FP_RE.search(chunk)
        iss = ISSUER_RE.search(chunk)
        blocks.append({"fingerprint": fp.group(1) if fp else "?",
                       "issuer": iss.group(1).strip() if iss else "?"})
    return blocks


def fingerprint_of(cert_path: str) -> str:
    rc, out, err = run(["openssl", "x509", "-inform", "der", "-noout",
                        "-fingerprint", "-in", cert_path], timeout=15)
    m = re.search(r"Fingerprint=([0-9A-Fa-f:]+)", out)
    return m.group(1) if m else ""


def cert_is_der(cert_path: str) -> bool:
    try:
        with open(cert_path, "rb") as f:
            head = f.read(64)
    except OSError:
        return False
    return b"-----BEGIN" not in head


def cert_details(cert_path: str) -> list[str]:
    rc, out, err = run(["openssl", "x509", "-inform", "der", "-noout",
                        "-subject", "-issuer", "-fingerprint", "-in",
                        cert_path], timeout=15)
    if rc != 0:
        return [f"ERROR reading certificate: {(err or out).strip()[:300]}"]
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def already_listed(fp: str, listing: str) -> bool:
    return bool(fp) and fp.lower() in listing.lower()


def parse_test_key(text: str) -> tuple[bool | None, str]:
    """mokutil --test-key output -> (enrolled|None, explanation).

    mokutil 0.6.x prints "<file> is (not) enrolled"; some versions print
    "test-key returned 0/1". Handle both.
    """
    low = text.lower()
    if re.search(r"is\s+not\s+enrolled", low):
        return False, "certificate is NOT enrolled (yet)"
    if re.search(r"\bis\s+enrolled\b", low):
        return True, "certificate is enrolled"
    if re.search(r"returned\s+0\b", text):
        return True, "certificate is enrolled"
    if re.search(r"returned\s+1\b", text):
        return False, "certificate is NOT enrolled (yet)"
    return None, text.strip()[:400] or "(no output)"


def _enroll(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    if not is_uefi():
        message_box(ctx.stdscr, "Enroll MOK",
                    ["No UEFI firmware detected (/sys/firmware/efi missing).",
                     "MOK management is not available on this system."],
                    colors_ok)
        return
    if not have("mokutil"):
        message_box(ctx.stdscr, "Enroll MOK",
                    ["mokutil is not installed.",
                     "Install the mokutil package and retry."], colors_ok)
        return
    rc, sbstate, _ = run(["mokutil", "--sb-state"], timeout=15)
    message_box(ctx.stdscr, "Secure Boot status",
                [parse_sb_state(sbstate)], colors_ok)
    cert = text_input(ctx.stdscr, "Certificate path (DER public cert):",
                      False, "", colors_ok)
    if not cert:
        return
    cert = os.path.expanduser(cert.strip())
    if not os.path.isfile(cert):
        message_box(ctx.stdscr, "Enroll MOK", [f"not a file: {cert}"],
                    colors_ok)
        return
    if not cert_is_der(cert):
        message_box(ctx.stdscr, "Enroll MOK",
                    [f"{cert} is not DER format (PEM header detected).",
                     "Convert with:",
                     f"  openssl x509 -inform pem -in {cert} "
                     "-outform der -out cert.der",
                     "Only public DER certificates are imported; private "
                     "keys must never be enrolled."], colors_ok)
        return
    rc, out, err = run(["openssl", "x509", "-inform", "der", "-noout",
                        "-in", cert], timeout=15)
    if rc != 0:
        message_box(ctx.stdscr, "Enroll MOK",
                    [f"not a valid DER certificate: {(err or out).strip()[:300]}"],
                    colors_ok)
        return
    details = cert_details(cert)
    fp = fingerprint_of(cert)
    rc_e, enrolled_list, _ = run(["mokutil", "--list-enrolled"], timeout=15)
    rc_n, pending_list, _ = run(["mokutil", "--list-new"], timeout=15)
    if already_listed(fp, enrolled_list):
        message_box(ctx.stdscr, "Enroll MOK",
                    details + ["", "This certificate is ALREADY ENROLLED."],
                    colors_ok)
        return
    if already_listed(fp, pending_list):
        message_box(ctx.stdscr, "Enroll MOK",
                    details + ["", "An enrollment request for this "
                                  "certificate is ALREADY PENDING "
                                  "(complete it in MokManager at next "
                                  "reboot)."], colors_ok)
        return
    message_box(ctx.stdscr, "Certificate",
                details + [f"SHA1 fingerprint: {fp}"], colors_ok)
    if not confirm(ctx.stdscr,
                   f"Request MOK enrollment for {cert}?\n"
                   "mokutil will prompt for a one-time password on the "
                   "terminal.", colors_ok):
        return
    # native mokutil password prompt: suspend ncurses, never capture input
    import subprocess
    curses.endwin()
    try:
        pw_rc = subprocess.call(["mokutil", "--import", cert])
    except OSError as e:
        curses.doupdate()
        curses.flushinp()
        message_box(ctx.stdscr, "Enroll MOK",
                    [f"ERROR running mokutil: {e}"], colors_ok)
        return
    curses.doupdate()
    curses.flushinp()
    if pw_rc != 0:
        message_box(ctx.stdscr, "Enroll MOK",
                    [f"mokutil --import failed (rc={pw_rc}); nothing was "
                     "requested. No password was recorded by STAdmin."],
                    colors_ok)
        return
    rc_n, pending_list, _ = run(["mokutil", "--list-new"], timeout=15)
    if already_listed(fp, pending_list):
        message_box(ctx.stdscr, "Enroll MOK",
                    details + ["", "OK: enrollment request is PENDING.",
                     "", "To complete it:",
                     "1. Reboot the machine (STAdmin never reboots for you).",
                     "2. In MokManager choose 'Enroll MOK' -> Continue ->",
                     "   enter the one-time password -> Yes -> reboot.",
                     "3. Afterwards re-check with 'Verify MOK Enrollment'."],
                    colors_ok)
    else:
        message_box(ctx.stdscr, "Enroll MOK",
                    details + ["", "mokutil exited 0 but the certificate is "
                                  "not listed as pending; check "
                                  "'List Pending Enrollments'."], colors_ok)


def _verify(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    if not have("mokutil"):
        message_box(ctx.stdscr, "Verify MOK",
                    ["mokutil is not installed."], colors_ok)
        return
    cert = text_input(ctx.stdscr, "Certificate path (DER):", False, "",
                      colors_ok)
    if not cert:
        return
    cert = os.path.expanduser(cert.strip())
    if not os.path.isfile(cert):
        message_box(ctx.stdscr, "Verify MOK", [f"not a file: {cert}"],
                    colors_ok)
        return
    rc, out, err = run(["mokutil", "--test-key", cert], timeout=20)
    enrolled, explanation = parse_test_key((out or "") + (err or ""))
    lines = [f"mokutil --test-key: rc={rc}", explanation]
    if enrolled is True:
        lines.append("The certificate is enrolled and active.")
    elif enrolled is False:
        lines.append("Not enrolled. If an import request was made, complete "
                     "it in MokManager at the next reboot (STAdmin never "
                     "reboots automatically).")
    message_box(ctx.stdscr, "Verify MOK enrollment", lines, colors_ok)


def run_mok(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        items = [("Secure Boot Status", "mokutil --sb-state"),
                 ("List Enrolled MOKs", "mokutil --list-enrolled"),
                 ("List Pending Enrollments", "mokutil --list-new"),
                 ("Enroll MOK", "request import (confirmed, native prompt)"),
                 ("Verify MOK Enrollment", "mokutil --test-key"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Secure Boot and MOK", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            if not have("mokutil"):
                message_box(ctx.stdscr, "Secure Boot",
                            ["mokutil is not installed."], colors_ok)
                continue
            rc, out, err = run(["mokutil", "--sb-state"], timeout=15)
            uefi = is_uefi()
            message_box(ctx.stdscr, "Secure Boot status",
                        [parse_sb_state(out or err),
                         f"UEFI firmware: {'present' if uefi else 'NOT detected'}"],
                        colors_ok)
        elif idx in (1, 2):
            if not have("mokutil"):
                message_box(ctx.stdscr, "MOK list",
                            ["mokutil is not installed."], colors_ok)
                continue
            flag = "--list-enrolled" if idx == 1 else "--list-new"
            rc, out, err = run(["mokutil", flag], timeout=15)
            blocks = parse_mok_blocks(out or "")
            if not blocks:
                message_box(ctx.stdscr, "MOK list",
                            [f"(no entries: {flag})", (err or "").strip()[:300]],
                            colors_ok)
                continue
            title = "Enrolled MOKs" if idx == 1 else "Pending enrollments"
            message_box(ctx.stdscr, title,
                        [f"[key {i}] {b['fingerprint']}" for i, b in
                         enumerate(blocks)] +
                        [""] + [b["issuer"] for b in blocks], colors_ok)
        elif idx == 3:
            _enroll(ctx)
        elif idx == 4:
            _verify(ctx)


register_module("mok", "Security", "Secure Boot and MOK",
                "mokutil-backed Secure Boot status, MOK listing and "
                "enrollment", run_mok)