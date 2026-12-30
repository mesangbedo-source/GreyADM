"""Prepare-only (no package mutation) tests for the dnf/rpm package ops.

Mirrors the apt op surface (F45-D02 follow-up: dnf backend for the
software module).  Verifies argv construction, validation rejections,
irreversible flags, backend routing in the software module, and the
Debian-compat guarantees: op_apt_* argv unchanged, run_helper default
timeout unchanged, PACKAGE_RE a strict superset.  Nothing here executes
a transaction — prepare() only.
"""
from __future__ import annotations

import inspect
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import ops as opsmod  # noqa: E402
from greyadm.core.util import ValidationError, v_package  # noqa: E402

DNF_OPS = ["dnf_install", "dnf_remove", "dnf_purge", "dnf_upgrade",
           "dnf_autoremove", "dnf_clean", "dnf_hold", "dnf_unhold",
           "dnf_makecache", "dnf_mark_manual", "dnf_mark_auto"]


def _prep(op: str, args: dict):
    return opsmod.prepare(op, args)


def _argv(prep) -> list:
    return list(prep.actions[0].argv)


class DnfOpRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_all_dnf_ops_registered(self):
        for op in DNF_OPS:
            self.assertIn(op, opsmod.REGISTRY, f"{op} not registered")

    def test_apt_ops_unchanged(self):
        # Debian compatibility guard: the apt surface must stay byte-identical.
        p = _prep("apt_install", {"packages": "bash"})
        self.assertEqual(_argv(p),
                         ["apt-get", "install", "-y", "--no-install-recommends", "bash"])
        p = _prep("apt_hold", {"packages": "bash"})
        self.assertEqual(_argv(p), ["apt-mark", "hold", "bash"])


class DnfInstallRemoveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_install_argv(self):
        p = _prep("dnf_install", {"packages": ["bash", "whois"]})
        self.assertEqual(_argv(p), ["dnf", "install", "-y", "bash", "whois"])
        self.assertEqual(p.actions[0].env, {"LC_ALL": "C"})
        self.assertIn("dnf remove", p.rollback_hint)

    def test_install_comma_string(self):
        p = _prep("dnf_install", {"packages": "bash,whois"})
        self.assertEqual(_argv(p)[-2:], ["bash", "whois"])

    def test_install_allow_downgrade(self):
        p = _prep("dnf_install", {"packages": ["bash"], "allow_downgrade": True})
        self.assertIn("--allow-downgrade", _argv(p))

    def test_install_empty_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("dnf_install", {"packages": []})

    def test_install_invalid_name_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("dnf_install", {"packages": ["rm -rf /"]})

    def test_install_too_many_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("dnf_install", {"packages": [f"pkg{i}" for i in range(201)]})

    def test_remove_argv(self):
        p = _prep("dnf_remove", {"packages": ["bash"]})
        self.assertEqual(_argv(p), ["dnf", "remove", "-y", "bash"])
        self.assertIn("dnf install", p.rollback_hint)

    def test_purge_is_irreversible_with_warning(self):
        p = _prep("dnf_purge", {"packages": ["bash"]})
        self.assertTrue(p.irreversible)
        self.assertTrue(p.warnings, "purge must carry the rpm semantic warning")
        self.assertEqual(_argv(p), ["dnf", "remove", "-y", "bash"])


class DnfUpgradeCleanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_upgrade_all(self):
        p = _prep("dnf_upgrade", {})
        self.assertEqual(_argv(p), ["dnf", "upgrade", "-y"])

    def test_upgrade_specific(self):
        p = _prep("dnf_upgrade", {"packages": "bash"})
        self.assertEqual(_argv(p), ["dnf", "upgrade", "-y", "bash"])

    def test_autoremove(self):
        p = _prep("dnf_autoremove", {})
        self.assertEqual(_argv(p), ["dnf", "autoremove", "-y"])

    def test_clean_action_mapping(self):
        self.assertEqual(_argv(_prep("dnf_clean", {"action": "clean"})),
                         ["dnf", "clean", "all"])
        self.assertEqual(_argv(_prep("dnf_clean", {"action": "autoclean"})),
                         ["dnf", "clean", "packages"])
        self.assertEqual(_argv(_prep("dnf_clean", {})),
                         ["dnf", "clean", "all"])

    def test_clean_bad_action_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("dnf_clean", {"action": "purge-everything"})


class DnfHoldMarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_hold_unhold_versionlock(self):
        self.assertEqual(_argv(_prep("dnf_hold", {"packages": ["bash"]})),
                         ["dnf", "versionlock", "add", "bash"])
        self.assertEqual(_argv(_prep("dnf_unhold", {"packages": ["bash"]})),
                         ["dnf", "versionlock", "delete", "bash"])

    def test_mark_manual_auto(self):
        self.assertEqual(_argv(_prep("dnf_mark_manual", {"packages": ["bash"]})),
                         ["dnf", "mark", "user", "bash"])
        self.assertEqual(_argv(_prep("dnf_mark_auto", {"packages": ["bash"]})),
                         ["dnf", "mark", "dependency", "bash"])

    def test_makecache(self):
        self.assertEqual(_argv(_prep("dnf_makecache", {})),
                         ["dnf", "makecache"])


class PackageNameCompatTests(unittest.TestCase):
    """PACKAGE_RE must stay a strict superset: Debian names unchanged,
    Fedora names with uppercase/underscore (perl-IO-Socket-SSL) accepted."""

    def test_debian_names_unchanged(self):
        for name in ("bash", "libssl3", "gstreamer1.0-plugins-good",
                     "python3.11", "libaio1"):
            self.assertEqual(v_package(name), name)

    def test_fedora_names_accepted(self):
        for name in ("perl-IO-Socket-SSL", "kernel_core", "abrt-addon-ccpp",
                     "gstreamer1-plugins-base", "ffmpeg-free"):
            self.assertEqual(v_package(name), name)


class HelperTimeoutTests(unittest.TestCase):
    def test_run_helper_default_timeout_unchanged(self):
        from greyadm.core import execute
        sig = inspect.signature(execute.run_helper)
        self.assertIn("timeout", sig.parameters)
        self.assertEqual(sig.parameters["timeout"].default, 120)

    def test_dnf_transaction_ops_have_extended_client_wait(self):
        from greyadm.modules import base
        overrides = getattr(base, "OP_TIMEOUT_OVERRIDES", None)
        self.assertIsNotNone(overrides, "base.OP_TIMEOUT_OVERRIDES missing")
        for op in ("dnf_install", "dnf_upgrade", "dnf_remove"):
            self.assertGreaterEqual(overrides[op], 300)
        self.assertGreaterEqual(overrides.get("dnf_makecache", 0), 150)
        # apt ops keep the default client wait
        for op in ("apt_install", "apt_upgrade", "apt_remove"):
            self.assertNotIn(op, overrides)


class SoftwareModuleRoutingTests(unittest.TestCase):
    """The software module must route every apt op it offers through
    _OP_ROUTE when the rpm backend is active."""

    APT_OPS_USED = ["apt_install", "apt_remove", "apt_purge", "apt_hold",
                    "apt_unhold", "apt_update", "apt_upgrade", "apt_clean"]

    def test_route_map_covers_module_ops(self):
        from greyadm.modules import software
        route = getattr(software, "_OP_ROUTE", None)
        self.assertIsNotNone(route, "software._OP_ROUTE missing")
        opsmod.load_operations()
        for apt_op in self.APT_OPS_USED:
            self.assertIn(apt_op, route)
            self.assertIn(route[apt_op], opsmod.REGISTRY)

    @mock.patch("greyadm.modules.software._pkg_backend", return_value="rpm")
    def test_op_for_routes_on_rpm(self, _mock):
        from greyadm.modules import software
        self.assertEqual(software._op_for("apt_install"), "dnf_install")
        self.assertEqual(software._op_for("apt_clean"), "dnf_clean")

    @mock.patch("greyadm.modules.software._pkg_backend", return_value="apt")
    def test_op_for_passthrough_on_apt(self, _mock):
        from greyadm.modules import software
        self.assertEqual(software._op_for("apt_install"), "apt_install")

    def test_pkg_backend_selection(self):
        from greyadm.modules import software
        # OBS-1: the apt-import premise is host-dependent — .78's venv has
        # system-site-packages + python3-apt, so `import apt` succeeds
        # there and _pkg_backend() correctly returns "apt" before any
        # tooling check.  Control sys.modules['apt'] so BOTH selection
        # branches are exercised deterministically on every host: a None
        # entry blocks the import (ImportError), a module object satisfies
        # it.  Selection is still verified for each backend family.
        with mock.patch.dict(sys.modules, {"apt": None}):
            # apt blocked -> tooling-based selection
            with mock.patch.object(software, "have",
                                   side_effect=lambda b: b == "rpm"):
                self.assertEqual(software._pkg_backend(), "rpm")
            with mock.patch.object(software, "have",
                                   side_effect=lambda b: b == "dpkg-query"):
                self.assertEqual(software._pkg_backend(), "apt")
            with mock.patch.object(software, "have", return_value=False):
                self.assertEqual(software._pkg_backend(), "none")
        with mock.patch.dict(sys.modules, {"apt": mock.MagicMock()}):
            # apt importable -> selected first, whatever the tooling says
            with mock.patch.object(software, "have",
                                   side_effect=lambda b: b == "rpm"):
                self.assertEqual(software._pkg_backend(), "apt")
            with mock.patch.object(software, "have", return_value=False):
                self.assertEqual(software._pkg_backend(), "apt")


class CodecAndRepoBranchTests(unittest.TestCase):
    def test_codec_packages_fedora_branch(self):
        from greyadm.modules.software import codec_packages
        pkgs = codec_packages("fedora")
        self.assertIn("gstreamer1-plugins-base", pkgs)
        self.assertIn("ffmpeg-free", pkgs)
        # Debian-only packages must not leak into the Fedora set
        self.assertNotIn("libavcodec-extra", pkgs)
        self.assertNotIn("ubuntu-restricted-extras", pkgs)
        # the Ubuntu branch keeps its extras package
        self.assertIn("ubuntu-restricted-extras", codec_packages("ubuntu"))

    def test_repo_list_matches_backend(self):
        import glob
        from greyadm.modules import software
        backend = software._pkg_backend()
        repos = software._repo_list(software.ModuleContext(None))
        paths = [r["path"] for r in repos]
        if backend == "rpm":
            self.assertTrue(all(p.startswith("/etc/yum.repos.d/") for p in paths),
                            f"rpm backend must list yum.repos.d: {paths}")
            if glob.glob("/etc/yum.repos.d/*.repo"):
                self.assertTrue(paths, "yum.repos.d has .repo files but list is empty")
        else:
            self.assertTrue(all(p.startswith("/etc/apt/") for p in paths),
                            f"apt backend must list apt sources: {paths}")


class RpmInstallLocalTests(unittest.TestCase):
    """rpm_install_local mirrors dpkg_install_local (.rpm validation,
    dnf install argv); the dpkg op stays byte-identical on Debian."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_argv_and_env(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".rpm") as tf:
            p = _prep("rpm_install_local", {"path": tf.name})
            self.assertEqual(_argv(p), ["dnf", "install", "-y", tf.name])
            self.assertEqual(p.actions[0].env, {"LC_ALL": "C"})

    def test_rejects_bad_paths(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".rpm") as tf:
            for bad in ("relative.rpm", tf.name + ".deb",
                        "/nonexistent/greyadm-test.rpm", "/tmp/../etc/passwd.rpm"):
                with self.assertRaises(ValidationError, msg=bad):
                    _prep("rpm_install_local", {"path": bad})

    def test_dpkg_install_local_unchanged(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".deb") as tf:
            p = _prep("dpkg_install_local", {"path": tf.name})
            self.assertEqual(_argv(p), ["apt-get", "install", "-y", tf.name])
        with self.assertRaises(ValidationError):
            _prep("dpkg_install_local", {"path": "/tmp/x.rpm"})


class AiRoutingTests(unittest.TestCase):
    """AI-driven flows (ai_deps/ai_kernel/ai_updates) must route through
    backend selection: Debian lists byte-identical, rpm hosts get dnf."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def _backend(self, name):
        from greyadm.modules import software
        return mock.patch.object(software, "_pkg_backend", return_value=name)

    def test_ai_deps_lists(self):
        from greyadm.modules import ai_deps
        self.assertEqual(ai_deps.DEPS_OPS,
                         ["apt_repair", "apt_install", "dpkg_configure"])
        self.assertEqual(sorted(ai_deps.DESTRUCTIVE_OPS),
                         ["apt_purge", "apt_remove", "dnf_purge", "dnf_remove"])
        with self._backend("apt"):
            self.assertEqual(ai_deps._deps_ops(), ai_deps.DEPS_OPS)
        with self._backend("rpm"):
            self.assertEqual(ai_deps._deps_ops(), ai_deps.DNF_DEPS_OPS)
            for op in ai_deps.DNF_DEPS_OPS:
                self.assertIn(op, opsmod.REGISTRY)

    def test_ai_updates_lists(self):
        from greyadm.modules import ai_updates
        self.assertEqual(ai_updates.APT_OPS,
                         ["apt_update", "apt_upgrade", "apt_install",
                          "apt_repair", "dpkg_configure", "apt_hold",
                          "apt_unhold"])
        with self._backend("apt"):
            self.assertEqual(ai_updates._upd_ops(), ai_updates.APT_OPS)
        with self._backend("rpm"):
            self.assertEqual(ai_updates._upd_ops(), ai_updates.DNF_UPDATES_OPS)
            for op in ai_updates.DNF_UPDATES_OPS:
                self.assertIn(op, opsmod.REGISTRY)

    def test_ai_kernel_helpers(self):
        from greyadm.modules import ai_kernel
        self.assertEqual(ai_kernel.BUILD_DEPS,
                         ["build-essential", "flex", "bison", "libssl-dev",
                          "libelf-dev", "bc", "kmod", "cpio", "fakeroot",
                          "rsync"])
        with self._backend("apt"):
            self.assertEqual(ai_kernel._build_deps(), ai_kernel.BUILD_DEPS)
            self.assertEqual(ai_kernel._pkg_check_cmd("bc"), ["dpkg", "-s", "bc"])
            self.assertEqual(ai_kernel._pkg_target(), "bindeb-pkg")
            self.assertEqual(ai_kernel._pkg_glob(), "*.deb")
        with self._backend("rpm"):
            self.assertEqual(ai_kernel._build_deps(), ai_kernel.BUILD_DEPS_RPM)
            self.assertEqual(ai_kernel._pkg_check_cmd("bc"), ["rpm", "-q", "bc"])
            self.assertEqual(ai_kernel._pkg_target(), "rpm-pkg")
            self.assertEqual(ai_kernel._pkg_glob(), "*.rpm")


class InitramfsDracutTests(unittest.TestCase):
    """initramfs_update_dracut is the rpm-host analog of the Debian-only
    initramfs_update (update-initramfs); the Debian op stays byte-identical."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_regenerate_all(self):
        p = _prep("initramfs_update_dracut", {})
        self.assertEqual(_argv(p), ["dracut", "--regenerate-all", "-f"])

    def test_specific_kernel(self):
        p = _prep("initramfs_update_dracut", {"kernel": "6.8.0-1.fc45.x86_64"})
        self.assertEqual(_argv(p), ["dracut", "-f", "--kver", "6.8.0-1.fc45.x86_64"])

    def test_invalid_kernel_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("initramfs_update_dracut", {"kernel": "x; rm -rf /"})

    def test_debian_op_unchanged(self):
        self.assertEqual(_argv(_prep("initramfs_update", {})),
                         ["update-initramfs", "-u", "-k", "all"])
        self.assertEqual(_argv(_prep("initramfs_update", {"kernel": "6.8.0"})),
                         ["update-initramfs", "-u", "-k", "6.8.0"])

    def test_route_and_op_for(self):
        from greyadm.modules import software
        self.assertEqual(software._OP_ROUTE["initramfs_update"],
                         "initramfs_update_dracut")
        self.assertIn("initramfs_update_dracut", opsmod.REGISTRY)
        with mock.patch.object(software, "_pkg_backend", return_value="rpm"):
            self.assertEqual(software._op_for("initramfs_update"),
                             "initramfs_update_dracut")
        with mock.patch.object(software, "_pkg_backend", return_value="apt"):
            self.assertEqual(software._op_for("initramfs_update"),
                             "initramfs_update")

    def test_bootloader_imports_clean(self):
        # bootloader routes through software._op_for; import must not cycle.
        from greyadm.modules import bootloader  # noqa: F401


class DnfProxyTests(unittest.TestCase):
    """dnf_proxy_set/remove are the rpm equivalents of the APT proxy ops
    (F45-D05): proxy= line in /etc/dnf/dnf.conf; apt ops byte-identical."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_set_writes_proxy_line(self):
        p = _prep("dnf_proxy_set", {"url": "http://prox.example:3128"})
        edit = p.actions[0]
        self.assertEqual(edit.path, "/etc/dnf/dnf.conf")
        content = edit.content if isinstance(edit.content, str) \
            else edit.content.decode()
        lines = [l for l in content.splitlines() if l.strip().startswith("proxy=")]
        self.assertEqual(lines, ["proxy=http://prox.example:3128"])

    def test_set_invalid_url_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("dnf_proxy_set", {"url": "http://exa mple:3128"})

    def test_remove_host_adaptive(self):
        conf = "/etc/dnf/dnf.conf"
        try:
            old = open(conf, errors="replace").read()
        except OSError:
            old = ""
        has_proxy = any(l.strip().startswith("proxy=")
                        and not l.strip().startswith("#")
                        for l in old.splitlines())
        if has_proxy:
            p = _prep("dnf_proxy_remove", {})
            content = p.actions[0].content
            content = content if isinstance(content, str) else content.decode()
            self.assertFalse(any(l.strip().startswith("proxy=")
                                 for l in content.splitlines()))
        else:
            with self.assertRaises(ValidationError):
                _prep("dnf_proxy_remove", {})

    def test_apt_ops_unchanged(self):
        p = _prep("apt_proxy_set", {"url": "http://prox.example:3128"})
        edit = p.actions[0]
        self.assertEqual(edit.path, "/etc/apt/apt.conf.d/99greyadm-proxy")
        content = edit.content if isinstance(edit.content, str) \
            else edit.content.decode()
        self.assertIn('Acquire::http::Proxy "http://prox.example:3128";', content)
        self.assertIn('Acquire::https::Proxy "http://prox.example:3128";', content)

    def test_route_and_op_for(self):
        from greyadm.modules import software
        self.assertEqual(software._OP_ROUTE["apt_proxy_set"], "dnf_proxy_set")
        self.assertEqual(software._OP_ROUTE["apt_proxy_remove"],
                         "dnf_proxy_remove")
        with mock.patch.object(software, "_pkg_backend", return_value="rpm"):
            self.assertEqual(software._op_for("apt_proxy_set"), "dnf_proxy_set")
        with mock.patch.object(software, "_pkg_backend", return_value="apt"):
            self.assertEqual(software._op_for("apt_proxy_set"), "apt_proxy_set")


class RepoGpgIntegrityTests(unittest.TestCase):
    """verify_repo_gpg (F45-D06): read-only rpm-host repo GPG inventory
    with injectable paths; the apt path stays byte-identical."""

    def _fixture(self, td, repos, conf="gpgcheck=0\n"):
        import tempfile
        d = os.path.join(td, "repos")
        os.makedirs(d, exist_ok=True)
        paths = []
        for name, content in repos.items():
            p = os.path.join(d, name)
            open(p, "w").write(content)
            paths.append(p)
        cpath = os.path.join(td, "dnf.conf")
        open(cpath, "w").write(conf)
        return os.path.join(d, "*.repo"), cpath

    def test_gpgcheck_on_with_key(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            key = os.path.join(td, "RPM-GPG-KEY-TEST")
            open(key, "w").write("fake")
            g, c = self._fixture(td, {"test.repo":
                "[test]\ngpgcheck=1\ngpgkey=file://" + key + "\n"})
            from greyadm.modules.integrity import verify_repo_gpg
            lines = verify_repo_gpg(repos_glob=g, conf_path=c)
            self.assertTrue(any(l.startswith("OK: [test]") and
                                "gpgcheck=on" in l and "key present" in l
                                for l in lines), lines)
            self.assertTrue(any(l.startswith("summary: 1/1") for l in lines),
                            lines)

    def test_gpgcheck_off_and_missing_key(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            g, c = self._fixture(td, {
                "off.repo": "[off]\ngpgcheck=0\n",
                "nokey.repo": "[nokey]\ngpgcheck=1\ngpgkey=file:///nonexistent-greyadm-key\n",
            })
            from greyadm.modules.integrity import verify_repo_gpg
            lines = verify_repo_gpg(repos_glob=g, conf_path=c)
            self.assertTrue(any(l.startswith("UNVERIFIED: [off]") and
                                "gpgcheck=off" in l for l in lines), lines)
            self.assertTrue(any("KEY FILE MISSING" in l for l in lines), lines)
            self.assertTrue(any(l.startswith("summary: 0/2") for l in lines),
                            lines)

    def test_default_gpgcheck_from_conf(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            g, c = self._fixture(td, {"d.repo": "[d]\n"}, conf="gpgcheck=1\n")
            from greyadm.modules.integrity import verify_repo_gpg
            lines = verify_repo_gpg(repos_glob=g, conf_path=c)
            self.assertTrue(any(l.startswith("OK: [d]") and
                                "gpgcheck=on" in l for l in lines), lines)


class GrubCmdTests(unittest.TestCase):
    """_grub_cmd tooling detection (F45-D07; TW-003: detection is now the
    sbin-aware util.have, not raw shutil.which, so a restricted session
    PATH cannot hide the distro tool from the preview) and backend-aware
    rollback hints (F45-D08); the Debian update-grub path stays
    byte-identical."""

    def _cmd(self, have_map, grub2_dir=False):
        from greyadm.core import ops_system
        with mock.patch.object(ops_system, "have",
                               side_effect=lambda b: have_map.get(b, False)), \
             mock.patch.object(ops_system.os.path, "isdir",
                               return_value=grub2_dir):
            return ops_system._grub_cmd()

    def test_update_grub_preferred(self):
        self.assertEqual(self._cmd({"update-grub": True}),
                         ["update-grub"])

    def test_grub2_mkconfig(self):
        self.assertEqual(self._cmd({"grub2-mkconfig": True}),
                         ["grub2-mkconfig", "-o", "/boot/grub2/grub.cfg"])

    def test_generic_mkconfig_grub2_dir(self):
        self.assertEqual(self._cmd({}, grub2_dir=True),
                         ["grub-mkconfig", "-o", "/boot/grub2/grub.cfg"])

    def test_generic_mkconfig_debian_dir(self):
        self.assertEqual(self._cmd({}, grub2_dir=False),
                         ["grub-mkconfig", "-o", "/boot/grub/grub.cfg"])

    def test_tw003_restricted_path_preview_names_real_tool(self):
        """TW-003 regression: on openSUSE the tool lives in /usr/sbin —
        have() is sbin-aware, so detection succeeds even when the session
        PATH hides sbin (the old shutil.which preview showed the
        nonexistent grub-mkconfig fallback)."""
        from greyadm.core import ops_system
        from greyadm.core import util as utilmod
        # have() resolves grub2-mkconfig via sbin probing even with
        # which() blind to sbin dirs (cache cleared around the probe).
        utilmod._HAVE_CACHE.pop("grub2-mkconfig", None)
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(
                 utilmod.os, "access",
                 side_effect=lambda p, m: p == "/usr/sbin/grub2-mkconfig"):
            self.assertTrue(utilmod.have("grub2-mkconfig"))
        utilmod._HAVE_CACHE.pop("grub2-mkconfig", None)
        # _grub_cmd keys off have(), not shutil.which.
        with mock.patch.object(ops_system, "have",
                               side_effect=lambda b: b == "grub2-mkconfig"), \
             mock.patch.object(ops_system.os.path, "isdir", return_value=True):
            self.assertEqual(ops_system._grub_cmd(),
                             ["grub2-mkconfig", "-o", "/boot/grub2/grub.cfg"])

class GrubEntryToolTests(unittest.TestCase):
    """TW-002: grub_default_entry / grub_reboot_once must resolve the
    distro's tool names — Debian bare names first (byte-identical), then
    the Fedora/openSUSE grub2-* names — with the distro-named grubenv
    editor as fallback, and fail fast (ValidationError) when no GRUB tool
    exists at all (the old silent fallback named grub-editenv, which does
    not exist on openSUSE/Fedora: runtime "binary not found")."""

    def _run(self, present, op, entry="x", grub2_dir=True):
        from greyadm.core import ops_system

        def fake_have_any(*names):
            for n in names:
                if n in present:
                    return n
            return ""

        with mock.patch.object(ops_system, "have_any",
                               side_effect=fake_have_any), \
             mock.patch.object(ops_system.os.path, "isdir",
                               return_value=grub2_dir):
            fn = (ops_system.op_grub_default_entry if op == "default"
                  else ops_system.op_grub_reboot_once)
            return _argv(fn({"entry": entry}))

    def test_debian_bare_names_preferred(self):
        # Debian family: bare names exist -> byte-identical to pre-TW-002.
        present = {"grub-set-default", "grub-reboot", "grub-editenv"}
        self.assertEqual(self._run(present, "default"),
                         ["grub-set-default", "x"])
        self.assertEqual(self._run(present, "reboot"),
                         ["grub-reboot", "x"])

    def test_opensuse_fedora_grub2_names(self):
        # openSUSE/Fedora: only grub2-* names exist (verified on host:
        # /usr/sbin/grub2-set-default, /usr/sbin/grub2-reboot,
        # /usr/bin/grub2-editenv).
        present = {"grub2-set-default", "grub2-reboot", "grub2-editenv"}
        self.assertEqual(self._run(present, "default"),
                         ["grub2-set-default", "x"])
        self.assertEqual(self._run(present, "reboot"),
                         ["grub2-reboot", "x"])

    def test_editenv_fallback_bare_name(self):
        # B relay (F45-D07): the grubenv fallback follows the same
        # /boot/grub2 vs /boot/grub detection as grub.cfg.
        present = {"grub-editenv"}
        self.assertEqual(self._run(present, "default"),
                         ["grub-editenv", "/boot/grub2/grubenv", "set",
                          "saved_entry=x"])
        self.assertEqual(self._run(present, "reboot"),
                         ["grub-editenv", "/boot/grub2/grubenv", "set",
                          "next_entry=x"])
        self.assertEqual(self._run(present, "default", grub2_dir=False),
                         ["grub-editenv", "/boot/grub/grubenv", "set",
                          "saved_entry=x"])

    def test_editenv_fallback_grub2_name(self):
        present = {"grub2-editenv"}
        self.assertEqual(self._run(present, "default"),
                         ["grub2-editenv", "/boot/grub2/grubenv", "set",
                          "saved_entry=x"])
        self.assertEqual(self._run(present, "reboot"),
                         ["grub2-editenv", "/boot/grub2/grubenv", "set",
                          "next_entry=x"])

    def test_no_grub_tool_raises_validation_error(self):
        # Fail fast at prepare time instead of executing a missing binary.
        from greyadm.core.util import ValidationError
        for op in ("default", "reboot"):
            with self.assertRaises(ValidationError):
                self._run(set(), op)

    def test_native_host_prepared_tool_exists(self):
        """NATIVE: whatever this host has, the prepared tool must exist
        (skips when the host has no GRUB tooling at all)."""
        from greyadm.core import ops_system
        from greyadm.core.util import have
        names = ("grub-set-default", "grub2-set-default", "grub-reboot",
                 "grub2-reboot", "grub-editenv", "grub2-editenv")
        if not any(have(n) for n in names):
            self.skipTest("no GRUB tooling on host")
        for fn in (ops_system.op_grub_default_entry,
                   ops_system.op_grub_reboot_once):
            p = fn({"entry": "test"})
            self.assertTrue(have(p.actions[0].argv[0]),
                            f"{fn.__name__} prepared a missing binary: "
                            f"{p.actions[0].argv[0]}")


class GrubRollbackHintTests(unittest.TestCase):
    """F45-D08: rollback hints name the backend's regeneration tool;
    the Debian hint stays byte-identical."""

    def test_rollback_hints(self):
        import os as _os
        if not _os.path.exists("/etc/default/grub"):
            self.skipTest("no /etc/default/grub on host")
        from greyadm.core import ops_system
        with mock.patch.object(ops_system, "_grub_cmd",
                               return_value=["update-grub"]):
            p = ops_system.op_grub_default_set({"key": "GRUB_DEFAULT",
                                                "value": "0"})
            self.assertEqual(
                p.rollback_hint,
                "Restore /etc/default/grub from /var/backups/greyadm and "
                "run update-grub.")
        with mock.patch.object(
                ops_system, "_grub_cmd",
                return_value=["grub2-mkconfig", "-o", "/boot/grub2/grub.cfg"]):
            p = ops_system.op_grub_default_set({"key": "GRUB_DEFAULT",
                                                "value": "0"})
            self.assertIn("grub2-mkconfig", p.rollback_hint)


if __name__ == "__main__":
    unittest.main()