"""Several screens: how they fit together (dvapps/screens.py), what goes into display.conf (dvapps/desk.py) and
windows coming back when a screen is turned, moved or unplugged (dantevera-wm). Uses a pretend Hyprland. Linux only."""
import importlib.machinery
import importlib.util
import json
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "config/includes.chroot/usr/lib/dantevera"
sys.path.insert(0, str(LIB))
from dvapps import desk, screens  # noqa: E402


def monitor(name, x, y, w=1920, h=1080, transform=0, id=0, ws=1, scale=1, focused=False):
    return {"name": name, "id": id, "x": x, "y": y, "width": w, "height": h, "transform": transform, "scale": scale,
            "activeWorkspace": {"id": ws}, "specialWorkspace": {"id": 0, "name": ""}, "reserved": [0, 36, 0, 0], "focused": focused}


class Fit(unittest.TestCase):
    A = (0, 0, 1920, 1080)

    def test_good_arrangement_stays(self):
        old = {"A": self.A, "B": (1920, -300, 1080, 1920)}
        self.assertEqual(screens.tidy({"A": (1920, 1080), "B": (1080, 1920)}, old), {"A": (0, 300), "B": (1920, 0)})

    def test_away_from_the_top_left_corner(self):
        old = {"A": (3000, 2000, 1920, 1080), "B": (4920, 2000, 1920, 1080)}
        self.assertEqual(screens.tidy({"A": (1920, 1080), "B": (1920, 1080)}, old), {"A": (0, 0), "B": (1920, 0)})

    def test_turning_keeps_the_side_without_overlap_or_gap(self):
        old = {"A": self.A, "B": (1920, 0, 1920, 1080)}
        self.assertEqual(screens.tidy({"A": (1920, 1080), "B": (1080, 1920)}, old), {"A": (0, 0), "B": (1920, 0)})
        self.assertEqual(screens.tidy({"A": (1080, 1920), "B": (1920, 1080)}, old), {"A": (0, 0), "B": (1080, 0)})
        old = {"A": (0, 0, 1080, 1920), "B": (1080, 0, 1920, 1080)}     # and back
        self.assertEqual(screens.tidy({"A": (1920, 1080), "B": (1920, 1080)}, old), {"A": (0, 0), "B": (1920, 0)})

    def test_dropped_on_top_or_far_away(self):
        both = {"A": (1920, 1080), "B": (1920, 1080)}
        self.assertEqual(screens.tidy(both, {"A": self.A, "B": (1500, 100, 1920, 1080)}), {"A": (0, 0), "B": (1920, 100)})
        self.assertEqual(screens.tidy(both, {"A": self.A, "B": (0, 9000, 1920, 1080)}), {"A": (0, 0), "B": (0, 1080)})

    def test_anything_ends_up_reachable(self):
        r = random.Random(4)
        for _ in range(1500):
            names = "ABCDE"[:r.randint(1, 5)]
            shapes = [(1920, 1080), (1080, 1920), (2560, 1440), (1440, 960), (3440, 1440)]
            sizes = {n: r.choice(shapes) for n in names}
            old = {n: (r.randint(-6000, 6000), r.randint(-4000, 4000), *r.choice(shapes)) for n in names}
            pos = screens.tidy(sizes, old)
            boxes = {n: (*pos[n], *sizes[n]) for n in names}
            self.assertTrue(screens.fits(boxes), (sizes, old, pos))
            self.assertEqual((min(b[0] for b in boxes.values()), min(b[1] for b in boxes.values())), (0, 0))
            self.assertEqual(screens.tidy(sizes, boxes), pos)       # settled: doing it again changes nothing

    def test_slots(self):
        self.assertEqual(screens.slots({}, ["A", "B"]), {"A": 0, "B": 1})
        saved = {"A": {"slot": 0}, "B": {"slot": 1}}
        self.assertEqual(screens.slots(saved, ["B", "A"]), {"B": 1, "A": 0})     # B moved to the left: keeps its windows
        self.assertEqual(screens.slots(saved, ["C", "A"]), {"A": 0, "C": 2})     # B is only unplugged
        self.assertEqual(screens.slots({"A": {"slot": 0}, "B": {"slot": 0}}, ["A", "B"]), {"A": 0, "B": 1})
        self.assertEqual(screens.slots({"A": {"slot": "x"}, "B": {"slot": 99}}, ["A", "B"]), {"A": 0, "B": 1})


class DisplayConf(unittest.TestCase):
    MONS = [monitor("A", 0, 0), monitor("B", 1920, 0, id=1, ws=6)]

    def lines(self, saved, mons=None, scale="1"):
        out = desk.display_conf({"scale": scale, "monitors": saved}, mons or self.MONS)
        return [ln for ln in out.splitlines() if ln.startswith("monitor = ")][:-1]

    def test_turning_the_left_screen_moves_the_right_one(self):
        saved = {"A": {"position": "0x0", "area": "1920x1080", "transform": 1}, "B": {"position": "1920x0", "area": "1920x1080"}}
        self.assertEqual(self.lines(saved), ["monitor = A, preferred, 0x0, 1, transform, 1", "monitor = B, preferred, 1080x0, 1"])
        saved["A"]["transform"] = 0                                 # and back: exactly as it was
        self.assertEqual(self.lines(saved), ["monitor = A, preferred, 0x0, 1", "monitor = B, preferred, 1920x0, 1"])

    def test_one_screen_left_goes_to_the_corner(self):
        self.assertEqual(self.lines({"A": {"position": "0x0"}, "B": {"position": "1920x500"}}, self.MONS[1:]),
                         ["monitor = B, preferred, 0x0, 1"])

    def test_auto_size_is_the_same_when_turned(self):
        for size in ((60, 34), None):
            with mock.patch.object(desk, "_edid_size_cm", return_value=size):
                flat, up = (desk.auto_scale(monitor("A", 0, 0, 3840, 2160, t)) for t in (0, 1))
                self.assertEqual(flat, up)
                self.assertGreater(flat, 1)

    def test_workspaces_stay_with_their_screen(self):
        s = {"monitors": {"A": {"position": "1920x0", "slot": 0}, "B": {"position": "0x0", "slot": 1}}}
        conf = "\n".join(desk.workspace_conf(s, self.MONS))
        self.assertIn("workspace = 1, monitor:A, persistent:true, default:true", conf)
        self.assertIn("workspace = 6, monitor:B, persistent:true, default:true", conf)


class Saving(unittest.TestCase):
    """desk.arrange, desk.apply and desk.turn with a pretend Hyprland, in a folder of their own."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d, self.sent = Path(self.tmp.name), []
        self.mons = [monitor("eDP-1", 0, 0), monitor("B", 1920, 0, id=1, ws=6)]
        for name, value in (("SETTINGS", d / "s.json"), ("DISPLAY_CONF", d / "display.conf"), ("DESKTOP_CONF", d / "desktop.conf"),
                            ("LAYOUT", d / "layout.jsonc"), ("SIZE_CSS_PATH", d / "size.css"), ("TURNED", d / "turned"),
                            ("hypr", lambda c: self.sent.append(c) or ""), ("hypr_json", lambda w: self.mons if w == "monitors" else None),
                            ("_sock", lambda n: "x"), ("_edid_size_cm", lambda n: None), ("_swaync", mock.Mock()), ("_gnome_settings", mock.Mock()),
                            ("_firefox_titlebar", mock.Mock()), ("desktop_running", lambda: True), ("_cursor_theme", lambda: "x"), ("subprocess", mock.Mock())):
            p = mock.patch.object(desk, name, value)
            p.start()
            self.addCleanup(p.stop)

    def conf(self):
        return [ln for ln in desk.DISPLAY_CONF.read_text().splitlines() if ln.startswith("monitor = ")][:-1]

    def test_arrange_turn_and_back(self):
        desk.arrange({"eDP-1": (5000, 700), "B": (3080, 700)})      # B dragged to the left, far from the corner
        self.assertEqual(self.conf(), ["monitor = eDP-1, preferred, 1920x0, 1", "monitor = B, preferred, 0x0, 1"])
        saved = desk.load()["monitors"]
        self.assertEqual((saved["eDP-1"]["slot"], saved["B"]["slot"]), (0, 1))      # the workspaces didn't swap
        self.assertIn("workspace = 1, monitor:eDP-1", desk.DESKTOP_CONF.read_text())
        self.mons[0]["x"], self.mons[1]["x"] = 1920, 0
        desk.set_value("monitors", {**saved, "B": {**saved["B"], "transform": 1}})
        self.assertEqual(self.conf(), ["monitor = eDP-1, preferred, 1080x0, 1", "monitor = B, preferred, 0x0, 1, transform, 1"])
        with self.assertRaises(ValueError):
            desk.arrange({"B": (0, 0)})

    def test_taskbar_fits_the_narrowest_screen(self):
        def bar():
            d = json.loads(desk.LAYOUT.read_text().split("\n", 1)[1])
            return "custom/stats" in d["modules-right"], "Search" in d["custom/search"]["format"]
        desk.apply()
        self.assertEqual(bar(), (False, True))            # two wide screens: everything spelled out
        desk.fit_bar([1920, 1080])                        # one on its side: the clock must not fall off the edge
        self.assertEqual(bar(), (True, False))
        self.assertIn('"format": "\\u00a0"', desk.LAYOUT.read_text())      # its icon stays: Waybar hides an empty button
        desk.fit_bar([1920, 1366])                        # with a battery, updates and two windows, the word doesn't fit
        self.assertEqual(bar(), (True, False))
        desk.fit_bar([1920, 1440])
        self.assertEqual(bar(), (True, True))
        desk.set_value("taskbar_stats", "shown")          # asked for by hand: kept
        desk.fit_bar([1920, 1440])
        self.assertEqual(bar(), (False, True))

    def test_places_saved_by_the_old_tool(self):
        desk.save({"monitors": {"eDP-1": {"position": "0x0"}, "B": {"position": "1920x0"}}})
        desk.apply()
        self.assertEqual(desk.load()["monitors"]["B"], {"position": "1920x0", "area": "1920x1080", "slot": 1})

    def test_tablet_turned(self):
        desk.save({"monitors": {"eDP-1": {"position": "0x0", "area": "1920x1080"}, "B": {"position": "1920x0", "area": "1920x1080"}}})
        desk.TURNED.write_text("1")
        desk.apply()
        want = ("[[BATCH]]keyword monitor eDP-1, preferred, 0x0, 1, transform, 1;keyword monitor B, preferred, 1080x0, 1;"
                "keyword input:touchdevice:transform 1;keyword input:tablet:transform 1")
        self.assertIn(want, self.sent)                              # reloading doesn't put it upright
        self.assertEqual(desk.load()["monitors"]["eDP-1"].get("transform"), None)
        desk.forget_turn()
        self.assertIsNone(desk.turned())


class Hyprland:
    """Enough of Hyprland to move windows around: screens, windows, workspace rules."""

    def __init__(self, mons):
        self.mons, self.sent = mons, []
        self.rules = [{"workspaceString": str(i * 5 + k), "monitor": m["name"]} for i, m in enumerate(mons) for k in range(1, 6)]
        self.windows = {}

    def window(self, a, x, y, w=800, h=600, ws=1, mon=0, **more):
        self.windows[a] = {"address": a, "at": [x, y], "size": [w, h], "workspace": {"id": ws}, "monitor": mon, "floating": True, "class": "app", **more}

    def unplug(self, name, to):
        """Like Hyprland: its workspaces go to another screen, windows keep their place seen from its corner."""
        old, new = (next(m for m in self.mons if m["name"] == n) for n in (name, to))
        self.mons.remove(old)
        for c in self.windows.values():
            if c["monitor"] == old["id"]:
                c["monitor"] = new["id"]
                c["at"] = [c["at"][0] - old["x"] + new["x"], c["at"][1] - old["y"] + new["y"]]

    def json(self, what):
        return {"monitors": self.mons, "clients": list(self.windows.values()), "workspacerules": self.rules,
                "cursorpos": {"x": 10, "y": 10}}.get(what)

    def hypr(self, cmd):
        self.sent.append(cmd)
        m = re.fullmatch(r"dispatch (resize|move)windowpixel exact (-?\d+) (-?\d+),address:(\w+)", cmd)
        if m:
            self.windows[m[4]]["size" if m[1] == "resize" else "at"] = [int(m[2]), int(m[3])]
        m = re.fullmatch(r"dispatch movetoworkspacesilent (\d+),address:(\w+)", cmd)
        if m:
            c = self.windows[m[2]]
            c["workspace"] = {"id": int(m[1])}
            c["monitor"] = next(x["id"] for x in self.mons for r in self.rules
                                if r["workspaceString"] == m[1] and r["monitor"] == x["name"])
        return ""


class Rescue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.tmp.name, "DV_LIB": str(LIB)})
        env.start()
        self.addCleanup(env.stop)
        loader = importlib.machinery.SourceFileLoader("dantevera_wm_s", str(ROOT / "config/includes.chroot/usr/bin/dantevera-wm"))
        self.wm = importlib.util.module_from_spec(importlib.util.spec_from_loader("dantevera_wm_s", loader))
        loader.exec_module(self.wm)
        self.h = Hyprland([monitor("A", 0, 0, id=0, ws=1, focused=True), monitor("B", 1920, 0, id=1, ws=6)])
        for name, fn in (("hypr", self.h.hypr), ("hypr_json", self.h.json), ("titlebar_height", lambda: 30), ("fit_bar", mock.Mock())):
            p = mock.patch.object(desk, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def in_reach(self, a):
        """All of it, with its title bar, on the screen it belongs to and below the taskbar."""
        c = self.h.windows[a]
        m = next(m for m in self.h.mons if m["id"] == c["monitor"])
        x, y, w, h = m["x"], m["y"], *desk.area_now(m)
        return x <= c["at"][0] and y + 36 + 30 <= c["at"][1] and c["at"][0] + c["size"][0] <= x + w and c["at"][1] + c["size"][1] <= y + h

    def test_nothing_changed_nothing_moves(self):
        self.h.window("0xa", -300, 5)
        self.assertFalse(self.wm.screens_changed())     # the first look only remembers
        self.assertFalse(self.wm.screens_changed())
        self.assertEqual(self.h.sent, [])

    def test_screen_turned_sideways(self):
        self.h.window("0xa", 100, 100)
        self.h.window("0xb", 3000, 300, ws=6, mon=1)    # would be to the right of the turned screen
        self.wm.screens_changed()
        self.h.mons[1]["transform"] = 1
        self.assertFalse(self.in_reach("0xb"))
        self.assertTrue(self.wm.screens_changed())
        self.assertTrue(self.in_reach("0xb"))
        self.assertEqual(self.h.windows["0xb"]["size"], [800, 600])
        self.assertEqual(self.h.windows["0xa"]["at"], [100, 100])   # the other screen is left alone

    def test_screen_moved_takes_its_windows_along(self):
        self.h.window("0xb", 2020, 300, ws=6, mon=1)
        self.wm.screens_changed()
        self.h.mons[0]["y"], self.h.mons[1]["x"] = 1080, 0          # B now above A
        self.wm.screens_changed()
        self.assertEqual(self.h.windows["0xb"]["at"], [100, 300])
        self.assertIn("keyword misc:mouse_move_focuses_monitor 1", self.h.sent)     # bars and wallpaper placed again

    def test_screens_swapped(self):
        self.h.window("0xa", 100, 100)
        self.h.window("0xb", 2020, 300, ws=6, mon=1)
        self.wm.screens_changed()
        self.h.mons[0]["x"], self.h.mons[1]["x"] = 1920, 0
        self.wm.screens_changed()
        self.assertEqual((self.h.windows["0xa"]["at"], self.h.windows["0xb"]["at"]), ([2020, 100], [100, 300]))

    def test_maximized_and_snapped_fill_the_new_shape(self):
        self.h.window("0xa", 1920, 66, 1920, 1014, ws=6, mon=1)
        self.h.window("0xb", 1928, 74, 948, 998, ws=6, mon=1)
        self.h.window("0xc", 1928, 74, 948, 998, ws=6, mon=1)
        Path(self.wm.STATE).write_text(json.dumps({"0xa": [1, 2, 3, 4], "zone:0xb": "L"}))
        self.wm.screens_changed()
        self.h.mons[1]["transform"] = 1
        self.wm.screens_changed()
        self.assertEqual((self.h.windows["0xa"]["at"], self.h.windows["0xa"]["size"]), ([1920, 66], [1080, 1854]))
        self.assertAlmostEqual(self.h.windows["0xb"]["size"][0], 1080 / 2, delta=20)
        self.assertGreater(self.h.windows["0xb"]["size"][1], 1700)
        self.assertEqual(self.h.windows["0xc"]["size"], [948, 998])

    def test_unplugged_and_back(self):
        self.h.window("0xa", 100, 100)
        self.h.window("0xb", 2020, 300, ws=6, mon=1)
        self.h.window("0xc", 2500, 200, ws=8, mon=1)    # on another workspace of that screen
        self.h.window("0xd", 2500, 200, ws=8, mon=1)
        self.h.window("0xe", 2500, 200, ws=-99, mon=1)  # minimized: stays minimized
        self.wm.screens_changed()
        b = dict(self.h.mons[1])
        self.h.unplug("B", "A")
        self.wm.screens_changed()
        for a in ("0xb", "0xc", "0xd"):
            self.assertEqual(self.h.windows[a]["workspace"]["id"], 1)       # the one you're looking at
            self.assertTrue(self.in_reach(a))
        self.assertEqual(self.h.windows["0xe"]["workspace"]["id"], -99)
        self.h.windows["0xd"]["workspace"] = {"id": 3}                      # you put this one somewhere yourself
        self.h.mons.append(b)
        self.wm.screens_changed()
        self.assertEqual((self.h.windows["0xb"]["workspace"]["id"], self.h.windows["0xb"]["at"]), (6, [2020, 300]))
        self.assertEqual((self.h.windows["0xc"]["workspace"]["id"], self.h.windows["0xc"]["at"]), (8, [2500, 200]))
        self.assertEqual(self.h.windows["0xd"]["workspace"]["id"], 3)
        self.assertEqual(self.h.windows["0xa"]["at"], [100, 100])

    def test_unplugged_while_its_workspace_is_showing(self):
        self.h.window("0xb", 2020, 300, ws=6, mon=1)
        self.wm.screens_changed()
        self.h.unplug("B", "A")
        self.h.mons[0]["activeWorkspace"] = {"id": 6}   # Hyprland shows the workspace that moved over
        self.wm.screens_changed()
        self.assertEqual(self.h.windows["0xb"]["workspace"]["id"], 1)
        self.assertEqual(self.h.sent[-1], "dispatch workspace 1")

    def test_all_screens_asleep(self):
        self.h.window("0xb", 2020, 300, ws=6, mon=1)
        self.wm.screens_changed()
        mons, self.h.mons[:] = list(self.h.mons), []
        self.assertFalse(self.wm.screens_changed())
        self.h.mons[:] = mons
        self.assertFalse(self.wm.screens_changed())
        self.assertEqual(self.h.sent, [])

    def test_looks_twice_after_an_event(self):
        with mock.patch.object(self.wm, "screens_changed") as look, mock.patch.object(desk, "apply") as apply, \
                mock.patch.object(self.wm.time, "monotonic") as now:
            now.return_value = 100.0
            k = self.wm.ScreenKeeper()
            self.assertIsNone(k.check())
            k.event("openwindow")
            self.assertIsNone(k.check())
            k.event("monitoradded")
            self.assertAlmostEqual(k.check(), .5)
            now.return_value = 100.6
            self.assertAlmostEqual(k.check(), 1.9)
            now.return_value = 103.0
            self.assertIsNone(k.check())
            self.assertEqual((look.call_count, apply.call_count), (3, 1))
            k.event("monitorremoved")               # its workspaces leave the taskbar too, after the windows moved
            look.return_value = False               # all screens asleep: nothing to do yet
            now.return_value = 103.6
            k.check()
            self.assertEqual(apply.call_count, 1)
            look.return_value = True
            now.return_value = 106.0
            k.check()
            self.assertEqual(apply.call_count, 2)


if __name__ == "__main__":
    unittest.main()
