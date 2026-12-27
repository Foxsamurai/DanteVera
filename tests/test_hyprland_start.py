"""usr/lib/dantevera/hyprland: after a crash your own desktop comes back; safe mode only when it keeps crashing."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

START = Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera/hyprland"


@unittest.skipUnless(sys.platform.startswith("linux"), "needs Linux")
class HyprlandStart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        fake = self.t / "Hyprland"
        fake.write_text('#!/bin/sh\nprintf "%s|" "$@"\n')
        fake.chmod(0o755)

    def start(self, *args):
        env = dict(os.environ, XDG_RUNTIME_DIR=str(self.t), DV_HYPRLAND=str(self.t / "Hyprland"))
        return subprocess.run(["sh", str(START), *args], env=env, capture_output=True, text=True, check=True, timeout=10).stdout

    def test_normal_start_is_left_alone(self):
        self.assertEqual(self.start("--watchdog-fd", "4", "a b"), "--watchdog-fd|4|a b|")
        self.assertEqual(list(self.t.glob("dantevera-crashes*")), [])

    def test_crashes(self):
        crash = ("--watchdog-fd", "4", "--safe-mode", "a b")
        self.assertEqual(self.start(*crash), "--watchdog-fd|4|a b|")
        self.assertTrue((self.t / "dantevera-crashes.tell").exists())
        self.assertEqual(self.start(*crash), "--watchdog-fd|4|a b|")
        self.assertEqual(self.start(*crash), "--watchdog-fd|4|--safe-mode|a b|")      # third time in 10 minutes
        old = int(time.time()) - 900
        (self.t / "dantevera-crashes").write_text(f"{old}\n" * 5)                     # long ago: doesn't count
        self.assertEqual(self.start(*crash), "--watchdog-fd|4|a b|")


if __name__ == "__main__":
    unittest.main()
