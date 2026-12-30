"""Packaging regression tests — desktop entry portability (MINT-001).

GreyADM is an ncurses application launched inside the desktop's terminal
emulator. Desktop entries must stay distribution-neutral: hardcoding a
specific terminal (e.g. xfce4-terminal) breaks the launcher on distro
editions that do not ship it (Linux Mint Cinnamon/MATE, etc.). The app
sets its own terminal title via an OSC escape sequence, so no per-DE
--title flag is needed either.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"

# Terminal emulators that must never be hardcoded into a desktop Exec= line.
_TERMINALS = ("xfce4-terminal", "gnome-terminal", "konsole", "xterm",
              "kitty", "alacritty", "terminator", "mx-terminal", "mate-terminal",
              "lxterminal", "qterminal", "st")


class DesktopEntryPortabilityTest(unittest.TestCase):
    def test_no_hardcoded_terminal_in_packaging_exec_lines(self):
        offenders = []
        for path in sorted(PACKAGING.rglob("*")):
            if not path.is_file() or path.suffix in (".pyc",):
                continue
            try:
                text = path.read_text(errors="replace")
            except OSError:
                continue
            for line in text.splitlines():
                if "Exec=" not in line:
                    continue
                exe = line.split("Exec=", 1)[1].split()[0]
                if any(exe == t or exe.endswith("/" + t) for t in _TERMINALS):
                    offenders.append(f"{path.name}: {line.strip()}")
        self.assertEqual(offenders, [],
                         "desktop Exec= lines must not hardcode a terminal "
                         "emulator (use Terminal=true with the app command)")

    def test_debian_desktop_entry_is_de_neutral(self):
        entry = (PACKAGING / "debian" / "greyadm.desktop").read_text()
        self.assertIn("Exec=/usr/bin/greyadm", entry)
        self.assertIn("Terminal=true", entry)
        # The app sets its own title; no per-DE flag required.
        self.assertNotIn("--title", entry)

    def test_build_deb_embeds_de_neutral_desktop_entry(self):
        script = (PACKAGING / "build-deb.sh").read_text()
        m = re.search(r"<<'DESKTOP'\n(.*?)\nDESKTOP", script, re.S)
        self.assertIsNotNone(m, "build-deb.sh must embed a .desktop heredoc")
        entry = m.group(1)
        self.assertIn("Exec=/usr/bin/greyadm", entry)
        self.assertIn("Terminal=true", entry)


if __name__ == "__main__":
    unittest.main()