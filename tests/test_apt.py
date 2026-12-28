"""Debian's software sources, and waiting for another apt. Run: python3 -m unittest discover tests"""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "config/includes.chroot/usr/lib/dantevera"
INSTALLED = """# written by the installer
deb http://deb.debian.org/debian trixie main non-free-firmware
deb-src http://deb.debian.org/debian trixie main non-free-firmware

deb http://security.debian.org/debian-security/ trixie-security main non-free-firmware
deb http://deb.debian.org/debian trixie-backports main non-free-firmware
"""
BACKPORTS = "deb http://deb.debian.org/debian trixie-backports main contrib non-free non-free-firmware\n"
LOCKS = ("var/lib/apt/lists/lock", "var/lib/dpkg/lock-frontend", "var/lib/dpkg/lock", "var/cache/apt/archives/lock")
HOLD = "import fcntl,sys,time; f=open(sys.argv[1],'r+'); fcntl.lockf(f,fcntl.LOCK_EX); print('held',flush=True); time.sleep(float(sys.argv[2]))"


@unittest.skipUnless(os.name == "posix", "needs a shell")
class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        for d in ("etc/apt/sources.list.d", "bin"):
            (self.t / d).mkdir(parents=True)
        for f in LOCKS:
            (self.t / f).parent.mkdir(parents=True, exist_ok=True)
            (self.t / f).touch()
        self.list = self.t / "etc/apt/sources.list"
        self.extra = self.t / "etc/apt/sources.list.d/backports.list"
        self.env = dict(os.environ, DV_ROOT=str(self.t), DV_LIB=str(LIB), T=str(self.t), PATH=f"{self.t}/bin:{os.environ['PATH']}")


class Sources(Base):
    def fix(self):
        subprocess.run(["sh", str(LIB / "apt-sources")], env=self.env, check=True, timeout=20)

    def test_nvidia_comes_back(self):
        self.list.write_text(INSTALLED)         # what every PC has after its first update: backports.list is gone
        self.fix()
        want = INSTALLED.replace("main non-free-firmware", "main contrib non-free non-free-firmware")
        self.assertEqual(self.list.read_text(), want)
        self.assertEqual(self.list.stat().st_mode & 0o777, 0o644)
        self.fix()
        self.assertEqual(self.list.read_text(), want)
        self.assertEqual(sorted(p.name for p in self.list.parent.iterdir()), ["sources.list", "sources.list.d"])

    def test_the_double_one_goes_only_when_nothing_is_lost(self):
        self.list.write_text(INSTALLED)
        self.extra.write_text(BACKPORTS)
        self.fix()
        self.assertFalse(self.extra.exists())
        self.list.write_text("deb http://deb.debian.org/debian trixie-backports main\n")
        self.extra.write_text(BACKPORTS)
        self.fix()
        self.assertTrue(self.extra.exists())

    def test_your_own_lines_stay(self):
        mine = "deb http://deb.debian.org/debian trixie main\n# deb http://deb.debian.org/debian sid main non-free-firmware\ndeb http://example.org/x y main non-free-firmware\n"
        self.list.write_text(mine)
        self.fix()
        self.assertEqual(self.list.read_text(), mine)
        self.list.unlink()
        self.fix()


class Turn(Base):
    def setUp(self):
        super().setUp()
        for name, body in (("apt-get", 'echo "apt $*" >> "$T/did"'), ("dpkg", "exit 0")):
            (self.t / "bin" / name).write_text(f"#!/bin/bash\n{body}\n")
            (self.t / "bin" / name).chmod(0o755)

    def update(self, **env):
        r = subprocess.run(["bash", str(LIB / "pkhelper"), "update"], env={**self.env, **env}, capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout

    def hold(self, name, seconds):
        p = subprocess.Popen([sys.executable, "-c", HOLD, str(self.t / name), str(seconds)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdout.close()))
        self.assertEqual(p.stdout.readline(), "held\n")

    def test_waits_for_each_of_them(self):
        for name in LOCKS:
            self.hold(name, 1)
            began = time.monotonic()
            code, out = self.update()
            self.assertEqual(code, 0, out)
            self.assertGreater(time.monotonic() - began, 0.4, name)
            self.assertEqual(out.count("STEP Waiting for another update"), 1)
            self.assertTrue(out.endswith("STEP Done\n"))

    def test_no_waiting_when_free(self):
        code, out = self.update()
        self.assertEqual(code, 0)
        self.assertNotIn("Waiting", out)
        self.assertIn("full-upgrade", (self.t / "did").read_text())

    def test_gives_up_in_the_end(self):
        self.hold(LOCKS[0], 20)
        code, out = self.update(DV_APT_WAIT="0.6")
        self.assertEqual(code, 1)
        self.assertIn("Could not get lock", out)        # tasks.py turns this into plain words
        self.assertFalse((self.t / "did").exists())


if __name__ == "__main__":
    unittest.main()
