"""Shared utility functions (no curses, no mutation unless called by helper)."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import time

DEFAULT_TIMEOUT = 15

# Standard system sbin dirs probed by have() when the session PATH does
# not yield the tool (restricted session PATHs — e.g. some openSUSE
# sessions — omit them; OE-1/D1). PATH check stays first; results are
# cached per binary name.
_SBIN_DIRS = ("/usr/sbin", "/sbin")
_HAVE_CACHE: dict[str, bool] = {}


def resolve_binary(binary: str) -> str:
    """Absolute path for `binary`, or the bare name when unresolvable.

    Session PATH first, then the standard sbin dirs — execution must
    match detection (OE-5: restricted session PATHs hide sbin-resident
    tools from shutil.which AND from bare-argv subprocess exec). Names
    containing a path separator pass through unchanged (explicit paths
    are the caller's responsibility). The child environment is NOT
    modified: explicit argv[0] resolution covers direct execution;
    injecting PATH entries into the child env would alter the tool's
    own subprocess semantics (documented choice, OE-5).
    """
    if os.path.sep in binary:
        return binary
    found = shutil.which(binary)
    if found is not None:
        return found
    for d in _SBIN_DIRS:
        cand = os.path.join(d, binary)
        if os.access(cand, os.X_OK):
            return cand
    return binary


def have(binary: str) -> bool:
    """True if `binary` is available for execution: session PATH first,
    then the standard system sbin dirs. Cached per binary name."""
    if binary in _HAVE_CACHE:
        return _HAVE_CACHE[binary]
    if os.path.sep in binary:
        ok = shutil.which(binary) is not None  # explicit path: which semantics
    else:
        ok = resolve_binary(binary) != binary
    _HAVE_CACHE[binary] = ok
    return ok


def have_any(*names: str) -> str:
    """First available binary among `names` (sbin-aware have(), OE-5), or
    '' when none is available. Distribution-name-portable tool selection
    for ops that must span naming families (e.g. Debian grub-set-default
    vs Fedora/openSUSE grub2-set-default; TW-002). Call order is the
    preference order — put the historically-first name first so existing
    distro behaviour stays byte-identical."""
    for n in names:
        if have(n):
            return n
    return ""


def run(argv: list[str], timeout: int = DEFAULT_TIMEOUT, input_text: str | None = None,
        env: dict | None = None, cwd: str | None = None,
        stdout_file: str | None = None) -> tuple[int, str, str]:
    """Run a command without a shell. Returns (returncode, stdout, stderr).

    With stdout_file, output is written to the file (appended when it exists)
    and stdout is returned empty.
    """
    argv = list(argv)
    argv[0] = resolve_binary(argv[0])  # OE-5: execution matches detection
    try:
        e = dict(os.environ)
        if env:
            e.update(env)
        out_fp = None
        if stdout_file:
            os.makedirs(os.path.dirname(os.path.abspath(stdout_file)) or ".", exist_ok=True)
            out_fp = open(stdout_file, "ab")
        try:
            # capture_output and an explicit stdout/stderr cannot be combined
            # (ValueError on Python >= 3.10.1), so pick one form per branch.
            if out_fp:
                p = subprocess.run(
                    argv, stdout=out_fp, stderr=subprocess.PIPE,
                    text=True, timeout=timeout,
                    input=input_text, check=False, env=e, cwd=cwd,
                )
            else:
                p = subprocess.run(
                    argv, capture_output=True,
                    text=True, timeout=timeout,
                    input=input_text, check=False, env=e, cwd=cwd,
                )
        finally:
            if out_fp:
                out_fp.close()
        return p.returncode, p.stdout or "", p.stderr or ""
    except FileNotFoundError:
        return 127, "", f"binary not found: {argv[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s: {' '.join(argv)}"
    except OSError as e:
        return 126, "", str(e)


def safe_read(path: str, default: str = "") -> str:
    try:
        with open(path, "r", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def safe_read_bytes(path: str, default: bytes = b"") -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return default


def first_line(text: str, default: str = "") -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()
    return default


def fmt_bytes(n, precision: int = 1) -> str:
    if n is None or n == "":
        return "-"
    try:
        n = float(n)
    except (TypeError, ValueError):
        return str(n)
    neg = n < 0
    n = abs(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB"):
        if n < 1024 or unit == "EiB":
            if unit == "B":
                s = f"{int(n)} B"
            else:
                s = f"{n:.{precision}f} {unit}"
            return ("-" + s) if neg else s
        n /= 1024
    return str(n)


_SIZE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGTPE]?)(?:i?B)?\s*$", re.I)


def parse_size(text: str) -> int | None:
    """Parse sizes like 10G, 512MiB, 1.5T into bytes."""
    if isinstance(text, int):
        return text
    m = _SIZE_RE.match(str(text or ""))
    if not m:
        return None
    value = float(m.group(1))
    unit = (m.group(2) or "").upper()
    scale = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4,
             "P": 1024**5, "E": 1024**6}[unit]
    return int(value * scale)


def human_bytes_arg(n: int) -> str:
    """Format a byte integer for tools that accept K/M/G/T suffixes."""
    n = int(n)
    for unit, div in (("T", 1024**4), ("G", 1024**3), ("M", 1024**2), ("K", 1024)):
        if n >= div and n % div == 0:
            return f"{n // div}{unit}"
    return f"{n}B"


def atomic_write(path: str, content: str | bytes, mode: int | None = None,
                 backup_dir: str | None = None) -> str | None:
    """Atomically write a file, optionally keeping a timestamped backup.

    Returns the backup path (or None). Caller must be privileged for system paths.
    """
    data = content.encode() if isinstance(content, str) else content
    backup = None
    if backup_dir and os.path.exists(path):
        try:
            os.makedirs(backup_dir, exist_ok=True)
            base = os.path.basename(path)
            backup = os.path.join(backup_dir, f"{base}.{time.strftime('%Y%m%d-%H%M%S')}")
            with open(path, "rb") as src, open(backup, "wb") as dst:
                shutil.copyfileobj(src, dst)
            try:
                os.chmod(backup, 0o600)
            except OSError:
                pass
        except OSError:
            backup = None
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.greyadm.{os.getpid()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        elif os.path.exists(path):
            try:
                os.chmod(tmp, os.stat(path).st_mode & 0o7777)
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return backup


# --- validation helpers used by helper and modules ---

# Superset of the Debian lowercase policy: Fedora package names carry
# uppercase (perl-IO-Socket-SSL) and underscores (kernel_core).  Debian
# names still match; the extra characters are simply permitted.
PACKAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+.:~_-]*$")
UNIT_RE = re.compile(r"^[A-Za-z0-9@:._\\-]+$")
IFACE_RE = re.compile(r"^[A-Za-z0-9_.:@-]{1,32}$")
DEVICE_RE = re.compile(r"^(/dev/[A-Za-z0-9_./-]+)$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:+-]{0,63}$")
USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
GROUP_RE = USER_RE
MOUNT_RE = re.compile(r"^/[A-Za-z0-9_./@+-]*$")
HOSTNAME_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
KEY_RE = re.compile(r"^[A-Za-z0-9_.:/-]+$")


class ValidationError(ValueError):
    pass


def v_req(args: dict, key: str, maxlen: int = 512) -> str:
    value = args.get(key)
    if value is None or str(value) == "":
        raise ValidationError(f"missing required argument: {key}")
    s = str(value)
    if "\n" in s or "\r" in s or "\x00" in s:
        raise ValidationError(f"argument {key} contains control characters")
    if len(s) > maxlen:
        raise ValidationError(f"argument {key} too long")
    return s


def v_opt(args: dict, key: str, default: str = "", maxlen: int = 512) -> str:
    value = args.get(key)
    if value is None:
        return default
    s = str(value)
    if "\n" in s or "\r" in s or "\x00" in s:
        raise ValidationError(f"argument {key} contains control characters")
    if len(s) > maxlen:
        raise ValidationError(f"argument {key} too long")
    return s


def v_package(value: str) -> str:
    if not value or not PACKAGE_RE.match(value):
        raise ValidationError(f"invalid package name: {value!r}")
    return value


def v_package_list(values) -> list[str]:
    if isinstance(values, str):
        values = [x for x in re.split(r"[,\s]+", values) if x]
    if not isinstance(values, list) or not values:
        raise ValidationError("package list must be non-empty")
    if len(values) > 200:
        raise ValidationError("too many packages in one operation")
    return [v_package(str(v)) for v in values]


def v_unit(value: str) -> str:
    if not value or not UNIT_RE.match(value):
        raise ValidationError(f"invalid systemd unit name: {value!r}")
    return value


def v_iface(value: str) -> str:
    if not value or not IFACE_RE.match(value):
        raise ValidationError(f"invalid interface/connection name: {value!r}")
    return value


def v_device(value: str) -> str:
    if not value or not DEVICE_RE.match(value):
        raise ValidationError(f"invalid device path: {value!r}")
    if any(p in (".", "..") for p in value.split("/")):
        raise ValidationError(f"invalid device path (relative component): {value!r}")
    return value


def v_name(value: str, what: str = "name") -> str:
    if not value or not NAME_RE.match(value):
        raise ValidationError(f"invalid {what}: {value!r}")
    return value


def v_user(value: str) -> str:
    if not value or not USER_RE.match(value):
        raise ValidationError(f"invalid user/group name: {value!r}")
    return value


def v_mountpoint(value: str) -> str:
    if not value or not MOUNT_RE.match(value):
        raise ValidationError(f"invalid mount point: {value!r}")
    if any(p in (".", "..") for p in value.split("/")):
        raise ValidationError(f"invalid mount point (relative component): {value!r}")
    return value


def v_hostname(value: str) -> str:
    if not value or not HOSTNAME_RE.match(value) or len(value) > 63:
        raise ValidationError(f"invalid hostname: {value!r}")
    return value


def v_choice(value: str, allowed, what: str = "value") -> str:
    if value not in allowed:
        raise ValidationError(f"invalid {what}: {value!r} (allowed: {', '.join(map(str, allowed))})")
    return value


def v_int(value, what: str = "value", minv: int | None = None,
          maxv: int | None = None) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{what} must be an integer: {value!r}")
    if minv is not None and n < minv:
        raise ValidationError(f"{what} must be >= {minv}")
    if maxv is not None and n > maxv:
        raise ValidationError(f"{what} must be <= {maxv}")
    return n


def v_no_shell_meta(value: str, what: str = "value") -> str:
    if any(ch in value for ch in "\n\r\x00;$`|&<>"):
        raise ValidationError(f"{what} contains forbidden characters")
    return value


def shlex_join(argv: list[str]) -> str:
    return " ".join(shlex.quote(a) for a in argv)
