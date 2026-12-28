"""Clicks work but typing doesn't (Dec 2026): the keyboard must always come back to the window you use.

PretendHyprland follows the focus rules of Hyprland 0.55.2, line by line where they matter
(FocusState.cpp, InputManager.cpp, LayerSurface.cpp, SessionLockManager.cpp), including its bug: asking for
the window that is already active does nothing while no surface has focus. The real desktop policy
(iconsgrid.FocusPolicy), desk.py and dantevera-wm's keeper run against it."""
import itertools
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_wm  # noqa: E402

sys.path.insert(0, test_wm.LIB)
from dvapps import desk, iconsgrid as ig  # noqa: E402

DESKTOP, LOCK = "desktop", "lock"


class PretendHyprland:
    def __init__(self, windows, follow=2):
        self.windows = {w["address"]: w for w in windows}
        self.follow = follow
        self.pointer = (5, 5)            # on the desktop
        self.focus_window = self.focus_surface = self.keyboard = None
        self.desktop_mode = ig.NONE
        self.locked = False
        self.events, self.requests = [], []

    # FocusState.cpp
    def raw_window_focus(self, w, surface=None):
        if w == self.focus_window and surface == self.focus_surface:
            return                        # the bug: true when both surfaces are "none"
        if self.locked:
            return
        if w is None:
            if self.focus_window is None:
                return
            self.focus_window = self.focus_surface = self.keyboard = None
            self.events.append("activewindowv2>>")
            return
        self.focus_window = w
        self.raw_surface_focus(surface or w, w)
        self.events.append("activewindowv2>>" + w.removeprefix("0x"))

    def raw_surface_focus(self, s, owner=None):
        if self.keyboard == s or (owner and self.keyboard == owner):
            return
        if self.locked and s and s != LOCK:
            return
        self.keyboard = self.focus_surface = s
        if s is None:
            self.events.append("activewindowv2>>")

    # InputManager.cpp
    def under(self):
        for w in reversed(self.windows.values()):
            if w["workspace"]["id"] == 1 and desk.inside(w, *self.pointer):
                return w["address"]
        return None

    def move(self, x, y):
        self.pointer = (x, y)
        w = self.under()
        if self.locked:
            return
        if w is None:
            if self.desktop_mode != ig.NONE:
                self.raw_surface_focus(DESKTOP)
        elif self.follow == 1:
            if self.focus_window != w:
                self.raw_window_focus(w, w)
            elif self.focus_surface != w:
                self.raw_surface_focus(w, w)

    def click(self):
        w = self.under()
        if w and self.focus_window != w:  # "window should change"
            self.raw_window_focus(w, w)

    # LayerSurface.cpp
    def desktop_commit(self, mode):
        if self.keyboard == DESKTOP and mode == ig.NONE:
            self.desktop_mode = mode
            self.raw_surface_focus(None)
            self.raw_window_focus(self.focus_window)   # refocusLastWindow
        self.desktop_mode = mode

    # SessionLockManager.cpp
    def lock(self):
        self.locked = True
        self.raw_surface_focus(None)
        self.raw_surface_focus(LOCK)

    def unlock(self):
        self.locked = False
        w = self.under()
        if w:
            self.raw_window_focus(w, w)
        if self.keyboard == LOCK:         # its surface is gone; focus_surface still points at it
            self.keyboard = None

    # hyprctl
    def hypr(self, cmd):
        self.requests.append(cmd)
        if cmd.startswith("[[BATCH]]"):
            return "".join(self.one(c.strip()) for c in cmd[9:].split(";"))
        return self.one(cmd)

    def one(self, c):
        if c.startswith("dispatch focuswindow address:"):
            self.raw_window_focus(c.split("address:")[1])
        elif c.startswith("keyword input:follow_mouse "):
            self.follow = int(c.split()[-1])
        elif c.startswith("dispatch movecursor "):
            self.move(*map(int, c.split()[-2:]))
        elif c.startswith("j/"):
            what = c[2:]
            return json.dumps({
                "activewindow": self.windows.get(self.focus_window, {}),
                "clients": list(self.windows.values()),
                "monitors": [{"id": 0, "activeWorkspace": {"id": 1}, "specialWorkspace": {"id": 0, "name": ""}}],
                "locked": {"locked": self.locked},
                "cursorpos": {"x": self.pointer[0], "y": self.pointer[1]},
                "getoption input:follow_mouse": {"int": self.follow}}[what])
        return "ok"


def window(address, x, ws=1, cls="firefox-esr", **more):
    return {"address": address, "at": [x, 100], "size": [400, 400], "workspace": {"id": ws, "name": str(ws)},
            "class": cls, "floating": True, "mapped": True, "hidden": False, "pinned": False, "fullscreen": 0} | more


GMAIL, OTHER = "0xa", "0xb"
ON_GMAIL, ON_OTHER, ON_DESKTOP = (200, 200), (700, 200), (5, 5)


class KeyboardTest(unittest.TestCase):
    def setUp(self):
        self._hypr = desk.hypr
        self.wm = test_wm.load_wm()
        self.wm.log = lambda msg: None

    def tearDown(self):
        desk.hypr = self._hypr

    def start(self, *windows, keeper=True, hand_back=True, follow=2):
        self.h = PretendHyprland(windows or (window(GMAIL, 100), window(OTHER, 600)), follow)
        desk.hypr = self.wm.desk.hypr = self.h.hypr
        self.keeper = self.wm.KeyboardKeeper() if keeper else None
        self.policy = ig.FocusPolicy(self.h.desktop_commit, None, desk.hand_keyboard_back if hand_back else None)
        self.on_desktop = False
        self.wait = None

    def settle(self):
        """Everything that listens to Hyprland gets its events."""
        for _ in range(6):
            events, self.h.events = self.h.events, []
            for e in events:
                name, _, data = e.partition(">>")
                self.policy.window_focused("x" if data else "")
                if self.keeper:
                    self.keeper.event(name, data)
            if self.keeper:
                self.wait = self.keeper.check()
            if not self.h.events:
                return
        self.fail("focus went back and forth without end")

    def point(self, where):
        self.h.move(*where)
        now = self.h.under() is None
        if self.on_desktop and not now:
            self.policy.pointer_left()
        self.on_desktop = now
        self.settle()

    def click(self, where):
        self.point(where)
        self.h.click()
        if self.on_desktop:
            self.policy.clicked()
            self.h.move(*where)            # icons.take_keyboard
        self.settle()

    def test_the_bug_is_real(self):
        """Without the fixes: click the desktop, go back, and the same window can't be typed in."""
        self.start(keeper=False, hand_back=False)
        self.click(ON_GMAIL)
        self.assertEqual(self.h.keyboard, GMAIL)
        self.click(ON_DESKTOP)
        self.click(ON_GMAIL)
        self.assertIsNone(self.h.keyboard)                 # clicks work, typing doesn't…
        self.h.hypr(f"dispatch focuswindow address:{GMAIL}")
        self.assertIsNone(self.h.keyboard)                 # …and asking for the window doesn't help
        self.click(ON_OTHER)
        self.click(ON_GMAIL)
        self.assertEqual(self.h.keyboard, GMAIL)           # …until you switch windows and back

    def test_pointer_off_the_window_keeps_typing(self):
        """Moving the pointer off the window, without a click, changes nothing (Dec 2026)."""
        self.start()
        self.click(ON_GMAIL)
        for where in (ON_DESKTOP, ON_OTHER, ON_DESKTOP, ON_GMAIL):
            self.point(where)
            self.assertEqual(self.h.keyboard, GMAIL, where)

    def test_click_the_desktop_and_back(self):
        for keeper, hand_back in ((True, True), (False, True), (True, False)):   # each fix is enough by itself
            for windows in ((), (window(GMAIL, 100),)):    # with another window open, and with only this one
                with self.subTest(keeper=keeper, hand_back=hand_back, windows=len(windows)):
                    self.start(*windows, keeper=keeper, hand_back=hand_back)
                    self.click(ON_GMAIL)
                    self.click(ON_DESKTOP)
                    self.assertEqual(self.h.keyboard, DESKTOP)
                    self.point(ON_GMAIL)
                    self.assertEqual(self.h.keyboard, GMAIL)
                    self.assertEqual(self.h.follow, 2)

    def test_unlocking(self):
        for windows in ((), (window(GMAIL, 100),)):
            for pointer in (ON_DESKTOP, ON_GMAIL):
                with self.subTest(windows=len(windows), pointer=pointer):
                    self.start(*windows)
                    self.click(ON_GMAIL)
                    self.point(pointer)
                    self.h.lock()
                    self.settle()
                    self.assertEqual(self.wait, 1.0)       # keeps looking while locked, touches nothing
                    self.assertEqual(self.h.keyboard, LOCK)
                    self.h.unlock()
                    self.settle()
                    self.click(ON_GMAIL)
                    self.assertEqual(self.h.keyboard, GMAIL)

    def test_unlocking_was_broken(self):
        self.start(keeper=False)
        self.click(ON_GMAIL)
        self.h.pointer = ON_DESKTOP
        self.h.lock()
        self.h.unlock()
        self.h.pointer = ON_GMAIL
        self.h.click()
        self.assertIsNone(self.h.keyboard)

    def test_only_window_waits_for_the_pointer(self):
        self.start(window(GMAIL, 100), hand_back=False)
        self.click(ON_GMAIL)
        self.h.raw_surface_focus(None)                     # some panel let go
        self.h.pointer = ON_DESKTOP
        self.settle()
        self.assertIsNone(self.h.keyboard)
        self.assertEqual(self.wait, 0.5)
        self.h.pointer = ON_GMAIL
        self.settle()
        self.assertEqual(self.h.keyboard, GMAIL)
        self.assertIsNone(self.wait)

    def test_nothing_open(self):
        self.start(window(GMAIL, 100, ws=-98))
        self.point(ON_DESKTOP)
        self.h.events.append("activewindowv2>>")
        self.settle()
        self.assertIsNone(self.wait)
        self.assertFalse(self.keeper.lost)

    def test_minimized_window_left_alone(self):
        self.start(window(GMAIL, 100, ws=-98))
        self.h.focus_window = GMAIL
        self.h.events.append("activewindowv2>>")
        self.settle()
        self.assertIsNone(self.wait)                       # no polling
        self.assertTrue(self.keeper.lost)                  # but it's remembered for when it comes back
        self.assertIsNone(desk.hand_keyboard_back())
        self.assertFalse([r for r in self.h.requests if "focuswindow" in r])

    def test_fullscreen_window_not_switched_away(self):
        self.start(window(GMAIL, 100, fullscreen=2), window(OTHER, 600))
        self.click(ON_GMAIL)
        self.h.raw_surface_focus(None)
        self.settle()
        self.assertEqual(self.h.keyboard, GMAIL)
        self.assertFalse([r for r in self.h.requests if f"focuswindow address:{OTHER}" in r])

    def test_healthy_desktop_is_left_alone(self):
        self.start()
        self.click(ON_GMAIL)
        self.click(ON_OTHER)
        self.assertFalse([r for r in self.h.requests if not r.startswith("j/")])
        self.assertIsNone(self.wait)

    def test_any_way_around_the_desktop(self):
        """Whatever you did before, click a window and it can be typed in."""
        moves = {"desktop": lambda: self.point(ON_DESKTOP), "click desktop": lambda: self.click(ON_DESKTOP),
                 "over a": lambda: self.point(ON_GMAIL), "click a": lambda: self.click(ON_GMAIL),
                 "click b": lambda: self.click(ON_OTHER), "escape": lambda: (self.policy.escape(), self.settle()),
                 "lock": lambda: (self.h.lock(), self.settle(), self.h.unlock(), self.settle())}
        for windows in ((), (window(GMAIL, 100),)):
            for steps in itertools.product(moves, repeat=4):
                self.start(*windows)
                for s in steps:
                    moves[s]()
                self.click(ON_GMAIL)
                self.assertEqual(self.h.keyboard, GMAIL, steps)
                self.assertEqual(self.h.follow, 2)

    def test_pointer_on_window(self):
        self.start(window(GMAIL, 100), window(OTHER, 600, ws=3))
        for where, want in ((ON_GMAIL, True), (ON_DESKTOP, False), (ON_OTHER, False)):
            self.h.pointer = where
            self.assertEqual(desk.pointer_on_window(), want)


class RenameClickTest(unittest.TestCase):
    """popup-click runs on every click: it tells the desktop when you click while a name is being typed."""

    def clicks(self, name, flag):
        with tempfile.TemporaryDirectory() as run:
            prog, got, ready = (os.path.join(run, n) for n in (name, "got", "ready"))
            with open(prog, "w") as f:
                f.write("import signal, sys\nsignal.signal(signal.SIGUSR2, lambda *_: (open(sys.argv[1], 'w').close(), sys.exit()))\n"
                        "open(sys.argv[2], 'w').close()\nsignal.pause()\n")
            p = subprocess.Popen([sys.executable, prog, got, ready])
            try:
                end = time.monotonic() + 10
                while not os.path.exists(ready) and time.monotonic() < end:
                    time.sleep(0.02)
                if flag:
                    with open(os.path.join(run, "dantevera-desktop.renaming"), "w") as f:
                        f.write(f"{p.pid}\n")
                r = subprocess.run(["sh", os.path.join(test_wm.LIB, "popup-click")], capture_output=True, text=True,
                                   env=dict(os.environ, XDG_RUNTIME_DIR=run), timeout=10)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
                try:
                    p.wait(0.5)
                except subprocess.TimeoutExpired:
                    pass
                return os.path.exists(got)
            finally:
                p.kill()
                p.wait()

    def test_told_only_while_renaming(self):
        self.assertTrue(self.clicks("dantevera-icons", True))
        self.assertFalse(self.clicks("dantevera-icons", False))

    def test_never_signals_another_program(self):
        self.assertFalse(self.clicks("something-else", True))   # a leftover file, and the number was reused


if __name__ == "__main__":
    unittest.main()
