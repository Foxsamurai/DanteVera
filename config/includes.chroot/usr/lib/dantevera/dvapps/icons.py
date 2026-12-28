"""dantevera-icons: DanteVera's desktop. The wallpaper and the icons on every screen, drawn behind
your windows (one layer-shell surface per monitor, all in one light process).

  The main screen (leftmost) shows ~/Desktop; screen 2 shows ~/Desktop/Screen 2, and so on.
  Works like Windows: click selects, double-click opens, drag to move (also to another screen),
  rubber-band selection, right-click menus, F2 rename, Delete, Enter, arrows, type to find,
  Ctrl+A / C / X / V. Positions: ~/.config/dantevera/desktop-icons.json, per screen and screen shape.

Usage: dantevera-icons                     run the desktop (started by dantevera-desktop)
       dantevera-icons --window [--screens N] [--size WxH] [--desktop DIR]
                                           test mode: ordinary windows instead of the desktop layer
       dantevera-icons --import            take the classic desktop's icon positions (if untouched)
       dantevera-icons --keep NAME | --use NAME   keep / bring back the layout for a screen shape
       dantevera-icons --self-test         check that everything it needs is installed
"""
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import iconsgrid as ig

PIDFILE = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / f"dantevera-icons-{os.getuid()}.pid"
DEBUG = bool(os.environ.get("DV_ICONS_DEBUG"))
ATTRS = ("standard::name,standard::display-name,standard::icon,standard::type,standard::is-hidden,"
         "standard::is-backup,standard::content-type,standard::size,time::modified,thumbnail::path,"
         "access::can-execute,metadata::trust")


def log(*a):
    if DEBUG:
        print("dantevera-icons:", *a, file=sys.stderr, flush=True)


def trail(msg):
    """Always on: who had the keyboard and when, for dantevera-report ("clicks work but typing doesn't")."""
    path = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "dantevera-icons.log"
    try:
        fresh = path.exists() and path.stat().st_size > 64_000
        with open(path, "w" if fresh else "a") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def renaming_flag(on):
    """While a name is being typed, popup-click (which runs on every click) tells us about clicks elsewhere."""
    path = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "dantevera-desktop.renaming"
    try:
        if on:
            path.write_text(f"{os.getpid()}\n")
        else:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def _gi():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: F401
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
    except (ValueError, ImportError):
        GtkLayerShell = None
    return gi, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo, GtkLayerShell


def desktop_dir():
    from gi.repository import GLib
    d = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
    if not d or Path(d) == Path.home():
        d = str(Path.home() / "Desktop")
    return Path(d)


def theme_accent():
    try:
        theme = (ig.CFG / "dantevera" / "theme").read_text().strip() or "signal-red"
        for line in Path(f"/usr/share/dantevera/themes/{theme}").read_text().splitlines():
            if line.startswith("ACCENT="):
                return "#" + line.split("=", 1)[1].strip().strip('"').lstrip("#")
    except OSError:
        pass
    return "#E0301E"


def rgba(text, alpha=1.0):
    t = (text or "#000000").lstrip("#")
    try:
        return (int(t[0:2], 16) / 255, int(t[2:4], 16) / 255, int(t[4:6], 16) / 255, alpha)
    except (ValueError, IndexError):
        return (0, 0, 0, alpha)


def run_bg(*cmd, cwd=None):
    try:
        subprocess.Popen(list(cmd), cwd=cwd, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def tell(title, text):
    """A short message (as a notification, so it never covers the desktop)."""
    log(title, text)
    if not run_bg("notify-send", "-i", "dantevera", title, text):
        print(f"{title}: {text}", file=sys.stderr)


# ------------------------------------------------------------------ file operations (in a thread)
def file_ops(ops, done):
    """ops: [(source path, target path, "move" | "copy" | "link")]. Runs in the background; calls
    done(errors) on the main loop."""
    from gi.repository import GLib

    def work():
        errors = []
        for src, dst, how in ops:
            try:
                if how != "link" and Path(dst).resolve().is_relative_to(Path(src).resolve()) and Path(src).is_dir():
                    raise OSError(0, "a folder can't go inside itself")
                if how == "move":
                    shutil.move(src, dst)
                elif how == "copy":
                    if Path(src).is_dir() and not Path(src).is_symlink():
                        shutil.copytree(src, dst, symlinks=True)
                    else:
                        shutil.copy2(src, dst, follow_symlinks=False)
                else:
                    os.symlink(src, dst)
            except OSError as e:
                errors.append(f"{Path(src).name}: {e.strerror or e}")
        GLib.idle_add(done, errors)
    threading.Thread(target=work, daemon=True).start()


# ------------------------------------------------------------------ clipboard (Files understands it)
class Clipboard:
    """Copy / Cut / Paste of files, in the format Files (Thunar) and other file managers use."""
    KIND = "x-special/gnome-copied-files"

    def __init__(self):
        self.mine = None  # (uris, cut): used when there's no Wayland clipboard (test mode)
        self.wayland = bool(os.environ.get("WAYLAND_DISPLAY")) and shutil.which("wl-copy")

    def set(self, uris, cut):
        self.mine = (list(uris), cut)
        if self.wayland:
            try:
                p = subprocess.Popen(["wl-copy", "--type", self.KIND], stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                p.communicate(("cut" if cut else "copy") + "\n" + "\n".join(uris), timeout=3)
            except (OSError, subprocess.SubprocessError):
                pass

    def get(self):
        if self.wayland:
            for kind in (self.KIND, "text/uri-list"):
                try:
                    r = subprocess.run(["wl-paste", "-n", "--type", kind], capture_output=True, text=True, timeout=3)
                except (OSError, subprocess.SubprocessError):
                    break
                if r.returncode == 0 and r.stdout.strip():
                    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith("#")]
                    cut = False
                    if kind == self.KIND and lines and lines[0] in ("copy", "cut"):
                        cut = lines.pop(0) == "cut"
                    uris = [u for u in lines if "://" in u]
                    if uris:
                        return uris, cut
            return None
        return self.mine


# ------------------------------------------------------------------ one icon
class Item:
    __slots__ = ("name", "label", "kind", "path", "gicon", "is_dir", "size", "mtime", "ctype", "thumb",
                 "app", "trusted", "url")

    def __init__(self, name, label, kind, path=None, gicon=None, is_dir=False, size=0, mtime=0, ctype="",
                 thumb=None, app=None, trusted=True, url=None):
        self.name, self.label, self.kind, self.path, self.gicon = name, label, kind, path, gicon
        self.is_dir, self.size, self.mtime, self.ctype, self.thumb = is_dir, size, mtime, ctype, thumb
        self.app, self.trusted, self.url = app, trusted, url

    def uri(self):
        from gi.repository import Gio
        return "trash:///" if self.kind == "trash" else Gio.File.new_for_path(str(self.path)).get_uri()


def trash_count():
    from gi.repository import Gio, GLib
    try:
        info = Gio.File.new_for_uri("trash:///").query_info("trash::item-count", 0, None)
        return info.get_attribute_uint32("trash::item-count")
    except GLib.Error:
        return 0


def scan(folder, main, screens):
    """The icons in one screen's folder."""
    from gi.repository import Gio, GLib
    items = []
    if main:
        n = trash_count()
        items.append(Item(ig.TRASH, "Trash", "trash", gicon=Gio.ThemedIcon.new("user-trash-full" if n else "user-trash"),
                          is_dir=True))
    try:
        en = Gio.File.new_for_path(str(folder)).enumerate_children(ATTRS, Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None)
    except GLib.Error:
        return items
    while True:
        try:
            info = en.next_file(None)
        except GLib.Error:
            continue
        if info is None:
            break
        name = info.get_name()
        if info.get_is_hidden() or info.get_is_backup() or (main and ig.hidden_on_main(name, screens)):
            continue
        path = Path(folder) / name
        is_dir = info.get_file_type() == Gio.FileType.DIRECTORY or (path.is_symlink() and path.is_dir())
        mtime = info.get_attribute_uint64("time::modified")
        trusted = info.get_attribute_boolean("access::can-execute") or info.get_attribute_string("metadata::trust") == "true"
        thumb = info.get_attribute_byte_string("thumbnail::path")
        common = dict(path=path, size=info.get_size(), mtime=mtime, ctype=info.get_content_type() or "", trusted=trusted)
        if name.endswith(".desktop") and not is_dir:
            item = launcher(name, path, common, info)
        else:
            item = Item(name, info.get_display_name(), "dir" if is_dir else "file", gicon=info.get_icon(),
                        is_dir=is_dir, thumb=thumb if thumb and os.path.isfile(thumb) else None, **common)
        items.append(item)
    en.close(None)
    return items


def launcher(name, path, common, info):
    """A .desktop shortcut: an app (Firefox…), or a link to a web page or place."""
    from gi.repository import Gio, GLib
    app = None
    try:
        app = Gio.DesktopAppInfo.new_from_filename(str(path))
    except TypeError:
        pass
    if app:
        return Item(name, app.get_name() or name[:-8], "app", gicon=app.get_icon() or info.get_icon(), app=app, **common)
    kf = GLib.KeyFile()
    label, icon, url = name[:-8], None, None
    try:
        kf.load_from_file(str(path), GLib.KeyFileFlags.NONE)
        label = kf.get_locale_string("Desktop Entry", "Name", None) or label
        icon = kf.get_string("Desktop Entry", "Icon")
    except GLib.Error:
        pass
    try:
        url = kf.get_string("Desktop Entry", "URL")
    except GLib.Error:
        pass
    gicon = info.get_icon()
    if icon:
        gicon = Gio.FileIcon.new(Gio.File.new_for_path(icon)) if icon.startswith("/") else Gio.ThemedIcon.new(icon)
    return Item(name, label, "link", gicon=gicon, url=url, **common)


# ------------------------------------------------------------------ the program
class Desktop:
    def __init__(self, window_mode=False, screens=2, size=(1280, 720), desktop=None):
        _, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo, LS = _gi()
        self.Gdk, self.Gio, self.GLib, self.Gtk, self.LS = Gdk, Gio, GLib, Gtk, LS
        self.window_mode, self.fake_screens, self.fake_size = window_mode, screens, size
        self.desktop = Path(desktop) if desktop else desktop_dir()
        self.views = {}          # monitor (or test screen number) -> ScreenView
        self.clipboard = Clipboard()
        self.drag = None         # (source view, [names], anchor) while dragging our icons
        self._save_id = self._sync_id = 0
        self._last_focus_addr = None
        self._open_ws = None
        self._monitors = []
        self._timers = {}
        self.positions = ig.load_positions()
        self.look = {}
        self.reload_look()
        self.app = Gtk.Application(application_id=None if window_mode else "org.dantevera.icons",
                                   flags=Gio.ApplicationFlags.NON_UNIQUE if window_mode else Gio.ApplicationFlags.FLAGS_NONE)
        self.app.connect("activate", self.on_activate)
        self.started = False

    # ---------------------------------------------------------- start
    def on_activate(self, app):
        if self.started:
            return
        self.started = True
        Gdk, Gio, GLib = self.Gdk, self.Gio, self.GLib
        self.app.hold()
        try:
            PIDFILE.write_text(str(os.getpid()))
        except OSError:
            pass
        self.desktop.mkdir(parents=True, exist_ok=True)
        if self.positions is None:   # first run: the classic desktop's positions, so nothing moves
            self.positions = ig.import_pcmanfm(main_shape=self.first_shape())
            self.positions["source"] = "import"
            self.save_now()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self.quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.reload_positions)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, self.clicked_elsewhere)
        renaming_flag(False)
        # Live: the wallpaper, theme and taskbar settings, and the Trash.
        self._watch = []
        for f in (ig.CFG / "dantevera" / "wallpaper", ig.CFG / "dantevera" / "theme",
                  ig.CFG / "dantevera" / "desktop.json", ig.PCMANFM / "settings.conf"):
            m = Gio.File.new_for_path(str(f)).monitor_file(Gio.FileMonitorFlags.NONE, None)
            m.connect("changed", lambda *_: self.later("look", 300, self.look_changed))
            self._watch.append(m)
        # A picture chosen in Settings must always show, even if a file watch is missed, so the
        # wallpaper setting is also checked every 2 seconds (one tiny stat).
        self._wp_seen = self.wallpaper_stamp()
        GLib.timeout_add_seconds(2, self.check_wallpaper)
        try:
            m = Gio.File.new_for_uri("trash:///").monitor_directory(Gio.FileMonitorFlags.NONE, None)
            m.connect("changed", lambda *_: self.later("trash", 300, self.trash_changed))
            self._watch.append(m)
        except GLib.Error:
            pass
        if self.window_mode:
            for n in range(1, self.fake_screens + 1):
                self.views[n] = ScreenView(self, n, None)
            for v in self.views.values():   # now the main screen knows how many screens there are
                v.rescan()
        else:
            display = Gdk.Display.get_default()
            display.connect("monitor-added", lambda *_: self.later("sync", 400, self.sync_monitors))
            display.connect("monitor-removed", lambda *_: self.later("sync", 400, self.sync_monitors))
            self.sync_monitors()
            self.hypr_events()

    def first_shape(self):
        if self.window_mode:
            return ig.shape(*self.fake_size)
        display = self.Gdk.Display.get_default()
        mons = [display.get_monitor(i) for i in range(display.get_n_monitors())]
        geoms = [(g.x, g.y, g.width, g.height) for g in (m.get_geometry() for m in mons)]
        order = ig.order_monitors(geoms, *self._hypr_order_args())
        if not order:
            return "landscape"
        g = geoms[order[0]]
        return ig.shape(g[2], g[3])

    def _hypr_order_args(self):
        try:
            from . import desk
            return desk.hypr_json("monitors"), desk.load(), desk.screen_order
        except Exception:
            return None, None, None

    def run(self, argv=None):
        return self.app.run(argv or [sys.argv[0]])

    def quit(self, *_):
        self.save_now()
        try:
            if PIDFILE.read_text().strip() == str(os.getpid()):
                PIDFILE.unlink()
        except OSError:
            pass
        self.app.quit()
        return False

    # ---------------------------------------------------------- timers (one-shot, never polling)
    def later(self, key, ms, fn):
        if key in self._timers:
            self.GLib.source_remove(self._timers[key])

        def fire():
            self._timers.pop(key, None)
            fn()
            return False
        self._timers[key] = self.GLib.timeout_add(ms, fire)

    # ---------------------------------------------------------- monitors
    def sync_monitors(self):
        display = self.Gdk.Display.get_default()
        mons = [display.get_monitor(i) for i in range(display.get_n_monitors())]
        geoms = [(g.x, g.y, g.width, g.height) for g in (m.get_geometry() for m in mons)]
        order = ig.order_monitors(geoms, *self._hypr_order_args())
        wanted = {mons[i]: n + 1 for n, i in enumerate(order)}
        log("screens", [(n, geoms[i]) for n, i in enumerate(order)])
        for mon in list(self.views):
            if mon not in wanted:
                self.views.pop(mon).destroy()
        for mon, n in wanted.items():
            v = self.views.get(mon)
            if v is None:
                self.views[mon] = ScreenView(self, n, mon)
            elif v.screen != n:
                v.set_screen(n)
        for mon in self._monitors:
            try:
                mon.disconnect_by_func(self._geometry_changed)
            except TypeError:
                pass
        self._monitors = list(wanted)
        for mon in self._monitors:
            mon.connect("notify::geometry", self._geometry_changed)
        for v in self.views.values():
            v.rescan()

    def _geometry_changed(self, *_):
        self.later("sync", 400, self.sync_monitors)

    def screen_count(self):
        return len(self.views)

    def view_for_screen(self, n):
        return next((v for v in self.views.values() if v.screen == n), None)

    # ---------------------------------------------------------- Hyprland's events (focus, monitors)
    def hypr_events(self, tries=0):
        Gio, GLib = self.Gio, self.GLib
        try:
            from . import desk
            path = desk._sock(".socket2.sock")
        except Exception:
            path = None
        if not path:
            return
        try:
            conn = Gio.SocketClient().connect(Gio.UnixSocketAddress.new(path), None)
        except GLib.Error:
            if tries < 5:
                GLib.timeout_add_seconds(3, lambda: self.hypr_events(tries + 1) and False)
            return
        self._hconn = conn
        stream = Gio.DataInputStream.new(conn.get_input_stream())
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self._hypr_line, stream)

    def _hypr_line(self, stream, res, _data):
        try:
            line, _ = stream.read_line_finish_utf8(res)
        except self.GLib.Error:
            line = None
        if line is None:   # Hyprland went away (or restarted): try again a few times
            self.GLib.timeout_add_seconds(3, lambda: self.hypr_events(1) and False)
            return
        ev, _, data = line.partition(">>")
        if ev == "activewindow":
            cls = data.split(",", 1)[0]
            for v in self.views.values():
                v.focus.window_focused(cls)
        elif ev == "openwindow":
            parts = data.split(",", 3)
            self._open_ws = parts[1] if len(parts) > 1 else None
            for v in self.views.values():
                v.focus.window_opened(parts[0])
        elif ev in ("monitoradded", "monitoraddedv2", "monitorremoved", "monitorremovedv2", "configreloaded"):
            self.later("sync", 500, self.sync_monitors)
        stream.read_line_async(self.GLib.PRIORITY_DEFAULT, None, self._hypr_line, stream)

    def focus_new_window(self, address):
        """A window opened while the desktop might have held the keyboard: give it to the window."""
        if address == self._last_focus_addr:
            return
        self._last_focus_addr = address
        try:
            from . import desk
            ws = (desk.hypr_json("activeworkspace") or {}).get("name")
            if self._open_ws is None or ws is None or str(ws) == self._open_ws:
                desk.hypr(f"dispatch focuswindow address:0x{address.removeprefix('0x')}")
        except Exception:
            pass

    def hand_keyboard_back(self):
        """The desktop is about to let go of the keyboard: the active window gets it first."""
        try:
            from . import desk
            c = desk.hand_keyboard_back()
            trail(f"keyboard handed to {c.get('class') or '?'}" if c else "no window to hand the keyboard to")
        except Exception as e:
            trail(f"couldn't hand the keyboard back: {e}")

    def clicked_elsewhere(self):
        """popup-click says you clicked while a name was being typed on the desktop. If it was on a window,
        finish the rename (it keeps the new name) so that window can be typed in."""
        try:
            from . import desk
            if desk.pointer_on_window():
                for v in self.views.values():
                    if v.rename_entry:
                        v.pointer_inside = False
                        v.finish_rename(True)
        except Exception as e:
            trail(f"click during a rename: {e}")
        return True

    # ---------------------------------------------------------- look
    def reload_look(self):
        s = ig.desktop_settings()
        wp = ""
        try:
            wp = (ig.CFG / "dantevera" / "wallpaper").read_text().strip()
        except OSError:
            pass
        if not os.path.isfile(wp):
            wp = s["wallpaper"] if os.path.isfile(s["wallpaper"]) else "/usr/share/wallpapers/DanteVera/contents/images/3840x2160.png"
        bar_top = True
        try:
            from . import desk
            bar_top = desk.load().get("taskbar", "top") != "bottom"
        except Exception:
            pass
        self.look = dict(s, wallpaper=wp, accent=theme_accent(), bar_top=bar_top)

    def look_changed(self):
        self.reload_look()
        self._wp_seen = self.wallpaper_stamp()
        for v in self.views.values():
            v.look_changed()

    @staticmethod
    def wallpaper_stamp():
        stamp = []
        for f in (ig.CFG / "dantevera" / "wallpaper", ig.PCMANFM / "settings.conf"):
            try:
                st = f.stat()
                stamp.append((st.st_mtime_ns, st.st_size, st.st_ino))
            except OSError:
                stamp.append(None)
        return stamp

    def check_wallpaper(self):
        if self.wallpaper_stamp() != self._wp_seen:
            self.later("look", 300, self.look_changed)
        return True

    def trash_changed(self):
        v = self.view_for_screen(1)
        if v:
            v.rescan()

    # ---------------------------------------------------------- positions
    def reload_positions(self, *_):
        self.positions = ig.load_positions() or self.positions
        for v in self.views.values():
            v.rescan()
        return True

    def save_soon(self):
        self.later("save", 400, self.save_now)

    def save_now(self):
        if self.positions is not None:
            try:
                ig.save_positions(self.positions)
            except OSError as e:
                log("can't save positions:", e)


# ------------------------------------------------------------------ one screen
class ScreenView:
    def __init__(self, app, screen, monitor):
        self.d, self.screen, self.monitor = app, screen, monitor
        Gtk, Gdk, LS = app.Gtk, app.Gdk, app.LS
        self.items, self.placement, self.pending = {}, {}, {}
        self.selected, self.cut = set(), set()
        self.hover = self.press = self.band = self.drop_cell = None
        self.grid = None
        self.rename_entry = self.pending_rename = None
        self.typed, self.last_found = "", None
        self._wall = None
        self._icons = {}
        self.folder_monitor = None
        self.focus = ig.FocusPolicy(self.set_keyboard, app.focus_new_window, app.hand_keyboard_back)
        self.open_menu = None          # the right-click menu while it's showing
        self.pointer_inside = False

        self.win = Gtk.Window(title=f"Desktop {screen}")
        self.win.set_app_paintable(True)
        if monitor is not None and LS is not None:
            LS.init_for_window(self.win)
            LS.set_layer(self.win, LS.Layer.BOTTOM)
            LS.set_namespace(self.win, "dantevera-desktop")
            for edge in (LS.Edge.LEFT, LS.Edge.RIGHT, LS.Edge.TOP, LS.Edge.BOTTOM):
                LS.set_anchor(self.win, edge, True)
            LS.set_exclusive_zone(self.win, 0)      # under windows, beside the taskbar
            LS.set_keyboard_mode(self.win, LS.KeyboardMode.NONE)
            LS.set_monitor(self.win, monitor)
        else:   # test mode: an ordinary window per pretend screen, side by side
            w, h = app.fake_size
            self.win.set_decorated(False)
            self.win.set_default_size(w, h)
            self.win.move((screen - 1) * (w + 8), 0)
        self.overlay = Gtk.Overlay()
        self.area = Gtk.DrawingArea()
        self.area.set_can_focus(True)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                             | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
                             | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        self.area.connect("draw", self.on_draw)
        self.area.connect("size-allocate", lambda *_: self.relayout())
        self.area.connect("button-press-event", self.on_press)
        self.area.connect("button-release-event", self.on_release)
        self.area.connect("motion-notify-event", self.on_motion)
        self.area.connect("enter-notify-event", self.on_enter)
        self.area.connect("leave-notify-event", self.on_leave)
        self.area.connect("key-press-event", self.on_key)
        # drag and drop: our icons, and files from Files
        self.targets = Gtk.TargetList.new([])
        self.targets.add_uri_targets(0)
        self.area.drag_dest_set(Gtk.DestDefaults.MOTION, [], Gdk.DragAction.COPY | Gdk.DragAction.MOVE | Gdk.DragAction.LINK)
        self.area.drag_dest_set_target_list(self.targets)
        self.area.connect("drag-motion", self.on_drag_motion)
        self.area.connect("drag-leave", lambda *_: self.set_drop(None))
        self.area.connect("drag-drop", self.on_drag_drop)
        self.area.connect("drag-data-received", self.on_drag_received)
        self.area.connect("drag-data-get", self.on_drag_get)
        self.area.connect("drag-begin", self.on_drag_begin)
        self.area.connect("drag-end", self.on_drag_end)
        self.overlay.add(self.area)
        self.win.add(self.overlay)
        app.app.add_window(self.win)
        self.watch_folder()
        self.rescan()
        self.win.show_all()

    # ---------------------------------------------------------- basics
    @property
    def main(self):
        return self.screen == 1

    @property
    def folder(self):
        return ig.screen_dir(self.d.desktop, self.screen)

    def destroy(self):
        if self.folder_monitor:
            self.folder_monitor.cancel()
        self.win.destroy()

    def set_screen(self, n):
        self.screen = n
        self.watch_folder()
        self.rescan()

    def set_keyboard(self, mode):
        log(f"screen {self.screen} keyboard:", mode)
        trail(f"screen {self.screen}: the desktop " + ("can take the keyboard" if mode == ig.ON_DEMAND else "let go of the keyboard"))
        LS = self.d.LS
        if self.monitor is not None and LS is not None:
            LS.set_keyboard_mode(self.win, LS.KeyboardMode.ON_DEMAND if mode == ig.ON_DEMAND else LS.KeyboardMode.NONE)
            if mode == ig.ON_DEMAND:
                self.d.GLib.timeout_add(40, self.take_keyboard)

    def take_keyboard(self):
        """After a click: Hyprland only gives a layer the keyboard when the pointer moves on it, so move it to
        where it already is. Otherwise Delete, pressed right after clicking an icon, would go to a window."""
        try:
            from . import desk
            p = desk.hypr_json("cursorpos")
            if p and self.focus.mode == ig.ON_DEMAND:
                desk.hypr(f"dispatch movecursor {int(p['x'])} {int(p['y'])}")
        except Exception as e:
            trail(f"couldn't take the keyboard: {e}")
        return False

    def watch_folder(self):
        Gio = self.d.Gio
        if self.folder_monitor:
            self.folder_monitor.cancel()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.folder_monitor = Gio.File.new_for_path(str(self.folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.folder_monitor.connect("changed", self.on_folder_changed)

    def on_folder_changed(self, _mon, f, other, event):
        Gio = self.d.Gio
        if event == Gio.FileMonitorEvent.RENAMED and other is not None:   # keep a renamed icon's place
            old, new = f.get_basename(), other.get_basename()
            if old in self.placement and new not in self.placement:
                self.pending[new] = self.placement[old]
                saved = self.saved()
                if old in saved:
                    saved[new] = saved.pop(old)
        self.d.later(f"scan{self.screen}", 150, self.rescan)

    def look_changed(self):
        self._wall = None
        self.relayout()

    # ---------------------------------------------------------- the grid and positions
    def size(self):
        a = self.area.get_allocation()
        return a.width, a.height

    def shape(self):
        return ig.shape(*self.size())

    def saved(self):
        data = self.d.positions
        scr = data["screens"].setdefault(str(self.screen), {})
        shp = self.shape()
        if shp not in scr:   # first time in this shape: start from the other shape's layout
            other = "portrait" if shp == "landscape" else "landscape"
            scr[shp] = dict(scr.get(other, {}))
        return scr[shp]

    def relayout(self, commit_new=True):
        w, h = self.size()
        if w < 200 or h < 150:      # not configured yet
            return
        col, row = ig.cell_size(self.d.look, self.line_height())
        self.grid = ig.Grid(w, h, col, row)
        saved = self.saved()
        names = ig.sort_names([(i.name, i.label, i.is_dir, i.ctype, i.size, i.mtime) for i in self.items.values()],
                              self.d.positions.get("sort", "name"), self.d.look["folders_first"])
        self.placement = ig.place(names, saved, self.grid, self.pending)
        if commit_new:
            changed = False
            for n in names:   # new icons keep the place they got; gone ones are forgotten
                if n not in saved or n in self.pending:
                    saved[n] = list(self.placement[n])
                    changed = True
            for n in [n for n in saved if n not in self.items]:
                del saved[n]
                changed = True
            if changed:
                self.d.save_soon()
        self.pending = {k: v for k, v in self.pending.items() if k not in self.items}
        self.area.queue_draw()
        if self.pending_rename and self.pending_rename in self.placement:
            name, self.pending_rename = self.pending_rename, None
            self.d.GLib.idle_add(lambda: self.start_rename(name) and False)

    def commit(self, names=None):
        """Remember where icons are now (all of them, or just these)."""
        saved = self.saved()
        for n in (names if names is not None else self.placement):
            if n in self.placement:
                saved[n] = list(self.placement[n])
        self.d.positions["source"] = "user"
        self.d.save_soon()

    def rescan(self):
        items = scan(self.folder, self.main, self.d.screen_count())
        self.items = {i.name: i for i in items}
        self.selected &= set(self.items)
        self.cut &= set(self.items)
        self._icons = {k: v for k, v in self._icons.items() if k[0] in self.items}
        self.relayout()

    def line_height(self):
        return round(float(self.d.look.get("font", "x 10").split()[-1]) * 1.6)

    def cell_names(self):
        return {cell: n for n, cell in self.placement.items()}

    def item_at(self, x, y):
        if not self.grid:
            return None
        cell = self.grid.cell_at(x, y, clamp=False)
        return self.cell_names().get(cell)

    def reading_order(self):
        return sorted(self.placement, key=lambda n: self.placement[n])

    # ---------------------------------------------------------- drawing
    def wallpaper(self, cr, w, h):
        import cairo
        from gi.repository import GdkPixbuf
        look = self.d.look
        scale = self.area.get_scale_factor()
        full_w, full_h, off_y = w, h, 0
        if self.monitor is not None:   # draw it as it sits on the whole screen (under the taskbar too)
            g = self.monitor.get_geometry()
            full_w, full_h = max(w, g.width), max(h, g.height)
            off_y = (full_h - h) if look["bar_top"] else 0
        key = (look["wallpaper"], look["mode"], look["bg"], full_w, full_h, scale)
        if self._wall is None or self._wall[0] != key:
            surf = cairo.ImageSurface(cairo.FORMAT_RGB24, full_w * scale, full_h * scale)
            c = cairo.Context(surf)
            c.set_source_rgba(*rgba(look["bg"]))
            c.paint()
            mode = look["mode"]
            try:
                if mode != "color":
                    _f, iw, ih = GdkPixbuf.Pixbuf.get_file_info(look["wallpaper"])
                    W, H = full_w * scale, full_h * scale
                    if mode == "zoom":
                        k = max(W / iw, H / ih)
                    elif mode == "fit":
                        k = min(W / iw, H / ih)
                    else:
                        k = 1
                    if mode == "stretch":
                        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(look["wallpaper"], W, H, False)
                    elif mode in ("center", "tile"):
                        pb = GdkPixbuf.Pixbuf.new_from_file(look["wallpaper"])
                    else:
                        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(look["wallpaper"], max(1, round(iw * k)), max(1, round(ih * k)), False)
                    from gi.repository import Gdk
                    if mode == "tile":
                        Gdk.cairo_set_source_pixbuf(c, pb, 0, 0)
                        c.get_source().set_extend(cairo.EXTEND_REPEAT)
                    else:
                        Gdk.cairo_set_source_pixbuf(c, pb, (W - pb.get_width()) / 2, (H - pb.get_height()) / 2)
                    c.paint()
                    del pb
            except Exception as e:  # a missing or broken picture: just the colour
                log("wallpaper:", e)
            surf.set_device_scale(scale, scale)
            self._wall = (key, surf)
        cr.set_source_surface(self._wall[1], 0, -off_y)
        cr.paint()

    def icon_surface(self, item, size):
        """The picture for an icon, loaded the first time it's drawn (and kept)."""
        Gtk = self.d.Gtk
        scale = self.area.get_scale_factor()
        key = (item.name, str(item.gicon), item.thumb, size, scale)
        if key in self._icons:
            return self._icons[key]
        surf = None
        theme = Gtk.IconTheme.get_default()
        try:
            if item.thumb:
                from gi.repository import Gdk, GdkPixbuf
                pb = GdkPixbuf.Pixbuf.new_from_file_at_size(item.thumb, size * scale, size * scale)
                surf = Gdk.cairo_surface_create_from_pixbuf(pb, scale, self.win.get_window())
            if surf is None and item.gicon is not None:
                info = theme.lookup_by_gicon_for_scale(item.gicon, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
                if info:
                    surf = info.load_surface(self.win.get_window())
        except Exception as e:
            log("icon", item.name, e)
        if surf is None:
            fallback = "folder" if item.is_dir else "application-x-executable" if item.kind == "app" else "text-x-generic"
            try:
                surf = theme.load_surface(fallback, size, scale, self.win.get_window(), Gtk.IconLookupFlags.FORCE_SIZE)
            except Exception:
                surf = None
        self._icons[key] = surf
        return surf

    def label_layout(self, cr, text, width, lines):
        from gi.repository import Pango, PangoCairo
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription.from_string(self.d.look["font"]))
        layout.set_width(int(width * Pango.SCALE))
        layout.set_alignment(Pango.Alignment.CENTER)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_height(-lines)
        layout.set_text(text, -1)
        try:   # long names break between letters without a hyphen (like Windows)
            from gi.repository import Pango as P
            attrs = P.AttrList()
            attrs.insert(P.attr_insert_hyphens_new(False))
            layout.set_attributes(attrs)
        except (AttributeError, TypeError):
            pass
        return layout

    def on_draw(self, _area, cr):
        from gi.repository import PangoCairo
        w, h = self.size()
        self.wallpaper(cr, w, h)
        if not self.grid:
            return
        look = self.d.look
        isz = look["icon"]
        accent = look["accent"]
        gap_y = max(4, look["gap_y"] // 2 + 2)
        for name, (c, r) in self.placement.items():
            if not self.grid.inside(c, r):
                continue
            item = self.items.get(name)
            if not item:
                continue
            x, y, cw, ch = self.grid.rect(c, r)
            sel = name in self.selected
            single = sel and len(self.selected) == 1
            layout = self.label_layout(cr, item.label, cw - 8, 6 if single else 2)
            _ink, logical = layout.get_pixel_extents()
            box = (x + 3, y + gap_y - 4, cw - 6, isz + 6 + logical.height + 10)
            if sel or name == self.hover or self.drop_cell == (c, r):
                rounded(cr, *box, 3)
                if sel or self.drop_cell == (c, r):
                    cr.set_source_rgba(*rgba(accent, 0.38))
                    cr.fill_preserve()
                    cr.set_source_rgba(*rgba(accent, 0.85))
                    cr.set_line_width(1)
                    cr.stroke()
                else:
                    cr.set_source_rgba(1, 1, 1, 0.12)
                    cr.fill()
            surf = self.icon_surface(item, isz)
            if surf is not None:
                cr.set_source_surface(surf, x + (cw - isz) / 2, y + gap_y)
                cr.paint_with_alpha(0.45 if name in self.cut else 1.0)
            ty = y + gap_y + isz + 6
            # a soft shadow keeps the label readable on any picture
            for dx, dy, a in ((0, 1, 0.85), (1, 1, 0.45), (-1, 1, 0.45), (0, 2, 0.3), (1, 0, 0.3), (-1, 0, 0.3), (0, -1, 0.2)):
                cr.move_to(x + 4 + dx, ty + dy)
                cr.set_source_rgba(*rgba(look["shadow"], a))
                PangoCairo.show_layout(cr, layout)
            cr.move_to(x + 4, ty)
            cr.set_source_rgba(*rgba(look["fg"]))
            PangoCairo.show_layout(cr, layout)
        if self.band:
            x0, y0, x1, y1 = self.band
            cr.rectangle(min(x0, x1) + 0.5, min(y0, y1) + 0.5, abs(x1 - x0), abs(y1 - y0))
            cr.set_source_rgba(*rgba(accent, 0.18))
            cr.fill_preserve()
            cr.set_source_rgba(*rgba(accent, 0.9))
            cr.set_line_width(1)
            cr.stroke()

    # ---------------------------------------------------------- mouse
    def on_press(self, _area, ev):
        Gdk = self.d.Gdk
        self.focus.clicked()
        self.area.grab_focus()
        if self.rename_entry:
            self.finish_rename(True)
        name = self.item_at(ev.x, ev.y)
        ctrl = bool(ev.state & Gdk.ModifierType.CONTROL_MASK)
        if ev.button == 1:
            if ev.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
                self.press = None
                if name:
                    self.open_items([name])
                return True
            if ev.type != Gdk.EventType.BUTTON_PRESS:
                return True
            if name:
                if ctrl:
                    self.selected ^= {name}
                elif name not in self.selected:
                    self.selected = {name}
                self.press = (ev.x, ev.y, name, ctrl)
            else:
                if not ctrl:
                    self.selected = set()
                self.band = (ev.x, ev.y, ev.x, ev.y)
                self._band_base = set(self.selected)
                self.press = None
            self.area.queue_draw()
            return True
        if ev.button == 3 and ev.type == Gdk.EventType.BUTTON_PRESS:
            if name and name not in self.selected:
                self.selected = {name}
            elif not name:
                self.selected = set()
            self.area.queue_draw()
            menu = self.item_menu() if name else self.space_menu(self.grid.cell_at(ev.x, ev.y) if self.grid else (0, 0))
            menu.popup_at_pointer(ev)
            return True
        return False

    def on_release(self, _area, ev):
        if ev.button == 1:
            if self.press and not self.press[3] and len(self.selected) > 1:
                self.selected = {self.press[2]}
            self.press = None
            if self.band:
                self.band = None
            self.area.queue_draw()
        return True

    def on_motion(self, _area, ev):
        if self.press and self.area.drag_check_threshold(int(self.press[0]), int(self.press[1]), int(ev.x), int(ev.y)):
            x, y, name, _ctrl = self.press
            self.press = None
            moving = [n for n in self.reading_order() if n in self.selected] or [name]
            self.d.drag = (self, moving, name)
            Gdk = self.d.Gdk
            act = Gdk.DragAction.COPY if ev.state & Gdk.ModifierType.CONTROL_MASK else Gdk.DragAction.MOVE
            self.area.drag_begin_with_coordinates(self.targets, act, 1, ev, int(x), int(y))
            return True
        if self.band:
            x0, y0, _, _ = self.band
            self.band = (x0, y0, ev.x, ev.y)
            sel = set(self._band_base)
            lo_x, hi_x, lo_y, hi_y = min(x0, ev.x), max(x0, ev.x), min(y0, ev.y), max(y0, ev.y)
            for n, (c, r) in self.placement.items():
                cx, cy, cw, ch = self.grid.rect(c, r)
                if cx + 6 < hi_x and cx + cw - 6 > lo_x and cy + 4 < hi_y and cy + ch - 10 > lo_y:
                    sel.add(n)
            self.selected = sel
            self.area.queue_draw()
            return True
        hover = self.item_at(ev.x, ev.y)
        if hover != self.hover:
            self.hover = hover
            self.area.queue_draw()
        return False

    def on_enter(self, *_):
        self.pointer_inside = True

    def menu_closed(self):
        self.open_menu = None
        if not self.pointer_inside:      # the pointer went elsewhere while the menu was open
            self.focus.pointer_left()
        else:                            # the click that closed the menu may have been on a window
            self.d.GLib.timeout_add(250, self.check_pointer)

    def check_pointer(self):
        try:
            from . import desk
            if not self.open_menu and desk.pointer_on_window():
                self.pointer_inside = False
                self.focus.pointer_left()
        except Exception:
            pass
        return False

    def on_leave(self, _area=None, ev=None):
        Gdk = self.d.Gdk
        # Only a real move away lets go of the keyboard: not a right-click menu opening (letting go
        # would close it), not a drag, not the rename box.
        if ev is not None and (ev.mode != Gdk.CrossingMode.NORMAL or ev.detail == Gdk.NotifyType.INFERIOR):
            pass
        else:
            self.pointer_inside = False
            if self.open_menu is None or not self.open_menu.get_visible():
                self.focus.pointer_left()     # else menu_closed() does it
        if self.hover:
            self.hover = None
            self.area.queue_draw()

    # ---------------------------------------------------------- drag and drop
    def on_drag_begin(self, _area, ctx):
        _view, moving, anchor = self.d.drag
        item = self.items.get(anchor)
        surf = self.icon_surface(item, self.d.look["icon"]) if item else None
        if surf is not None:
            self.d.Gtk.drag_set_icon_surface(ctx, surf)

    def on_drag_get(self, _area, _ctx, data, _info, _time):
        if not self.d.drag:
            return
        _view, moving, _anchor = self.d.drag
        data.set_uris([self.items[n].uri() for n in moving if n in self.items and self.items[n].kind != "trash"])

    def on_drag_end(self, *_):
        self.d.drag = None
        self.set_drop(None)

    def set_drop(self, cell):
        if cell != self.drop_cell:
            self.drop_cell = cell
            self.area.queue_draw()

    def on_drag_motion(self, _area, ctx, x, y, time):
        if not self.grid:
            return False
        cell = self.grid.cell_at(x, y)
        target = self.cell_names().get(cell)
        ours = self.d.drag and self.d.drag[0] is self and target in self.d.drag[1]
        # Dropping onto a folder or the Trash puts the files in it; elsewhere, the empty cell lights up
        self.set_drop(cell if (target and not ours and self.items[target].is_dir) or not target else None)
        return False

    def on_drag_drop(self, area, ctx, x, y, time):
        target = area.drag_dest_find_target(ctx, None)
        if not target:
            return False
        area.drag_get_data(ctx, target, time)
        return True

    def on_drag_received(self, _area, ctx, x, y, data, _info, time):
        Gtk = self.d.Gtk
        self.set_drop(None)
        ok = False
        try:
            ok = self.drop(ctx, x, y, data.get_uris() or [], ctx.get_selected_action())
        finally:
            Gtk.drag_finish(ctx, ok, False, time)   # we did the moving ourselves: never "delete"

    def drop(self, ctx, x, y, uris, action):
        Gdk, Gio = self.d.Gdk, self.d.Gio
        if not self.grid:
            return False
        cell = self.grid.cell_at(x, y)
        target = self.cell_names().get(cell)
        drag = self.d.drag
        if drag and drag[0] is self and target not in drag[1] and not (target and self.items[target].is_dir):
            # moving icons around on this screen
            _view, moving, anchor = drag
            if anchor in self.placement:
                self.placement = ig.move_group(self.placement, moving, anchor, cell, self.grid)
                self.commit(moving)
                self.area.queue_draw()
            return True
        if drag and drag[0] is self and target in drag[1]:
            return True     # dropped where it started
        paths = [Gio.File.new_for_uri(u).get_path() for u in uris]
        paths = [p for p in paths if p]
        if not paths:
            return False
        if target and self.items[target].kind == "trash":
            self.trash_paths(paths)
            return True
        dest = self.items[target].path if target and self.items[target].is_dir and self.items[target].path else self.folder
        how = "copy" if action == Gdk.DragAction.COPY else "link" if action == Gdk.DragAction.LINK else "move"
        self.transfer(paths, Path(dest), how, cell if dest == self.folder else None)
        return True

    def transfer(self, paths, dest, how, cell=None):
        """Move / copy / link files into dest; new icons appear from cell onward (or the first free cells)."""
        ops, names = [], []
        main = Path(self.d.desktop)
        for p in paths:
            src = Path(p)
            if how == "move" and src.parent == dest:
                continue
            if how == "move" and src.parent == main and src.name in ig.MAIN_ONLY:
                continue   # Firefox (and the Trash) stay on the main screen
            name = ig.unique_name(dest, src.name)
            ops.append((str(src), str(dest / name), how))
            names.append(name)
        if not ops:
            return
        target_view = next((v for v in self.d.views.values() if v.folder == dest), None)
        if target_view and cell is not None and target_view.grid:
            taken = {c for n, c in target_view.placement.items()}
            for n in names:
                want = cell if cell not in taken else ig.nearest_free(cell, taken, target_view.grid)
                target_view.pending[n] = want
                taken.add(want)

        def done(errors):
            if errors:
                tell("Couldn't move everything", "\n".join(errors[:5]))
            for v in self.d.views.values():
                v.rescan()
            return False
        file_ops(ops, done)

    # ---------------------------------------------------------- keyboard
    def on_key(self, _area, ev):
        Gdk = self.d.Gdk
        k = Gdk.keyval_name(ev.keyval) or ""
        ctrl = bool(ev.state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(ev.state & (Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SUPER_MASK))
        sel = [n for n in self.reading_order() if n in self.selected]
        if k == "Escape":
            self.cut = set()
            self.focus.escape()
            self.area.queue_draw()
        elif k == "F2" and len(sel) == 1:
            self.start_rename(sel[0])
        elif k in ("Delete", "KP_Delete") and sel:
            self.trash_items(sel)
        elif k in ("Return", "KP_Enter") and sel:
            self.open_items(sel)
        elif k == "F5":
            self.rescan()
        elif k in ("Left", "Right", "Up", "Down", "Home", "End"):
            order = self.reading_order()
            if not order:
                return True
            cur = self.last_found if self.last_found in self.selected else (sel[0] if sel else None)
            if k == "Home" or (cur is None and k != "End"):
                nxt = order[0]
            elif k == "End":
                nxt = order[-1]
            else:
                nxt = ig.neighbour(self.placement, cur, k.lower()) or cur
            self.select_one(nxt)
        elif ctrl and k.lower() == "a":
            self.selected = set(self.placement)
            self.area.queue_draw()
        elif ctrl and k.lower() in ("c", "x") and sel:
            self.copy_items(sel, cut=k.lower() == "x")
        elif ctrl and k.lower() == "v":
            self.paste(None)
        elif not ctrl and not alt:
            ch = chr(Gdk.keyval_to_unicode(ev.keyval)) if Gdk.keyval_to_unicode(ev.keyval) else ""
            if ch and ch.isprintable() and not (ch == " " and not self.typed):
                self.typed += ch
                self.d.later(f"typed{self.screen}", 1000, self._clear_typed)
                found = ig.find_prefix([(n, self.items[n].label) for n in self.reading_order()], self.typed, self.last_found)
                if found:
                    self.select_one(found)
            else:
                return False
        else:
            return False
        return True

    def _clear_typed(self):
        self.typed = ""

    def select_one(self, name):
        self.selected = {name}
        self.last_found = name
        self.area.queue_draw()

    # ---------------------------------------------------------- doing things
    def launch_context(self):
        return self.d.Gdk.Display.get_default().get_app_launch_context()

    def open_items(self, names):
        Gio, GLib = self.d.Gio, self.d.GLib
        self.focus.launching()      # the window that opens gets the keyboard
        for n in names:
            it = self.items.get(n)
            if not it:
                continue
            try:
                if it.kind == "trash":
                    self.open_folder_uri("trash:///")
                elif it.kind == "app":
                    if not it.trusted and not self.ask_trust(it):
                        continue
                    it.app.launch([], self.launch_context())
                elif it.kind == "link":
                    if not it.trusted and not self.ask_trust(it):
                        continue
                    if it.url:
                        Gio.AppInfo.launch_default_for_uri(it.url, self.launch_context())
                    else:
                        tell("Can't open this shortcut", f"{it.label}: the program it starts isn't installed.")
                elif it.kind == "dir":
                    self.open_folder_uri(it.uri())
                else:
                    try:
                        Gio.AppInfo.launch_default_for_uri(it.uri(), self.launch_context())
                    except GLib.Error:
                        self.open_with(it)
            except GLib.Error as e:
                tell("Couldn't open " + it.label, e.message)

    def open_folder_uri(self, uri):
        Gio = self.d.Gio
        app = Gio.AppInfo.get_default_for_type("inode/directory", False)
        if app:
            app.launch_uris([uri], self.launch_context())
        elif not run_bg("thunar", uri):
            Gio.AppInfo.launch_default_for_uri(uri, self.launch_context())

    def ask_trust(self, it):
        """Shortcuts that aren't marked as yours ask once before they run (like today)."""
        Gtk = self.d.Gtk
        dlg = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION, text=f"Start “{it.label}”?")
        dlg.format_secondary_text("This shortcut isn't marked as trusted. Only start it if you know where it came from.")
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Trust and start", Gtk.ResponseType.OK)
        dlg.set_keep_above(True)
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        if ok:
            try:
                os.chmod(it.path, os.stat(it.path).st_mode | 0o100)
                subprocess.run(["gio", "set", str(it.path), "metadata::trust", "true"], capture_output=True, timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass
            it.trusted = True
        return ok

    def open_with(self, it):
        Gtk, Gio = self.d.Gtk, self.d.Gio
        dlg = Gtk.AppChooserDialog.new_for_content_type(None, 0, it.ctype or "application/octet-stream")
        if dlg.run() == Gtk.ResponseType.OK:
            app = dlg.get_app_info()
            if app:
                app.launch([Gio.File.new_for_path(str(it.path))], self.launch_context())
        dlg.destroy()

    def paths_of(self, names):
        return [str(self.items[n].path) for n in names if n in self.items and self.items[n].path]

    def trash_items(self, names):
        self.trash_paths(self.paths_of(names))

    def trash_paths(self, paths):
        Gio, GLib = self.d.Gio, self.d.GLib
        failed = []
        for p in paths:
            try:
                Gio.File.new_for_path(p).trash(None)
            except GLib.Error as e:
                failed.append(f"{Path(p).name}: {e.message}")
        if failed:
            tell("Couldn't move to the Trash", "\n".join(failed[:5]))
        self.selected = set()
        for v in self.d.views.values():
            v.rescan()

    def copy_items(self, names, cut):
        Gio = self.d.Gio
        uris = [Gio.File.new_for_path(p).get_uri() for p in self.paths_of(names)]
        if not uris:
            return
        self.d.clipboard.set(uris, cut)
        for v in self.d.views.values():
            v.cut = set()
            v.area.queue_draw()
        self.cut = set(n for n in names if n in self.items) if cut else set()
        self.area.queue_draw()

    def paste(self, cell):
        Gio = self.d.Gio
        got = self.d.clipboard.get()
        if not got:
            return
        uris, cut = got
        paths = [p for p in (Gio.File.new_for_uri(u).get_path() for u in uris) if p]
        self.transfer(paths, self.folder, "move" if cut else "copy", cell)
        if cut:
            self.d.clipboard.mine = None
            if self.d.clipboard.wayland:
                run_bg("wl-copy", "--clear")

    def new_folder(self, cell):
        name = ig.unique_name(self.folder, "New folder")
        try:
            (self.folder / name).mkdir()
        except OSError as e:
            tell("Couldn't make a folder", str(e))
            return
        self.pending[name] = cell
        self.pending_rename = name
        self.rescan()

    def new_file(self, cell):
        name = ig.unique_name(self.folder, "New text document.txt")
        try:
            (self.folder / name).touch()
        except OSError as e:
            tell("Couldn't make a file", str(e))
            return
        self.pending[name] = cell
        self.pending_rename = name
        self.rescan()

    def sort_by(self, how):
        self.d.positions["sort"] = how
        names = ig.sort_names([(i.name, i.label, i.is_dir, i.ctype, i.size, i.mtime) for i in self.items.values()],
                              how, self.d.look["folders_first"])
        if self.grid:
            self.placement = ig.place(names, {}, self.grid)
            saved = self.saved()
            saved.clear()
            self.commit()
            self.area.queue_draw()

    def move_to_screen(self, names, n):
        target = self.d.view_for_screen(n)
        if not target:
            return
        paths = [p for p in self.paths_of(names) if not (self.main and Path(p).name in ig.MAIN_ONLY)]
        self.transfer(paths, target.folder, "move")

    # ---------------------------------------------------------- rename
    def start_rename(self, name):
        Gtk = self.d.Gtk
        it = self.items.get(name)
        if not it or it.kind == "trash" or name not in self.placement or not self.grid:
            return
        self.finish_rename(True)
        self.focus.rename_started()
        renaming_flag(True)
        x, y, cw, _ch = self.grid.rect(*self.placement[name])
        e = Gtk.Entry()
        e.set_text(it.label)
        e.set_alignment(0.5)
        e.set_halign(Gtk.Align.START)
        e.set_valign(Gtk.Align.START)
        w = max(int(cw) + 40, 160)
        e.set_margin_start(max(0, int(x + cw / 2 - w / 2)))
        e.set_margin_top(int(y + max(4, self.d.look["gap_y"] // 2 + 2) + self.d.look["icon"] + 2))
        e.set_size_request(w, -1)
        e.get_style_context().add_class("dv-rename")
        e.connect("activate", lambda *_: self.finish_rename(True))
        e.connect("key-press-event", self._rename_key)
        e.connect("focus-out-event", lambda *_: self.finish_rename(True) and False)
        self.rename_entry = (e, name)
        self.overlay.add_overlay(e)
        e.show()
        e.grab_focus()
        stem = it.label.rsplit(".", 1)[0] if (it.kind == "file" and "." in it.label[1:]) else it.label
        e.select_region(0, len(stem))

    def _rename_key(self, _e, ev):
        if self.d.Gdk.keyval_name(ev.keyval) == "Escape":
            self.finish_rename(False)
            self.focus.escape()
            return True
        return False

    def finish_rename(self, commit):
        if not self.rename_entry:
            return
        e, name = self.rename_entry
        self.rename_entry = None
        new = e.get_text().strip()
        e.destroy()
        self.focus.rename_finished()
        renaming_flag(False)
        if not self.pointer_inside:      # renamed with the pointer elsewhere: let go now
            self.focus.pointer_left()
        self.area.grab_focus()
        it = self.items.get(name)
        if not commit or not it or not new or new == it.label:
            return
        if it.kind in ("app", "link"):   # a shortcut: change the name it shows, keep its file
            GLib = self.d.GLib
            kf = GLib.KeyFile()
            try:
                kf.load_from_file(str(it.path), GLib.KeyFileFlags.KEEP_COMMENTS | GLib.KeyFileFlags.KEEP_TRANSLATIONS)
                for key in kf.get_keys("Desktop Entry")[0]:
                    if key.startswith("Name["):
                        kf.remove_key("Desktop Entry", key)
                kf.set_string("Desktop Entry", "Name", new)
                kf.save_to_file(str(it.path))
            except GLib.Error as err:
                tell("Couldn't rename", err.message)
            self.rescan()
            return
        if "/" in new:
            tell("Couldn't rename", "A name can't contain /")
            return
        if (self.folder / new).exists() and new.lower() != name.lower():
            tell("Couldn't rename", f"There's already something called “{new}” here.")
            return
        try:
            self.d.Gio.File.new_for_path(str(it.path)).set_display_name(new, None)
        except self.d.GLib.Error as err:
            tell("Couldn't rename", err.message)
            return
        # keep its place and selection
        if name in self.placement:
            self.pending[new] = self.placement[name]
            saved = self.saved()
            if name in saved:
                saved[new] = saved.pop(name)
        self.selected = {new}
        self.rescan()

    # ---------------------------------------------------------- menus
    def menu(self, entries, sub=False):
        Gtk = self.d.Gtk
        m = Gtk.Menu()
        m.get_style_context().add_class("dv-desktop-menu")
        for e in entries:
            if e is None:
                m.append(Gtk.SeparatorMenuItem())
                continue
            label, what = e[0], e[1]
            mi = Gtk.MenuItem(label=label)
            if isinstance(what, list):
                mi.set_submenu(self.menu(what, True))
            elif what is None:
                mi.set_sensitive(False)
            else:
                mi.connect("activate", lambda _w, f=what: f())
            m.append(mi)
        m.show_all()
        if not sub:
            m.attach_to_widget(self.area, None)
            m.connect("deactivate", lambda w: self.d.GLib.idle_add(w.destroy))
            m.connect("deactivate", lambda _w: self.d.GLib.idle_add(lambda: self.menu_closed() and False))
            self.open_menu = m
        return m

    def item_menu(self):
        names = [n for n in self.reading_order() if n in self.selected]
        if not names:
            return self.menu([])
        if names == [ig.TRASH]:
            return self.menu([("Open", lambda: self.open_items(names)), None,
                              ("Empty Trash", self.empty_trash if trash_count() else None)])
        names = [n for n in names if n != ig.TRASH]
        one = self.items[names[0]] if len(names) == 1 else None
        entries = [("Open", lambda: self.open_items(names))]
        if one and one.kind == "file":
            entries.append(("Open with…", lambda: self.open_with(one)))
        if one and one.kind == "dir":
            entries.append(("Open terminal here", lambda: run_bg("dantevera-terminal", cwd=str(one.path))))
        entries += [None, ("Cut", lambda: self.copy_items(names, True)), ("Copy", lambda: self.copy_items(names, False)), None]
        if one:
            entries.append(("Rename", lambda: self.start_rename(names[0])))
        entries.append(("Move to Trash", lambda: self.trash_items(names)))
        others = [v.screen for v in self.d.views.values() if v is not self]
        movable = [n for n in names if not (self.main and n in ig.MAIN_ONLY)]
        if others and movable:
            entries += [None, ("Move to screen", [(f"Screen {n}" + (" (main)" if n == 1 else ""),
                                                   lambda n=n: self.move_to_screen(movable, n)) for n in sorted(others)])]
        if one:
            entries += [None, ("Properties", lambda: self.properties(one))]
        return self.menu(entries)

    def space_menu(self, cell):
        got = self.d.clipboard.mine if not self.d.clipboard.wayland else True
        return self.menu([
            ("Sort by", [("Name", lambda: self.sort_by("name")), ("Type", lambda: self.sort_by("type")),
                         ("Size", lambda: self.sort_by("size")), ("Date modified", lambda: self.sort_by("date"))]),
            ("Refresh", self.rescan), None,
            ("Paste", (lambda: self.paste(cell)) if got else None), None,
            ("New", [("Folder", lambda: self.new_folder(cell)), ("Text document", lambda: self.new_file(cell))]),
            None,
            ("Open in Files", lambda: self.open_folder_uri(self.d.Gio.File.new_for_path(str(self.folder)).get_uri())),
            ("Open terminal here", lambda: run_bg("dantevera-terminal", cwd=str(self.folder))), None,
            ("Change wallpaper…", lambda: self._settings("background")),
            ("Desktop settings…", lambda: self._settings("windows")),
        ])

    def _settings(self, page):
        self.focus.launching()
        run_bg("dantevera-settings", page)

    def empty_trash(self):
        Gtk = self.d.Gtk
        dlg = Gtk.MessageDialog(message_type=Gtk.MessageType.WARNING, text="Empty the Trash?")
        dlg.format_secondary_text("Everything in the Trash is deleted for good.")
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Empty Trash", Gtk.ResponseType.OK)
        dlg.set_keep_above(True)
        if dlg.run() == Gtk.ResponseType.OK:
            run_bg("gio", "trash", "--empty")
        dlg.destroy()

    def properties(self, it):
        Gtk, Gio = self.d.Gtk, self.d.Gio
        dlg = Gtk.Dialog(title=f"{it.label} – Properties")
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        dlg.set_keep_above(True)
        grid = Gtk.Grid(column_spacing=16, row_spacing=8, margin=16)
        kind = Gio.content_type_get_description(it.ctype) if it.ctype else ("Folder" if it.is_dir else "File")
        if it.kind == "app":
            kind = "Shortcut to an app"
        rows = [("Name", it.label), ("Type", kind), ("Location", str(it.path.parent) if it.path else "")]
        if not it.is_dir:
            rows.append(("Size", self.d.GLib.format_size(it.size)))
        if it.mtime:
            rows.append(("Modified", time.strftime("%d %B %Y, %H:%M", time.localtime(it.mtime))))
        if it.kind == "app" and it.app:
            rows.append(("Starts", it.app.get_commandline() or ""))
        for i, (k, v) in enumerate(rows):
            a = Gtk.Label(label=k, xalign=0)
            a.get_style_context().add_class("dim-label")
            b = Gtk.Label(label=v, xalign=0, selectable=True, wrap=True, max_width_chars=48)
            grid.attach(a, 0, i, 1, 1)
            grid.attach(b, 1, i, 1, 1)
        dlg.get_content_area().add(grid)
        dlg.show_all()
        dlg.connect("response", lambda d, _r: d.destroy())


def rounded(cr, x, y, w, h, r):
    import math
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


# ------------------------------------------------------------------ command line
def signal_running(sig=signal.SIGUSR1):
    try:
        pid = int(PIDFILE.read_text().strip())
        os.kill(pid, sig)
        return True
    except (OSError, ValueError):
        return False


def self_test():
    """For the USB stick's self-test: everything imports and the layout code works."""
    LS = _gi()[-1]
    import cairo
    import tempfile
    assert LS is not None, "gir1.2-gtklayershell-0.1 is missing"
    assert cairo.FORMAT_ARGB32 is not None
    g = ig.Grid(1920, 1044, *ig.cell_size(ig.desktop_settings()))
    p = ig.place(["a", "b", "c"], {"b": [0, 0]}, g)
    assert p["b"] == (0, 0) and p["a"] == (0, 1), p
    pos = ig.pcmanfm_positions("[browser.desktop]\npos=@Point(20 32)\n\n[My%20file.txt]\npos=@Point(20 146)\n",
                               "[Desktop]\nWorkAreaMargins=20, 32, 20, 20\n")
    assert pos == {"browser.desktop": (0, 0), "My file.txt": (0, 1)}, pos
    f = ig.FocusPolicy(lambda m: None)
    f.clicked()
    f.window_opened("abc")
    assert f.mode == ig.NONE
    with tempfile.TemporaryDirectory() as t:
        assert ig.unique_name(t, "x.txt") == "x.txt"
    print("dantevera-icons: OK")
    return 0


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    if "--self-test" in argv:
        return self_test()
    if "--import" in argv:   # the classic desktop's positions (only while you haven't moved anything here)
        cur = ig.load_positions()
        if cur is None or cur.get("source") == "import":
            data = ig.import_pcmanfm()
            data["source"] = "import"
            if cur:
                data["sort"] = cur.get("sort", "name")
            ig.save_positions(data)
            signal_running()
        return 0
    for flag, fn in (("--keep", ig.keep), ("--use", ig.use)):
        if flag in argv:
            i = argv.index(flag)
            name = argv[i + 1] if i + 1 < len(argv) else ""
            if not name.isalpha():
                return 1
            data = ig.load_positions()
            if data:
                fn(data, name)
                ig.save_positions(data)
                if flag == "--use":
                    signal_running()
            return 0
    window = "--window" in argv
    screens, size, desktop = 2, (1280, 720), None
    if "--screens" in argv:
        screens = max(1, int(argv[argv.index("--screens") + 1]))
    if "--size" in argv:
        w, h = argv[argv.index("--size") + 1].lower().split("x")
        size = (int(w), int(h))
    if "--desktop" in argv:
        desktop = argv[argv.index("--desktop") + 1]
    _, Gdk, _, _, _, _, _, _, LS = _gi()
    if not window:
        if LS is None or (hasattr(LS, "is_supported") and not LS.is_supported()):
            print("dantevera-icons: this session has no desktop layer (needs Wayland with layer-shell); "
                  "try --window", file=sys.stderr)
            return 1
    d = Desktop(window_mode=window, screens=screens, size=size, desktop=desktop)
    css = d.Gtk.CssProvider()
    css.load_from_data(b"""
        entry.dv-rename { background: #181A1D; color: #E8E8E3; border: 1px solid %s; border-radius: 3px;
                          padding: 2px 6px; font-family: "IBM Plex Sans"; }
    """.replace(b"%s", d.look["accent"].encode()))
    d.Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
    return d.run()
