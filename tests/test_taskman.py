"""Tests for Task Manager's End task (dvapps/taskman.py). Linux only. Run: python3 -m unittest discover tests"""
import os
import signal
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config", "includes.chroot", "usr", "lib", "dantevera"))
from dvapps import taskman  # noqa: E402

STUBBORN = "import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint('ready', flush=True)\ntime.sleep(60)\n"


def gone(p, wait=3.0):
    end = time.time() + wait
    while time.time() < end:
        if p.poll() is not None:
            return True
        time.sleep(0.05)
    return False


class EndTaskTest(unittest.TestCase):
    def setUp(self):
        os.environ.pop("DV_FAKE", None)
        self.tm = taskman.TaskManBackend()
        self.tm.KILL_AFTER = 0.3
        self.kids = []

    def tearDown(self):
        for p in self.kids:
            if p.poll() is None:
                p.kill()
            p.wait()
            if p.stdout:
                p.stdout.close()

    def start(self, code):
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.kids.append(p)
        if "ready" in code:
            p.stdout.readline()
        return p

    def test_closes_normally(self):
        p = self.start("import time\ntime.sleep(60)\n")
        self.assertTrue(self.tm.rpc_end(p.pid)["ok"])
        self.assertTrue(gone(p))
        self.assertEqual(p.returncode, -signal.SIGTERM)

    def test_forces_one_that_ignores_close(self):
        p = self.start(STUBBORN)
        self.tm.rpc_end(p.pid)
        time.sleep(0.1)
        self.assertIsNone(p.poll())                  # still there after the polite request
        self.assertTrue(gone(p))
        self.assertEqual(p.returncode, -signal.SIGKILL)

    def test_never_someone_elses(self):
        if os.getuid() == 0:
            self.skipTest("running as root")
        with self.assertRaises(RuntimeError):
            self.tm.rpc_end(1)

    def test_handle_never_reaches_a_new_process(self):
        p = self.start("import time\ntime.sleep(60)\n")
        h = taskman._Handle(p.pid)
        p.kill()
        p.wait()
        h.send(signal.SIGKILL)       # the process is gone: nothing happens, nothing raises
        h.close()
        h2 = taskman._Handle(10 ** 9)  # no such process
        h2.send(signal.SIGTERM)
        h2.close()

    def test_switch_checks_the_window_address(self):
        self.tm.fake = True
        self.assertTrue(self.tm.rpc_switch("0x55d0c1a0")["ok"])
        self.assertTrue(self.tm.rpc_switch("")["ok"])
        for bad in ("0x1;dispatch exec rm", "abc def", "0x" + "f" * 40):
            with self.assertRaises(RuntimeError):
                self.tm.rpc_switch(bad)


if __name__ == "__main__":
    unittest.main()
