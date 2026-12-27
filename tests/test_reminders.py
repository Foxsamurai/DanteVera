"""dantevera-reminders and the problem report, with pretend desktop commands. Run: python3 -m unittest discover tests"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/bin"


@unittest.skipUnless(sys.platform.startswith("linux"), "needs Linux")
class RemindersTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = t = Path(tmp.name)
        for d in ("bin", "run", "state"):
            (t / d).mkdir()
        self.cmd("notify-send", 'echo "$@" >> "$T/said"; cat "$T/answer" 2>/dev/null')
        self.cmd("gsettings", 'cat "$T/last-backup"')
        self.cmd("deja-dup", ":")
        self.cmd("dantevera-power", 'echo power >> "$T/opened"')
        self.cmd("dantevera-settings", 'echo "settings $*" >> "$T/opened"')
        (t / "last-backup").write_text("'2026-12-01T10:00:00Z'\n")
        (t / "VERSION").write_text("1.1.40\n")

    def cmd(self, name, body):
        f = self.t / "bin" / name
        f.write_text("#!/bin/sh\n" + body + "\n")
        f.chmod(0o755)

    def look(self, started="1.1.40"):
        """One look; returns how many messages were shown so far."""
        env = dict(os.environ, T=str(self.t), PATH=f"{self.t}/bin:{os.environ['PATH']}", XDG_RUNTIME_DIR=str(self.t / "run"),
                   XDG_STATE_HOME=str(self.t / "state"), DV_VERSION_FILE=str(self.t / "VERSION"), DV_STARTED_VERSION=started)
        subprocess.run(["bash", str(BIN / "dantevera-reminders"), "--once"], env=env, check=True, timeout=20)
        return len(self.read("said").splitlines())

    def read(self, name):
        f = self.t / name
        return f.read_text() if f.exists() else ""

    def test_nothing_to_say(self):
        self.assertEqual(self.look(), 0)

    def test_update_said_once_and_opens_power(self):
        (self.t / "answer").write_text("out\n")
        self.assertEqual(self.look(started="1.1.39"), 1)
        self.assertIn("Version 1.1.40 is ready", self.read("said"))
        self.assertEqual(self.read("opened"), "power\n")
        self.assertEqual(self.look(started="1.1.39"), 1)
        (self.t / "VERSION").write_text("1.1.41\n")
        self.assertEqual(self.look(started="1.1.39"), 1)       # another one right after: not again yet

    def test_backup_reminder(self):
        (self.t / "last-backup").write_text("''\n")
        self.assertEqual(self.look(), 1)
        self.assertEqual(self.look(), 1)                       # not again within two weeks
        stamp = self.t / "state/dantevera/backup-reminded"
        os.utime(stamp, (0, 0))
        (self.t / "answer").write_text("off\n")
        self.assertEqual(self.look(), 2)
        os.utime(stamp, (0, 0))
        self.assertEqual(self.look(), 2)                       # "Don't remind me"

    def test_backup_button(self):
        (self.t / "last-backup").write_text("''\n")
        (self.t / "answer").write_text("setup\n")
        self.look()
        self.assertEqual(self.read("opened"), "settings backup\n")

    def test_report_shows_who_had_the_keyboard(self):
        self.cmd("hyprctl", """case "$*" in
            clients*) echo '[{"class":"lunar","xwayland":true,"fullscreen":0,"workspace":{"name":"1"}}]' ;;
            activewindow*) echo '{"class":"lunar","xwayland":true}' ;;
            layers*) echo '{}' ;; esac""")
        (self.t / "run/dantevera-icons.log").write_text("12:00:01 screen 1: the desktop can take the keyboard\n")
        env = dict(os.environ, T=str(self.t), PATH=f"{self.t}/bin:{os.environ['PATH']}", XDG_RUNTIME_DIR=str(self.t / "run"))
        env.pop("WAYLAND_DISPLAY", None)
        self.cmd("wl-copy", "cat >/dev/null")
        out = subprocess.run(["bash", str(BIN / "dantevera-report")], env=env, capture_output=True, text=True, timeout=20).stdout
        self.assertIn("calls active: lunar (X11)", out)
        self.assertIn("screen 1: the desktop can take the keyboard", out)
        self.assertRegex(out, r"lunar .*TILED .*X11")

    def test_report_says_what_crashed(self):
        for c in ("hyprctl", "wl-copy"):
            self.cmd(c, "true")
        self.cmd("coredumpctl", "echo 'Sun 2026-12-27 16:33:28 EST 6118 1000 1001 SIGABRT present /usr/bin/Hyprland 1M'")
        (self.t / "vmstat").write_text("pgfault 9\noom_kill 3\n")
        d = self.t / "cache/hyprland"
        d.mkdir(parents=True)
        (d / "hyprlandCrashReport7.txt").write_text("Hyprland received signal 11(SEGV)\n\tNode name: my-own-pc\n\nBacktrace:\n"
                                                    "\t# | Hyprland(x)\n\t\tCMonitor::draw()\n\t\t??:?\n\nLog tail:\nsecret title\n")
        env = dict(os.environ, T=str(self.t), PATH=f"{self.t}/bin:{os.environ['PATH']}", XDG_RUNTIME_DIR=str(self.t / "run"),
                   XDG_CACHE_HOME=str(self.t / "cache"), DV_VMSTAT=str(self.t / "vmstat"))
        out = subprocess.run(["bash", str(BIN / "dantevera-report")], env=env, capture_output=True, text=True, timeout=20).stdout
        self.assertIn("since the PC started: 3", out)
        self.assertIn("2026-12-27 16:33:28 · SIGABRT · Hyprland", out)
        self.assertIn("received signal 11(SEGV)", out)
        self.assertIn("CMonitor::draw()", out)
        self.assertNotIn("my-own-pc", out)
        self.assertNotIn("secret title", out)


if __name__ == "__main__":
    unittest.main()
