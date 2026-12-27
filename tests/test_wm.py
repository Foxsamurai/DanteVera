"""Tests for dantevera-wm (window handling): one daemon per session, it ends with its Hyprland, and new
windows only take the keyboard where you can see them. Uses a pretend Hyprland. Linux only."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "config", "includes.chroot", "usr", "lib", "dantevera")
WM = os.path.join(ROOT, "config", "includes.chroot", "usr", "bin", "dantevera-wm")


def load_wm():
    os.environ["DV_LIB"] = LIB
    loader = importlib.machinery.SourceFileLoader("dantevera_wm", WM)
    spec = importlib.util.spec_from_loader("dantevera_wm", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class WMTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {"XDG_RUNTIME_DIR": self.tmp.name, "HYPRLAND_INSTANCE_SIGNATURE": "test-sig"}
        self.old = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.wm = load_wm()
        self.wm.RUNTIME = self.tmp.name
        self.sent = []
        self.clients, self.monitors = [], []
        d = self.wm.desk
        self._orig = (d.hypr, d.hypr_json)
        d.hypr = lambda cmd: self.sent.append(cmd) or ""
        d.hypr_json = lambda what: {"clients": self.clients, "monitors": self.monitors,
                                    "activewindow": {}}.get(what.split()[0])
        self._sleep = self.wm.time.sleep
        self.wm.time.sleep = lambda s: None

    def tearDown(self):
        self.wm.desk.hypr, self.wm.desk.hypr_json = self._orig
        self.wm.time.sleep = self._sleep
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_new_window_on_screen_gets_keyboard(self):
        self.monitors = [{"id": 0, "activeWorkspace": {"id": 1}}, {"id": 1, "activeWorkspace": {"id": 6}}]
        self.clients = [{"address": "0xa", "workspace": {"id": 6}, "class": "kitty", "floating": True}]
        self.wm.focus_new("0xa")
        self.assertIn("dispatch focuswindow address:0xa", self.sent)

    def test_firefox_that_asked_for_maximized(self):
        """Hyprland drops the request, and a strip of 500 x 120 is left."""
        def ff(a, w, h):
            return {"address": a, "class": "firefox-esr", "size": [w, h], "floating": True}
        strip = ff("0xa", 500, 120)
        self.assertTrue(self.wm.wanted_max(strip, [strip]))
        self.assertFalse(self.wm.wanted_max(strip, [strip, ff("0xb", 1200, 700)]))     # a small extra window
        self.assertFalse(self.wm.wanted_max(ff("0xa", 1000, 700), []))
        self.assertFalse(self.wm.wanted_max(dict(strip, **{"class": "zenity"}), []))

    def test_new_window_elsewhere_left_alone(self):
        self.monitors = [{"id": 0, "activeWorkspace": {"id": 1}}]
        self.clients = [{"address": "0xb", "workspace": {"id": 3}, "class": "steam", "floating": True}]
        self.wm.focus_new("0xb")
        self.assertEqual(self.sent, [])        # you stay where you are

    def test_hidden_and_picker_windows_left_alone(self):
        self.monitors = [{"id": 0, "activeWorkspace": {"id": 1}}]
        self.clients = [{"address": "0xc", "workspace": {"id": -98}, "class": "x"},
                        {"address": "0xd", "workspace": {"id": 1}, "class": "org.dantevera.snap"}]
        self.wm.focus_new("0xc")
        self.wm.focus_new("0xd")
        self.assertEqual(self.sent, [])

    def test_one_daemon_per_session(self):
        first = self.wm.single_instance(wait=0.2)
        self.assertIsNotNone(first)
        self.assertIsNone(self.wm.single_instance(wait=0.2))   # a second one gives up
        os.close(first)                                         # the first one ended…
        again = self.wm.single_instance(wait=0.2)              # …so a restart can take over
        self.assertIsNotNone(again)
        os.close(again)

    def test_daemon_ends_without_its_hyprland(self):
        env = dict(os.environ, DV_LIB=LIB, DV_WM_GIVE_UP="0.5", PYTHONPATH=LIB)
        t = time.monotonic()
        r = subprocess.run([sys.executable, WM, "daemon"], env=env, timeout=20, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(time.monotonic() - t, 15)


if __name__ == "__main__":
    unittest.main()
