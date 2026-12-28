"""dantevera-lock with a pretend lock screen that crashes. Run: python3 -m unittest discover tests"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "config/includes.chroot/usr/bin/dantevera-lock"
MIG = ROOT / "config/includes.chroot/usr/share/dantevera/migrations/046-lock.sh"


@unittest.skipUnless(os.name == "posix", "needs bash and flock")
class Lock(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        for d in ("bin", "run", "home/.config/hypr"):
            (self.t / d).mkdir(parents=True)
        (self.t / "home/.config/hypr/hyprlock.conf").write_text("background {\n    path = screenshot\n}\n")
        (self.t / "locked").write_text("false\n")
        self.cmd("pgrep", "exit 1")
        self.cmd("pkill", "exit 1")
        self.cmd("notify-send", 'echo "$*" >> "$T/told"')
        self.cmd("hyprctl", 'case "$1" in locked) cat "$T/locked" ;; *) echo "$*" >> "$T/hyprctl" ;; esac')
        self.env = dict(os.environ, T=str(self.t), HOME=str(self.t / "home"), XDG_RUNTIME_DIR=str(self.t / "run"),
                        PATH=f"{self.t}/bin:{os.environ['PATH']}", DV_LOCK_WAIT="0", DV_LIVE_DIR=str(self.t / "live"))
        self.env.pop("XDG_CONFIG_HOME", None)

    def cmd(self, name, body):
        p = self.t / "bin" / name
        p.write_text(f"#!/bin/bash\n{body}\n")
        p.chmod(0o755)

    def lock(self, body):
        self.cmd("hyprlock", 'echo "run soft=${LIBGL_ALWAYS_SOFTWARE:-0} $*" >> "$T/runs"\nn=$(wc -l < "$T/runs")\n' + body)
        code = subprocess.run(["bash", str(BIN)], env=self.env, timeout=20).returncode
        return code, (self.t / "runs").read_text().splitlines()

    def test_unlocking_ends_it(self):
        code, runs = self.lock("exit 0")
        self.assertEqual((code, runs), (0, ["run soft=0 "]))
        self.assertFalse((self.t / "hyprctl").exists())

    def test_a_crash_brings_up_the_plain_one(self):
        code, runs = self.lock('[ "$n" -ge 2 ] || { echo true > "$T/locked"; exit 134; }')
        plain = self.t / "run/dantevera-lock.conf"
        self.assertEqual((code, runs), (0, ["run soft=0 ", f"run soft=1 -c {plain}"]))
        self.assertIn("screencopy_mode = 1", plain.read_text())
        self.assertIn("allow_session_lock_restore true", (self.t / "hyprctl").read_text())
        (self.t / "runs").unlink()
        self.assertEqual(self.lock("exit 0")[1], [f"run soft=1 -c {plain}"])        # next time straight away

    def test_says_so_if_it_cannot_lock(self):
        code, runs = self.lock("exit 134")
        self.assertEqual((code, len(runs)), (1, 5))
        self.assertIn("could not be locked", (self.t / "told").read_text())

    def test_never_locks_on_the_usb_stick(self):
        (self.t / "live").mkdir()
        (self.t / "runs").write_text("")
        self.assertEqual(self.lock("exit 0"), (0, []))
        self.assertIn("USB stick", (self.t / "told").read_text())

    def test_never_gives_up_while_locked(self):
        (self.t / "locked").write_text("true\n")
        code, runs = self.lock('[ "$n" -ge 9 ] || exit 134')
        self.assertEqual((code, len(runs)), (0, 9))
        self.assertFalse((self.t / "told").exists())

    def test_stops_when_signed_out(self):
        (self.t / "locked").write_text("HYPRLAND_INSTANCE_SIGNATURE not set!\n")
        self.assertEqual(self.lock("exit 134")[0], 1)

    def test_migration_changes_only_our_lines(self):
        d = self.t / "home/.config/hypr"
        (d / "hyprland.conf").write_text("bind = $mod, L, exec, hyprlock\nbind = $mod CTRL, L, exec, hyprlock\nbind = $mod, F1, exec, hyprlock --grace 5\n")
        (d / "hypridle.conf").write_text("general {\n    lock_cmd = pidof hyprlock || hyprlock\n}\nlistener {\n    timeout = 77\n}\n")
        subprocess.run(["bash", "-ec", f"dv_refresh() {{ :; }}; . {MIG}"], env=self.env, check=True, timeout=20)
        self.assertEqual((d / "hyprland.conf").read_text(), "bind = $mod, L, exec, dantevera-lock\nbind = $mod CTRL, L, exec, dantevera-lock\n"
                         "bind = $mod, F1, exec, hyprlock --grace 5\n")
        self.assertEqual((d / "hypridle.conf").read_text(), "general {\n    lock_cmd = dantevera-lock\n}\nlistener {\n    timeout = 77\n}\n")


if __name__ == "__main__":
    unittest.main()
