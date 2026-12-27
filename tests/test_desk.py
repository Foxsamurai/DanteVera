"""The screen setup written for Hyprland (dvapps/desk.py). Run: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import desk  # noqa: E402

SCREEN = {"name": "DP-1", "width": 1920, "height": 1080, "x": 0, "y": 0}


class DisplayConfTest(unittest.TestCase):
    def line(self, **saved):
        out = desk.display_conf({"scale": "1", "monitors": {"DP-1": saved}}, [SCREEN])
        lines = [ln for ln in out.splitlines() if ln.startswith("monitor = ")]
        self.assertEqual(len(lines), 2, out)
        return lines[0]

    def test_good_values(self):
        self.assertEqual(self.line(), "monitor = DP-1, preferred, auto, 1")
        self.assertEqual(self.line(mode="1280x720@60", position="-1920x0", transform=1),
                         "monitor = DP-1, 1280x720@60, 0x0, 1, transform, 1")     # alone: always in the corner
        self.assertEqual(self.line(mode="1366x768", transform=0), "monitor = DP-1, 1366x768, auto, 1")

    def test_a_full_disk_keeps_the_old_file(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "desktop.conf"
            self.assertTrue(desk._write(f, "one"))
            self.assertFalse(desk._write(f, "one"))
            with mock.patch.object(Path, "write_text", side_effect=OSError(28, "No space left on device")), \
                    mock.patch("sys.stderr"):
                self.assertFalse(desk._write(f, "two"))
            self.assertEqual((f.read_text(), [p.name for p in Path(t).iterdir()]), ("one", ["desktop.conf"]))
            self.assertTrue(desk._write(f, "two"))
            self.assertEqual(f.read_text(), "two")

    def test_bad_saved_values_fall_back(self):
        for mode in ("auto", "x@", "000x000", 5, ["a"], "1920x1080@60\nexec = x", "1920x1080, 0x0, 1"):
            self.assertEqual(self.line(mode=mode), "monitor = DP-1, preferred, auto, 1", mode)
        for t in ("sideways", 8, -1, 12, None, True, "", [1]):
            self.assertEqual(self.line(transform=t), "monitor = DP-1, preferred, auto, 1", t)


if __name__ == "__main__":
    unittest.main()
