"""Distribution-aware install-guidance unit tests (audit round 2).

SIMULATED distro fixtures: base._os_release_text / base._pm_available are
monkeypatched with canned /etc/os-release content — no distro switching on
this host. Each simulated test is labelled in its docstring; the NATIVE
test reads the real /etc/os-release (this host: Fedora -> dnf) and skips
when the host premise differs.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.modules import base  # noqa: E402

DEBIAN = 'NAME="Debian GNU/Linux"\nPRETTY_NAME="Debian GNU/Linux 12"\nID=debian\n'
UBUNTU = 'ID=ubuntu\nVERSION_ID="24.04"\nID_LIKE=debian\n'
MINT = 'ID=mint\nID_LIKE=ubuntu debian\n'
FEDORA = 'ID=fedora\nVERSION_ID=45\n'
SUSE = 'ID=opensuse-leap\nID_LIKE="suse"\n'
UNKNOWN = 'ID=gentoo\n'


def _hint(text: str, binary: str = "iotop", pm_ok: bool = True,
          local: bool = True) -> str:
    with mock.patch.object(base, "_os_release_text", lambda local=False: text), \
         mock.patch.object(base, "_pm_available", lambda pm, local: pm_ok):
        return base.pkg_install_hint(binary, local=local)


class SimulatedDistroTest(unittest.TestCase):
    def test_debian(self):
        """SIMULATED Debian -> apt."""
        self.assertEqual(_hint(DEBIAN), "Install it with: apt install iotop,")

    def test_ubuntu_id_like(self):
        """SIMULATED Ubuntu (ID=ubuntu, ID_LIKE=debian) -> apt."""
        self.assertEqual(_hint(UBUNTU), "Install it with: apt install iotop,")

    def test_mint_id_like_chain(self):
        """SIMULATED Mint (ID=mint, ID_LIKE='ubuntu debian') -> apt."""
        self.assertEqual(_hint(MINT), "Install it with: apt install iotop,")

    def test_fedora(self):
        """SIMULATED Fedora -> dnf."""
        self.assertEqual(_hint(FEDORA), "Install it with: dnf install iotop,")

    def test_opensuse(self):
        """SIMULATED openSUSE (ID_LIKE=suse) -> zypper."""
        self.assertEqual(_hint(SUSE), "Install it with: zypper install iotop,")

    def test_unknown_distro_neutral(self):
        """SIMULATED unsupported distro -> neutral guidance, no pm guess."""
        h = _hint(UNKNOWN)
        self.assertIn("your package manager", h)
        self.assertNotIn("apt", h)
        self.assertNotIn("dnf", h)
        self.assertNotIn("zypper", h)

    def test_pm_unavailable_neutral(self):
        """SIMULATED distro mapped but pm missing -> neutral."""
        self.assertIn("your package manager", _hint(FEDORA, pm_ok=False))

    def test_exe_package_mapping(self):
        """gpg -> gnupg2, smartctl -> smartmontools (verified names)."""
        self.assertIn("gnupg2", _hint(FEDORA, binary="gpg"))
        self.assertIn("smartmontools", _hint(DEBIAN, binary="smartctl"))
        self.assertIn("htop", _hint(FEDORA, binary="htop"))

    def test_message_shape_contract(self):
        """hardware.py splices the hint into '... , then reopen this menu.'
        — the hint must end with a comma clause."""
        for text in (DEBIAN, FEDORA, SUSE, UNKNOWN):
            self.assertTrue(_hint(text).endswith(","))

    def test_remote_scope_uses_run(self):
        """SIMULATED remote: local=False paths read os-release + pm check
        through run() (managed host), not the local machine."""
        calls = []

        def fake_run(argv, timeout=20, input_text=None):
            calls.append(argv)
            if "os-release" in " ".join(argv):
                return 0, DEBIAN, ""
            return 0, "", ""

        with mock.patch.object(base, "run", fake_run), \
         mock.patch.object(base, "_pm_available", lambda pm, local: True):
            h = base.pkg_install_hint("iotop", local=False)
        self.assertEqual(h, "Install it with: apt install iotop,")
        self.assertTrue(any("os-release" in " ".join(a) for a in calls))


class NativeHostTest(unittest.TestCase):
    def test_native_host_hint(self):
        """NATIVE: real /etc/os-release of this host (Fedora) -> dnf.
        Skips when the host premise differs (not a Fedora/RHEL family)."""
        ids = base._distro_ids(base._os_release_text(local=True))
        if not any(i in ids for i in ("fedora", "rhel", "centos")):
            self.skipTest(f"host premise differs (ids={ids})")
        h = base.pkg_install_hint("iotop", local=True)
        self.assertIn("dnf install iotop", h)

    def test_native_host_hint_debian_family(self):
        """NATIVE: real /etc/os-release of this host (Debian/Ubuntu/Mint
        family) -> apt.  Complements the Fedora-premise native test so the
        apt guidance path is verified on its own native host too.
        Skips when the host premise differs."""
        ids = base._distro_ids(base._os_release_text(local=True))
        if not any(i in ids for i in ("debian", "ubuntu", "mint")):
            self.skipTest(f"host premise differs (ids={ids})")
        h = base.pkg_install_hint("iotop", local=True)
        self.assertIn("apt install iotop", h)


if __name__ == "__main__":
    unittest.main()