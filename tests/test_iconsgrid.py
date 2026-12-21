"""Tests for the desktop icons' logic (dvapps/iconsgrid.py). Run: python3 -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import iconsgrid as ig  # noqa: E402


class GridTest(unittest.TestCase):
    def test_fills_width(self):
        g = ig.Grid(1920, 1044, 100, 104)
        self.assertEqual(g.cols, (1920 - 2 * ig.SIDE) // 100)
        self.assertAlmostEqual(g.left + g.cols * g.pitch_x, 1920 - ig.SIDE)
        self.assertGreaterEqual(g.pitch_x, 100)

    def test_tall_screen_rows_not_spread_too_far(self):
        g = ig.Grid(1000, 1900, 100, 104)
        self.assertLessEqual(g.pitch_y, 104 * 1.25)

    def test_cell_at_and_rect(self):
        g = ig.Grid(1280, 720, 100, 104)
        x, y, w, h = g.rect(3, 2)
        self.assertEqual(g.cell_at(x + w / 2, y + h / 2), (3, 2))
        self.assertEqual(g.cell_at(-50, -50), (0, 0))
        self.assertEqual(g.cell_at(99999, 99999), (g.cols - 1, g.rows - 1))


class PlaceTest(unittest.TestCase):
    def setUp(self):
        self.g = ig.Grid(1280, 720, 100, 104)   # 12 x 6

    def test_saved_then_free_down_columns(self):
        p = ig.place(["a", "b", "c", "d"], {"b": [0, 0], "d": [5, 3]}, self.g)
        self.assertEqual(p, {"b": (0, 0), "d": (5, 3), "a": (0, 1), "c": (0, 2)})

    def test_conflict_first_wins(self):
        p = ig.place(["a", "b"], {"a": [1, 1], "b": [1, 1]}, self.g)
        self.assertEqual(p["a"], (1, 1))
        self.assertEqual(p["b"], (0, 0))

    def test_off_grid_saved_falls_back_but_is_kept(self):
        saved = {"a": [40, 1]}
        p = ig.place(["a"], saved, self.g)
        self.assertEqual(p["a"], (0, 0))
        self.assertEqual(saved["a"], [40, 1])   # going back to the big screen puts it back

    def test_pending_beats_saved(self):
        p = ig.place(["a", "b"], {"a": [0, 0]}, self.g, pending={"b": [0, 0]})
        self.assertEqual(p["b"], (0, 0))
        self.assertEqual(p["a"], (0, 1))

    def test_full_grid_goes_past_edge(self):
        g = ig.Grid(300, 300, 100, 104)   # 2 x 2
        p = ig.place(list("abcde"), {}, g)
        self.assertEqual(len(set(p.values())), 5)
        self.assertFalse(g.inside(*p["e"]))

    def test_move_group_keeps_shape_and_avoids_others(self):
        p = {"a": (0, 0), "b": (0, 1), "x": (3, 1)}
        out = ig.move_group(p, ["a", "b"], "a", (3, 0), self.g)
        self.assertEqual(out["a"], (3, 0))
        self.assertNotEqual(out["b"], (3, 1))   # x is there
        self.assertEqual(out["x"], (3, 1))
        self.assertEqual(len(set(out.values())), 3)

    def test_neighbour_and_find(self):
        p = {"a": (0, 0), "b": (0, 1), "c": (1, 0), "d": (2, 3)}
        self.assertEqual(ig.neighbour(p, "a", "down"), "b")
        self.assertEqual(ig.neighbour(p, "a", "right"), "c")
        self.assertEqual(ig.neighbour(p, "b", "up"), "a")
        self.assertIsNone(ig.neighbour(p, "a", "up"))
        order = [("a", "Firefox"), ("b", "Files"), ("c", "Trash")]
        self.assertEqual(ig.find_prefix(order, "fil"), "b")
        self.assertEqual(ig.find_prefix(order, "f"), "a")
        self.assertEqual(ig.find_prefix(order, "f", after="a"), "b")   # same letter again: next one
        self.assertIsNone(ig.find_prefix(order, "z"))

    def test_sort_trash_and_shortcuts_first(self):
        items = [("z.txt", "z.txt", False, "text", 1, 1), ("Folder", "Folder", True, "", 0, 2),
                 (ig.TRASH, "Trash", True, "", 0, 0), ("browser.desktop", "Firefox", False, "", 0, 0)]
        self.assertEqual(ig.sort_names(items), [ig.TRASH, "browser.desktop", "Folder", "z.txt"])


class ScreensTest(unittest.TestCase):
    def test_screen_dirs(self):
        self.assertEqual(ig.screen_dir("/h/Desktop", 1), Path("/h/Desktop"))
        self.assertEqual(ig.screen_dir("/h/Desktop", 3), Path("/h/Desktop/Screen 3"))

    def test_hidden_on_main(self):
        self.assertTrue(ig.hidden_on_main("Screen 2", 2))
        self.assertFalse(ig.hidden_on_main("Screen 3", 2))   # that screen is unplugged: show its folder
        self.assertFalse(ig.hidden_on_main("Screen 1", 3))
        self.assertFalse(ig.hidden_on_main("Screen 2 old", 2))
        self.assertTrue(ig.hidden_on_main(ig.TRASH, 1))

    def test_order_by_position(self):
        self.assertEqual(ig.order_monitors([(1920, 0, 1920, 1080), (0, 0, 1920, 1080)]), [1, 0])

    def test_order_by_hyprland(self):
        geoms = [(0, 0, 1920, 1080), (1920, 0, 2560, 1440)]
        mons = [{"name": "DP-1", "x": 0, "y": 0}, {"name": "HDMI-A-1", "x": 1920, "y": 0}]
        # the saved arrangement says HDMI is on the left
        order = lambda s, ms: sorted(ms, key=lambda m: m["name"] != "HDMI-A-1")  # noqa: E731
        self.assertEqual(ig.order_monitors(geoms, mons, {}, order), [1, 0])

    def test_unique_name(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(ig.unique_name(t, "a.txt"), "a.txt")
            Path(t, "a.txt").touch()
            Path(t, "New folder").mkdir()
            self.assertEqual(ig.unique_name(t, "a.txt"), "a (2).txt")
            self.assertEqual(ig.unique_name(t, "New folder"), "New folder (2)")


class ImportTest(unittest.TestCase):
    ITEMS = ("[browser.desktop]\npos=@Point(20 32)\n\n[trash-can.desktop]\npos=@Point(20 146)\n\n"
             "[Projects]\npos=@Point(124 32)\n\n[shopping%20list.txt]\npos=@Point(20 260)\n\n"
             "[Robotnik%20notes]\npos=@Point(332 260)\n\n[caf%C3%A9]\npos=@Point(436 32)\n\n[a\\b]\npos=@Point(20 374)\n")
    SETTINGS = "[Desktop]\nWorkAreaMargins=20, 32, 20, 16\nDesktopCellMargins=@Size(4 10)\n"

    def test_cells(self):
        p = ig.pcmanfm_positions(self.ITEMS, self.SETTINGS)
        self.assertEqual(p["browser.desktop"], (0, 0))
        self.assertEqual(p[ig.TRASH], (0, 1))
        self.assertEqual(p["Projects"], (1, 0))
        self.assertEqual(p["shopping list.txt"], (0, 2))
        self.assertEqual(p["Robotnik notes"], (3, 2))   # gaps between columns are kept
        self.assertEqual(p["café"], (4, 0))
        self.assertEqual(p["a/b"], (0, 3))

    def test_learned_column_width(self):
        # widened gap (pcmanfm-qt's fitted grid): pitch = learned column + 2 * (gap - 4)
        items = "[a]\npos=@Point(30 32)\n\n[b]\npos=@Point(270 32)\n"
        p = ig.pcmanfm_positions(items, "[Desktop]\nWorkAreaMargins=30, 32, 30, 16\nDesktopCellMargins=@Size(10 10)\n", 108)
        self.assertEqual(p["b"], (2, 0))   # 240 / 120 = 2 columns, not 1

    def test_import_files_and_kept_shapes(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "desktop-items-0.conf").write_text(self.ITEMS)
            Path(t, "settings.conf").write_text(self.SETTINGS)
            Path(t, "layout-portrait.conf").write_text("[Projects]\npos=@Point(20 32)\n")
            Path(t, "layout-portrait.grid").write_text("WorkAreaMargins=20, 32, 20, 16\n")
            data = ig.import_pcmanfm(t, Path(t, "nocache"), "landscape")
            self.assertEqual(ig.saved_for(data, 1, "landscape")["Projects"], [1, 0])
            self.assertEqual(ig.saved_for(data, 1, "portrait"), {"Projects": [0, 0]})

    def test_nothing_to_import(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(ig.import_pcmanfm(t, Path(t, "x"))["screens"], {})

    def test_keep_use_and_file(self):
        data = ig.empty_positions()
        ig.set_saved(data, 1, "landscape", {"a": (1, 2)})
        ig.keep(data, "landscape")
        ig.set_saved(data, 1, "landscape", {"a": (5, 5)})
        ig.use(data, "landscape")
        self.assertEqual(ig.saved_for(data, 1, "landscape"), {"a": [1, 2]})
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "sub", "pos.json")
            ig.save_positions(data, f)
            self.assertEqual(ig.load_positions(f)["screens"], data["screens"])
            f.write_text("not json")
            self.assertIsNone(ig.load_positions(f))


class SettingsTest(unittest.TestCase):
    def test_defaults_without_files(self):
        old = ig.PCMANFM, ig.PCMANFM_DEFAULTS
        try:
            ig.PCMANFM = ig.PCMANFM_DEFAULTS = Path("/nonexistent")
            s = ig.desktop_settings()
        finally:
            ig.PCMANFM, ig.PCMANFM_DEFAULTS = old
        self.assertEqual((s["mode"], s["icon"], s["gap_x"], s["gap_y"]), ("zoom", 48, 4, 10))

    def test_reads_dantevera_defaults(self):
        old = ig.PCMANFM_DEFAULTS
        try:
            ig.PCMANFM_DEFAULTS = Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/share/dantevera/pcmanfm-qt-settings.conf"
            s = ig.desktop_settings()
        finally:
            ig.PCMANFM_DEFAULTS = old
        self.assertEqual(s["font"], "IBM Plex Sans 10")
        self.assertEqual(s["bg"], "#0e0f12")


class FocusTest(unittest.TestCase):
    """New windows must always get the keyboard."""

    def setUp(self):
        self.modes, self.focused = [], []
        self.f = ig.FocusPolicy(self.modes.append, self.focused.append)

    def test_starts_without_keyboard(self):
        self.assertEqual(self.f.mode, ig.NONE)

    def test_hover_then_leave(self):
        self.f.pointer_moved()
        self.assertEqual(self.f.mode, ig.ON_DEMAND)
        self.f.pointer_left()
        self.assertEqual(self.f.mode, ig.NONE)

    def test_clicked_keeps_keyboard_while_pointer_on_desktop(self):
        self.f.clicked()
        self.f.window_focused("")                    # focus came to us: not a window
        self.assertEqual(self.f.mode, ig.ON_DEMAND)
        self.f.window_focused("firefox-esr")
        self.assertEqual(self.f.mode, ig.NONE)

    def test_clicked_then_leaving_lets_go(self):
        # Clicking the desktop and then the window that was already active fires no Hyprland
        # event, so leaving is the only sign: the window must get its keyboard back (Dec 2026:
        # apps took clicks but not typing until you switched windows).
        self.f.clicked()
        self.f.pointer_left()
        self.assertEqual(self.f.mode, ig.NONE)
        self.assertFalse(self.f.active)

    def test_renaming_keeps_keyboard_after_leaving(self):
        self.f.rename_started()
        self.f.pointer_left()
        self.assertEqual(self.f.mode, ig.ON_DEMAND)
        self.f.rename_finished()
        self.f.pointer_left()
        self.assertEqual(self.f.mode, ig.NONE)

    def test_new_window_gets_keyboard(self):
        self.f.clicked()
        self.f.window_opened("55d0c1a0")
        self.assertEqual(self.f.mode, ig.NONE)
        self.assertEqual(self.focused, ["55d0c1a0"])

    def test_new_window_while_idle_left_alone(self):
        self.f.window_opened("abc")
        self.assertEqual(self.focused, [])   # Hyprland already gives it the keyboard

    def test_new_window_during_rename(self):
        self.f.rename_started()
        self.f.window_opened("abc")
        self.assertEqual(self.f.mode, ig.NONE)
        self.assertFalse(self.f.renaming)
        self.assertEqual(self.focused, ["abc"])

    def test_launching_releases_before_window_opens(self):
        self.f.clicked()
        self.f.launching()
        self.assertEqual(self.f.mode, ig.NONE)

    def test_escape(self):
        self.f.rename_started()
        self.f.escape()      # cancels the rename
        self.assertEqual(self.f.mode, ig.ON_DEMAND)
        self.f.escape()      # lets go
        self.assertEqual(self.f.mode, ig.NONE)

    def test_mode_changes_reported_once(self):
        self.f.pointer_moved()
        self.f.pointer_moved()
        self.f.clicked()
        self.f.release()
        self.f.release()
        self.assertEqual(self.modes, [ig.ON_DEMAND, ig.NONE])

    def test_any_sequence_ends_released_by_window_events(self):
        import itertools
        steps = ["pointer_moved", "pointer_left", "clicked", "rename_started", "rename_finished", "escape"]
        for seq in itertools.product(steps, repeat=3):
            f = ig.FocusPolicy(lambda m: None)
            for s in seq:
                getattr(f, s)()
            f.window_opened("x")
            self.assertEqual(f.mode, ig.NONE, seq)
            f = ig.FocusPolicy(lambda m: None)
            for s in seq:
                getattr(f, s)()
            f.window_focused("kitty")
            self.assertEqual(f.mode, ig.NONE, seq)


if __name__ == "__main__":
    os.environ.setdefault("HOME", tempfile.gettempdir())
    unittest.main()


class WallpaperChangeTest(unittest.TestCase):
    """Picking a wallpaper in Settings must reach the desktop (Dec 2026: "picking one does nothing")."""

    def test_settings_saves_choice_and_desktop_sees_it(self):
        from dvapps import dvsys, icons
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp)
            pic = cfg / "pic.png"
            pic.write_bytes(b"x")
            old = (dvsys.CFG, dvsys.spawn, ig.CFG, ig.PCMANFM)
            ran = []
            try:
                dvsys.CFG, ig.CFG, ig.PCMANFM = cfg, cfg, cfg / "pcmanfm-qt" / "dantevera"
                dvsys.spawn = lambda *cmd: ran.append(cmd)
                before = icons.Desktop.wallpaper_stamp()
                dvsys.Sys().set_wallpaper(str(pic))
                self.assertEqual((cfg / "dantevera" / "wallpaper").read_text().strip(), str(pic))
                self.assertEqual(ran, [("dantevera-wallpaper", str(pic))])
                self.assertNotEqual(icons.Desktop.wallpaper_stamp(), before)
            finally:
                dvsys.CFG, dvsys.spawn, ig.CFG, ig.PCMANFM = old
