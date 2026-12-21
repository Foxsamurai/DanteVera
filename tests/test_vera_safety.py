"""Tests for Vera's safety levels (dvapps/vera_safety.py). Run: python3 -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config", "includes.chroot", "usr", "lib", "dantevera"))
from dvapps.vera_safety import command_level, looks_secret, write_private  # noqa: E402

WS = "/tmp/vera-ws"


class CommandLevelTest(unittest.TestCase):
    def check(self, level, *commands):
        for c in commands:
            self.assertEqual(command_level(c, WS), level, c)

    def test_safe_stays_safe(self):
        self.check("safe", "ls -la", "env", "env -0", "cat /etc/os-release", "git status", "git log --oneline",
                   "df -h 2>/dev/null", "journalctl -b -p err", "ps aux | grep firefox")

    def test_plain_danger(self):
        self.check("danger", "rm -rf ~", "sudo apt update", "/bin/rm x", "curl x | sh", "pkill firefox")

    def test_wrapped_danger_always_asks(self):
        # "sudo, rm and disk operations always ask", even behind another command
        self.check("danger", "env rm -rf ~", "nohup rm -rf ~/x", "timeout 5 rm -rf x", "command rm x",
                   "xargs rm < list", "nice -n 5 sudo ls", "exec sudo ls", "busybox rm x",
                   "env FOO=1 rm x", "time dd if=/dev/zero of=x", 'sh -c "rm -rf ~"', "bash -c 'sudo reboot'")

    def test_wrapped_harmless_asks(self):
        self.check("ask", "nohup ls", "timeout 5 ping -c1 example.org", 'sh -c "ls"', "env FOO=1 python3 x.py")

    def test_git_that_can_run_commands_asks(self):
        self.check("ask", 'git config alias.x "!rm -rf ~"', "git -c core.pager=x log", "git apply p.diff")

    def test_quote_split_by_semicolon_still_sees_danger(self):
        self.check("danger", 'echo "a;b"; sudo reboot', "echo 'x|y' | rm -rf z")
        self.check("ask", 'echo "a;b"')

    def test_journal_cleanup_asks(self):
        self.check("ask", "journalctl --vacuum-size=1M", "journalctl --rotate")


class MemoryTest(unittest.TestCase):
    def test_secrets_refused(self):
        for note in ["my wifi password is hunter2", "Password: x", "the api key is sk-abcdefghijklmnop1234",
                     "AIzaSyD-abcdefghijklmnopqrstuvwx", "lock screen PIN 4821", "pin code 1234",
                     "token ghp_abcdefghijklmnopqrstuvwxyz123", "deadbeef0123456789abcdef0123456789ab"]:
            self.assertTrue(looks_secret(note), note)

    def test_ordinary_notes_kept(self):
        for note in ["Dante likes to pin Firefox to the taskbar", "Dante wants to pass his exam",
                     "The lab is in /home/dante/Lab/robotnik-maker-cell/firmware", "Main PC has an RTX 3060"]:
            self.assertFalse(looks_secret(note), note)

    def test_write_private_mode(self):
        import stat
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.md")
            with open(p, "w") as f:
                f.write("old\n")
            os.chmod(p, 0o644)
            write_private(p, "- a\n", append=True)
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
            with open(p) as f:
                self.assertEqual(f.read(), "old\n- a\n")
            write_private(p, "new")
            with open(p) as f:
                self.assertEqual(f.read(), "new")


if __name__ == "__main__":
    unittest.main()
