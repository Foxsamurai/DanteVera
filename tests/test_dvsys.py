"""Tests for Settings' system layer (dvapps/dvsys.py): values that end up in Hyprland's config are checked
first. Uses the pretend laptop (FakeSys), so nothing on this PC changes. Run anywhere with python3."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config", "includes.chroot", "usr", "lib", "dantevera"))
from dvapps import dvsys  # noqa: E402


class MonitorValuesTest(unittest.TestCase):
    def test_real_resolutions_pass(self):
        for mode in ("1920x1080@60", "2880x1920@60", "3840x2160@144", "1366x768", "1920x1080@59.94", ""):
            dvsys.check_monitor({"mode": mode})
        for t in range(8):
            dvsys.check_monitor({"transform": t})
        dvsys.check_monitor({"mode": None, "transform": None})

    def test_bad_values_refused(self):
        for mode in ("auto", "1920x1080@60\nexec = rm -rf ~", "1920x1080, 0x0, 1", "x@", "1920 x 1080"):
            with self.assertRaises(RuntimeError, msg=mode):
                dvsys.check_monitor({"mode": mode})
        for t in (-1, 8, True, "1"):
            with self.assertRaises(RuntimeError, msg=repr(t)):
                dvsys.check_monitor({"transform": t})

    def test_fake_offers_only_valid_modes(self):
        fake = dvsys.FakeSys()
        for m in fake.monitors():
            for mode in m["modes"]:
                dvsys.check_monitor({"mode": mode})
        fake.set_monitor("eDP-1", mode="1920x1280@60")
        with self.assertRaises(RuntimeError):
            fake.set_monitor("eDP-1", mode="nonsense")


class RealModesMatchTest(unittest.TestCase):
    def test_modes_read_from_hyprland_pass_the_check(self):
        """Whatever monitors() offers from Hyprland's list must be accepted when picked."""
        orig = dvsys.desk.hypr_json
        dvsys.desk.hypr_json = lambda what: [{"name": "DP-1", "width": 2560, "height": 1440, "refreshRate": 143.9,
                                              "availableModes": ["2560x1440@143.91Hz", "1920x1080@60.00Hz", "800x600@56.25Hz"]}]
        try:
            mons = dvsys.Sys().monitors()
        finally:
            dvsys.desk.hypr_json = orig
        self.assertEqual(mons[0]["modes"], ["2560x1440@144", "1920x1080@60", "800x600@56"])
        for mode in mons[0]["modes"] + [f"{mons[0]['width']}x{mons[0]['height']}@{mons[0]['refresh']}"]:
            dvsys.check_monitor({"mode": mode})


if __name__ == "__main__":
    unittest.main()
