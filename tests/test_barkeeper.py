"""Tests for the taskbar keeper (dvapps/barkeeper.py). Run: python3 -m unittest discover tests
The keeper runs for real against a fake Hyprland socket and a fake waybar (Linux only)."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"
BIN = Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/bin/dantevera-bar"
sys.path.insert(0, str(LIB))
from dvapps import barkeeper as bk  # noqa: E402


def layers(*screens):
    """j/layers with the given number of waybar bars per screen."""
    out = {}
    for i, n in enumerate(screens):
        bars = [{"namespace": "waybar", "pid": 100 + k} for k in range(n)]
        out[f"DP-{i + 1}"] = {"levels": {"0": [{"namespace": "dantevera-icons", "pid": 50}], "1": [],
                                         "2": bars, "3": [{"namespace": "notifications", "pid": 60}]}}
    return out


class LogicTest(unittest.TestCase):
    def test_one_bar_per_screen_is_fine(self):
        self.assertEqual(bk.doubled(layers(1, 1)), {})
        self.assertEqual(bk.bars_per_screen(layers(1, 1)), {"DP-1": [100], "DP-2": [100]})

    def test_two_bars_on_one_screen(self):
        self.assertEqual(bk.doubled(layers(2, 1)), {"DP-1": [100, 101]})

    def test_odd_replies(self):
        for bad in (None, [], "x", {"DP-1": None}, {"DP-1": {"levels": None}}, {"DP-1": {"levels": {"2": None}}}):
            self.assertEqual(bk.doubled(bad), {})

    def test_keeper_recognised(self):
        self.assertTrue(bk.is_keeper(["/bin/bash", "/usr/bin/dantevera-bar"]))
        self.assertTrue(bk.is_keeper(["python3", "/usr/bin/dantevera-bar"]))
        self.assertTrue(bk.is_keeper(["dantevera-bar"]))
        self.assertFalse(bk.is_keeper(["sh", "-c", "dantevera-bar"]))
        self.assertFalse(bk.is_keeper(["python3", "/usr/bin/dantevera-bar", "--status"]))
        self.assertFalse(bk.is_keeper(["waybar"]))

    def test_strays(self):
        procs = [(10, 1, "waybar", ["waybar"]), (11, 10, "waybar", ["waybar"]), (12, 1, "waybar", ["waybar"]),
                 (13, 1, "bash", ["bash"])]
        self.assertEqual(bk.stray_waybars(10, procs), [12])       # 11 is a fork of ours
        self.assertEqual(bk.stray_waybars(None, procs), [10, 11, 12])


class FakeHyprland:
    """Answers j/layers with whatever .bars says (bars per screen; 'pid' fills in waybar's pid)."""
    def __init__(self, run, sig):
        d = Path(run) / "hypr" / sig
        d.mkdir(parents=True)
        self.path = d / ".socket.sock"
        self.bars = [1]
        self.pids = lambda: []
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(str(self.path))
        self.srv.listen(8)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            with c:
                c.recv(4096)
                pids = self.pids()
                out = {}
                for i, n in enumerate(self.bars):
                    bars = [{"namespace": "waybar", "pid": pids[k % len(pids)] if pids else 1} for k in range(n)]
                    out[f"DP-{i + 1}"] = {"levels": {"2": bars}}
                c.sendall(json.dumps(out).encode())

    def stop(self):
        self.srv.close()
        self.path.unlink()


@unittest.skipUnless(sys.platform.startswith("linux"), "needs Linux (/proc, flock, unix sockets)")
class KeeperRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):   # the keeper looks at every "waybar" of this user: one test run at a time
        import fcntl
        cls.lock = open(f"/tmp/dv-barkeeper-test-{os.getuid()}.lock", "w")
        fcntl.flock(cls.lock, fcntl.LOCK_EX)

    @classmethod
    def tearDownClass(cls):
        cls.lock.close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.run_dir = t / "run"
        self.run_dir.mkdir()
        fakebin = t / "bin"
        fakebin.mkdir()
        # A fake waybar: a process named "waybar" (Python, under that name) that just waits. Its starts
        # are counted. (Not "sleep": Ubuntu 26.04's coreutils won't run under another name.)
        (t / "w").mkdir()
        (t / "w" / "waybar").symlink_to(os.path.realpath(sys.executable))
        (fakebin / "waybar").write_text(f"#!/bin/sh\necho start >> {t}/starts\nexec {t}/w/waybar -S -c 'import signal; signal.pause()'\n")
        for name in ("notify-send", "systemctl"):
            (fakebin / name).write_text("#!/bin/sh\nexit 1\n")
        for f in fakebin.iterdir():
            f.chmod(0o755)
        self.starts = t / "starts"
        self.env = dict(os.environ, XDG_RUNTIME_DIR=str(self.run_dir), HYPRLAND_INSTANCE_SIGNATURE="sigA",
                        PATH=f"{fakebin}:{os.environ['PATH']}", DV_LIB=str(LIB))
        self.hypr = FakeHyprland(self.run_dir, "sigA")
        self.hypr.pids = self.waybar_pids
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()
        for pid in self.waybar_pids():
            try:
                os.kill(pid, 9)
            except OSError:
                pass
        self.tmp.cleanup()

    def waybar_pids(self):
        return [pid for pid, _pp, comm, _a in bk._procs() if comm == "waybar"]

    def keeper(self, sig="sigA"):
        env = dict(self.env, HYPRLAND_INSTANCE_SIGNATURE=sig)
        p = subprocess.Popen([sys.executable, str(BIN)], env=env)
        self.procs.append(p)
        return p

    def wait_for(self, cond, secs=12):
        end = time.time() + secs
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.2)
        return False

    def nstarts(self):
        return len(self.starts.read_text().split()) if self.starts.exists() else 0

    def test_one_keeper_one_bar(self):
        a = self.keeper()
        log = self.run_dir / "dantevera-bar.log"   # A has really started its bar (not just any waybar)
        self.assertTrue(self.wait_for(lambda: log.exists() and "started bar" in log.read_text()))
        self.assertTrue(self.wait_for(lambda: len(self.waybar_pids()) == 1))
        b = self.keeper()   # started twice by mistake: the second one leaves
        self.assertEqual(b.wait(timeout=10), 0)
        time.sleep(1)
        self.assertEqual(len(self.waybar_pids()), 1)
        self.assertIsNone(a.poll())

    def test_stray_waybar_is_closed(self):
        stray = subprocess.Popen(["waybar"], env=self.env)
        self.procs.append(stray)
        self.assertTrue(self.wait_for(lambda: len(self.waybar_pids()) == 1))
        self.keeper()
        self.assertTrue(self.wait_for(lambda: stray.poll() is not None))
        self.assertTrue(self.wait_for(lambda: len(self.waybar_pids()) == 1))

    def test_doubled_bar_restarts(self):
        self.keeper()
        self.assertTrue(self.wait_for(lambda: self.nstarts() == 1))
        self.hypr.bars = [2]       # Waybar drew two bars on one screen
        self.assertTrue(self.wait_for(lambda: self.nstarts() >= 2))
        self.hypr.bars = [1]
        time.sleep(5)
        self.assertEqual(self.nstarts(), 2)
        self.assertEqual(len(self.waybar_pids()), 1)
        self.assertIn("two bars on DP-1", (self.run_dir / "dantevera-bar.log").read_text())

    def test_closed_bar_comes_back(self):
        self.keeper()
        self.assertTrue(self.wait_for(lambda: self.nstarts() == 1 and len(self.waybar_pids()) == 1))
        os.kill(self.waybar_pids()[0], 15)
        self.assertTrue(self.wait_for(lambda: self.nstarts() == 2 and len(self.waybar_pids()) == 1))

    def slow_start(self, failures):
        """A keeper whose own bar fails `failures` times first; it tries again after a second."""
        t = Path(self.tmp.name)
        told = t / "told"
        (t / "bin" / "notify-send").write_text(f"#!/bin/sh\necho told >> {told}\n")
        (t / "bin" / "waybar").write_text(
            f"#!/bin/sh\necho start >> {t}/starts\n"
            f'if [ "$1" != -c ] && echo x >> {t}/own && [ "$(wc -l < {t}/own)" -le {failures} ]; then exit 1; fi\n'
            f"exec {t}/w/waybar -S -c 'import signal; signal.pause()'\n")
        code = (f"import sys; sys.path.insert(0, {str(LIB)!r}); from dvapps import barkeeper as b; "
                "b.TRY_AGAIN = (1, 1); sys.exit(b.main([]))")
        self.procs.append(subprocess.Popen([sys.executable, "-c", code], env=self.env))
        log = self.run_dir / "dantevera-bar.log"
        return told, lambda: [ln.split(" ", 1)[1].split(" (")[0] for ln in log.read_text().splitlines()
                              if " started " in ln] if log.exists() else []

    def test_bar_that_failed_at_a_slow_startup_comes_back(self):
        told, bars = self.slow_start(2)
        want = ["started bar", "started bar", "started the simple bar", "started bar"]
        self.assertTrue(self.wait_for(lambda: bars() == want, 20), bars())
        self.assertFalse(told.exists())   # it sorted itself out: nothing to tell

    def test_bar_that_always_fails_stays_simple_and_says_so(self):
        told, bars = self.slow_start(99)
        simple = "started the simple bar"
        self.assertTrue(self.wait_for(lambda: bars().count(simple) == 3, 30), bars())
        time.sleep(4)
        self.assertEqual(bars().count(simple), 3)   # two more tries, then it's left alone
        self.assertEqual(told.read_text().split(), ["told"])

    def reload(self):
        return subprocess.Popen([sys.executable, str(BIN), "--reload"], env=self.env)

    def test_reload_waits_until_the_bar_is_on_screen(self):
        """Then it's started afresh, once: Waybar's own reload crashes or draws extra bars later."""
        log = self.run_dir / "dantevera-bar.log"
        self.hypr.bars = [0]          # the program runs, but its bar isn't there yet
        self.keeper()
        self.assertTrue(self.wait_for(lambda: self.nstarts() == 1))
        asked = [self.reload(), self.reload(), self.reload()]
        self.procs += asked
        time.sleep(2)
        self.assertEqual(self.nstarts(), 1)
        self.hypr.bars = [1, 0]       # a second screen is being plugged in: its bar isn't there yet
        time.sleep(1.5)
        self.assertEqual(self.nstarts(), 1)
        self.hypr.bars = [1, 1]
        self.assertTrue(self.wait_for(lambda: self.nstarts() == 2))
        time.sleep(1)
        self.assertEqual(self.nstarts(), 2)     # three requests, one fresh bar
        self.assertEqual([p.wait(timeout=5) for p in asked], [0, 0, 0])
        for n in (3, 4, 5):                     # changing settings quickly isn't "the bar keeps failing"
            self.assertEqual(self.reload().wait(timeout=10), 0)
            self.assertTrue(self.wait_for(lambda n=n: self.nstarts() == n))
        self.assertNotIn("simple", log.read_text())
        self.assertEqual(len(self.waybar_pids()), 1)

    def test_reload_from_outside_the_desktop(self):
        """Asked by a program that doesn't know the desktop, or knows an ended one: it still works."""
        self.keeper()
        self.assertTrue(self.wait_for(lambda: self.nstarts() == 1))
        for n, sig in ((2, ""), (3, "sigOld")):
            p = subprocess.Popen([sys.executable, str(BIN), "--reload"], env=dict(self.env, HYPRLAND_INSTANCE_SIGNATURE=sig))
            self.procs.append(p)
            self.assertEqual(p.wait(timeout=10), 0)
            self.assertTrue(self.wait_for(lambda n=n: self.nstarts() == n))

    def test_ends_with_hyprland(self):
        a = self.keeper()
        self.assertTrue(self.wait_for(lambda: len(self.waybar_pids()) == 1))
        self.hypr.stop()
        self.assertEqual(a.wait(timeout=15), 0)
        self.assertTrue(self.wait_for(lambda: not self.waybar_pids()))

    def test_old_style_keeper_is_stopped(self):
        """The keeper from before this fix (a bash loop with no lock) still running after an update."""
        old = Path(self.tmp.name) / "old" / "dantevera-bar"
        old.parent.mkdir()
        old.write_text("#!/bin/bash\nwhile :; do waybar; sleep 1; done\n")
        p = subprocess.Popen(["bash", str(old)], env=self.env)
        self.procs.append(p)
        self.assertTrue(self.wait_for(lambda: len(self.waybar_pids()) == 1))
        self.keeper()
        self.assertTrue(self.wait_for(lambda: p.poll() is not None))
        time.sleep(3)
        self.assertEqual(len(self.waybar_pids()), 1)

    def test_new_desktop_takes_over_from_old_keeper(self):
        old = self.keeper("sigOld")   # its Hyprland doesn't exist any more
        self.assertTrue(self.wait_for(lambda: len(self.waybar_pids()) == 1))
        self.keeper("sigA")
        self.assertTrue(self.wait_for(lambda: old.poll() is not None))
        self.assertTrue(self.wait_for(lambda: len(self.waybar_pids()) == 1))


if __name__ == "__main__":
    unittest.main()
