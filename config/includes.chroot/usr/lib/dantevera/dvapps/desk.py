"""Desktop settings: display size, window style, taskbar, Start key, desktop icons, title bars.

Settings live in ~/.config/dantevera/desktop.json. From them this writes three small files
that the DanteVera configs include, so your own edits elsewhere are never touched:
  ~/.config/hypr/display.conf     the monitor scale
  ~/.config/hypr/desktop.conf     window style, Start menu rules, title bars
  ~/.config/waybar/layout.jsonc   taskbar position and pinned apps
"""
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

from . import desktopapps, screens

HOME = Path.home()
CFG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
SETTINGS = CFG / "dantevera" / "desktop.json"
DISPLAY_CONF = CFG / "hypr" / "display.conf"
DESKTOP_CONF = CFG / "hypr" / "desktop.conf"
LAYOUT = CFG / "waybar" / "layout.jsonc"
SIZE_CSS_PATH = CFG / "waybar" / "size.css"
DEFAULTS = {"scale": "auto", "mode": "floating", "taskbar": "top", "super_start": True, "search_box": True, "taskbar_size": "normal", "taskbar_stats": "auto", "icons": True, "titlebars": "auto",
            # Settings app: input, accessibility, per-monitor resolution and rotation
            "kb_layout": "us", "sensitivity": 0.0, "natural_scroll": True, "tap_to_click": True,
            "cursor_size": 24, "reduce_motion": False, "text_scale": 1.0, "monitors": {}, "auto_rotate": True,
            # The desktop (wallpaper and icons): DanteVera's own, or "pcmanfm" for the classic one
            "desktop_engine": "dantevera"}
SCALES = ["auto", "1", "1.25", "1.5", "1.75", "2"]
START_W, START_H = 680, 600
PANEL_W, PANEL_H = 400, 700
STATS_W, STATS_H = 360, 650
BAR_H = 36
# Taskbar sizes (Settings → Taskbar & Start): height, text size, icon scale
BAR_SIZES = {"small": (30, 11, 0.82), "normal": (36, 12, 1.0), "large": (44, 14, 1.25)}


def bar_size(s=None):
    return BAR_SIZES.get((s or load()).get("taskbar_size"), BAR_SIZES["normal"])


# Title bars built by DanteVera for this exact Hyprland (package dantevera-hyprbars)
HYPRBARS = "/usr/lib/dantevera/hyprbars/hyprbars.so"


TITLEBAR_H = 30


def hyprbars_installed():
    return os.path.exists(HYPRBARS)


def titlebar_height():
    """Height of DanteVera's title bar above each window (0 when they're off). It's drawn above the
    window's own area, so maximizing and snapping leave room for it below the taskbar."""
    try:
        return TITLEBAR_H if load()["titlebars"] and hyprbars_installed() else 0
    except Exception:
        return 0


def _hyprpm_built():
    """Title bars built by hand with hyprpm (the old way)."""
    import getpass
    return any(Path(d).is_dir() for d in (f"/var/cache/hyprpm/{getpass.getuser()}/hyprland-plugins",
                                          HOME / ".local/share/hyprpm/hyprland-plugins"))


def load():
    try:
        data = json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        data = {}
    s = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    if s["titlebars"] == "auto":        # not chosen yet: on when our title bars are installed
        s["titlebars"] = hyprbars_installed()
    elif s["titlebars"] and not hyprbars_installed() and not _hyprpm_built():
        s["titlebars"] = False          # turned on, but the title bars aren't there (e.g. removed)
    return s


def save(s, only=None):
    """Write the settings. With only=KEY, just that one is stored as chosen; the rest keep their
    saved value (so a setting left on "auto", like title bars, stays automatic)."""
    if only is not None:
        try:
            data = json.loads(SETTINGS.read_text())
        except (OSError, ValueError):
            data = {}
        data[only] = s[only]
        s = data
    desktopapps.write_safely(SETTINGS, json.dumps(s, indent=2) + "\n")


# ------------------------------------------------------------------ Hyprland IPC
def _sock(name):
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    run = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    if not sig:
        return None
    for base in (Path(run) / "hypr" / sig, Path("/tmp/hypr") / sig):
        if (base / name).exists():
            return str(base / name)
    return None


def hypr(cmd):
    """Send one request to Hyprland (e.g. 'j/monitors', 'dispatch ...'). Returns the reply text."""
    path = _sock(".socket.sock")
    if not path:
        return ""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(3)
        s.connect(path)
        s.sendall(cmd.encode())
        out = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            out += chunk
    return out.decode(errors="replace")


def hypr_json(what):
    try:
        return json.loads(hypr("j/" + what) or "null")
    except ValueError:
        return None


# ------------------------------------------------------------------ who has the keyboard
def visible_workspaces():
    """The workspaces you can see now: one per screen, plus an open special one."""
    out = set()
    for m in hypr_json("monitors") or []:
        for k in ("activeWorkspace", "specialWorkspace"):
            if (m.get(k) or {}).get("id"):
                out.add(m[k]["id"])
    return out


def active_on_screen():
    """The window Hyprland calls active, if you can see it."""
    c = hypr_json("activewindow")
    if c and c.get("address") and c["workspace"]["id"] in visible_workspaces():
        return c
    return None


def hand_keyboard_back():
    """Give the keyboard to the active window. The desktop does this *before* it stops asking for the
    keyboard: Hyprland 0.55 otherwise takes the keyboard away and gives it to nobody (see CLAUDE.md)."""
    c = active_on_screen()
    if c:
        hypr(f"dispatch focuswindow address:{c['address']}")
    return c


def inside(c, x, y):
    (cx, cy), (w, h) = c["at"], c["size"]
    return cx <= x < cx + w and cy <= y < cy + h


def pointer_on_window():
    """Is the pointer on a window (not on the desktop or a bar)?"""
    p, seen = hypr_json("cursorpos"), visible_workspaces()
    return bool(p) and any(c.get("mapped", True) and not c.get("hidden") and c["workspace"]["id"] in seen
                           and inside(c, p["x"], p["y"]) for c in hypr_json("clients") or [])


# ------------------------------------------------------------------ display size
def _edid_size_cm(connector):
    """Physical screen size from the monitor's EDID (bytes 21-22, in cm)."""
    for d in Path("/sys/class/drm").glob(f"card*-{connector}"):
        try:
            e = (d / "edid").read_bytes()
        except OSError:
            continue
        if len(e) >= 23 and e[21] and e[22]:
            return e[21], e[22]
    return None


def valid_scale(target, w, h):
    """Hyprland wants a scale in 1/120 steps that divides the resolution evenly; pick the nearest."""
    best = None
    for k in range(120, 361):
        if (w * 120) % k or (h * 120) % k:
            continue
        d = abs(k / 120 - target)
        if best is None or d < best[0]:
            best = (d, k)
    return round(best[1] / 120, 6) if best else 1


def auto_scale(mon):
    """Windows-like default size: about 130 dots per inch is 100%; laptops round to quarter steps."""
    w, h = mon["width"], mon["height"]     # the panel's own, also when it's turned (like the EDID size)
    size = _edid_size_cm(mon["name"])
    if not size:
        target = 2 if w >= 3200 else 1.5 if w >= 2500 else 1
    else:
        dpi = w / (size[0] / 2.54)
        target = max(1, min(3, round(dpi / 130 * 4) / 4))
        if dpi < 150 and w <= 1920:  # ordinary desktop monitors stay at 100%
            target = 1
    return valid_scale(target, w, h)


def _mode(o):
    """The saved resolution, or "" when nothing (or something odd) is saved."""
    mode = str(o.get("mode") or "")
    return mode if re.fullmatch(r"[1-9]\d{2,4}x[1-9]\d{2,4}(@\d{1,3}(\.\d{1,3})?)?", mode) else ""


def _xy(text):
    text = str(text or "")
    return tuple(int(v) for v in text.split("x")) if re.fullmatch(r"-?\d+x-?\d+", text) else None


def _transform(o):
    return int(o["transform"]) if str(o.get("transform")) in tuple("1234567") else 0


def area_now(m):
    """The room a screen takes in the layout now."""
    return screens.logical(m["width"], m["height"], m.get("scale") or 1, m.get("transform", 0))


def screen_plan(s, monitors):
    """What each connected screen gets: {name: {mode, scale, transform, area, pos}}. pos is None when it was
    never arranged (Hyprland then puts it to the right of the others). Saved positions are fitted together
    again every time, because turning or resizing one screen, or unplugging one, changes what touches."""
    plan, old = {}, {}
    for m in monitors or []:
        o = s["monitors"].get(m["name"], {})
        mode = _mode(o)             # a bad saved value must not stop the screens from being set up
        w, h = (int(v) for v in mode.split("@")[0].split("x")) if mode else (m["width"], m["height"])
        sc = auto_scale(m) if s["scale"] == "auto" else valid_scale(float(s["scale"]), m["width"], m["height"])
        if mode:                    # scale must divide the chosen resolution
            sc = valid_scale(sc, w, h)
        t = _transform(o)
        plan[m["name"]] = {"mode": mode or "preferred", "scale": sc, "transform": t,
                           "area": screens.logical(w, h, sc, t), "pos": None}
        if _xy(o.get("position")):
            old[m["name"]] = _xy(o["position"]) + (_xy(o.get("area")) or area_now(m))
    if old:
        for name, pos in screens.tidy({n: plan[n]["area"] for n in old}, old).items():
            plan[name]["pos"] = pos
    return plan


def monitor_lines(s, monitors):
    out = []
    for name, p in screen_plan(s, monitors).items():
        pos = f"{p['pos'][0]}x{p['pos'][1]}" if p["pos"] else "auto"
        out.append(f"{name}, {p['mode']}, {pos}, {p['scale']:g}" + (f", transform, {p['transform']}" if p["transform"] else ""))
    return out


def display_conf(s, monitors):
    lines = ["# Written by DanteVera (Settings → System → Display). Change it there, or in custom.conf."]
    lines += ["monitor = " + ln for ln in monitor_lines(s, monitors)]
    lines.append("monitor = , preferred, auto, auto")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ a tablet turned in your hands
TURNED = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "dantevera-rotate"   # written by dantevera-rotate


def built_in(monitors):
    return next((m for m in monitors or [] if re.match(r"(eDP|DSI|LVDS)", m["name"])), None)


def turn(t, s=None):
    """Turn the built-in screen, touch and pen for now (not saved), and move the others out of its way."""
    s = s or load()
    monitors = hypr_json("monitors") or []
    m = built_in(monitors)
    if not m:
        return
    saved = {**s["monitors"], m["name"]: {**s["monitors"].get(m["name"], {}), "transform": t}}
    hypr("[[BATCH]]" + ";".join([f"keyword monitor {ln}" for ln in monitor_lines({**s, "monitors": saved}, monitors)]
                                + [f"keyword input:touchdevice:transform {t}", f"keyword input:tablet:transform {t}"]))


def turned():
    try:
        t = TURNED.read_text().strip()
    except OSError:
        return None
    return int(t) if t in tuple("0123") else None


def forget_turn():
    """You chose an orientation yourself: that one counts until the device is turned again."""
    if turned() is not None:
        TURNED.write_text("")


# ------------------------------------------------------------------ windows / start menu / title bars
WS_PER_SCREEN = 5


def screen_order(s, monitors):
    """Monitors left to right (then top to bottom), by the arrangement you saved or Hyprland's."""
    def where(m):
        x, y = _xy(s["monitors"].get(m["name"], {}).get("position")) or (m.get("x", 0), m.get("y", 0))
        return (x, y, m["name"])
    return sorted(monitors or [], key=where)


def workspace_conf(s, monitors):
    """Each screen gets its own workspaces 1–5 (Super + 1–5 works on the screen you're on)."""
    out = ["# Workspaces: 1–5 on every screen (Super + 1–5 / Super + Shift + 1–5 use the screen you're on)"]
    names = [m["name"] for m in screen_order(s, monitors)]
    for name, i in screens.slots(s["monitors"], names).items():
        for k in range(1, WS_PER_SCREEN + 1):
            ws = i * WS_PER_SCREEN + k
            out.append(f"workspace = {ws}, monitor:{name}, persistent:true" + (", default:true" if k == 1 else ""))
    for k in range(1, WS_PER_SCREEN + 1):
        out += [f"unbind = $mod, {k}", f"bind = $mod, {k}, exec, dantevera-ws {k}",
                f"unbind = $mod SHIFT, {k}", f"bind = $mod SHIFT, {k}, exec, dantevera-ws {k} move"]
    return out + [""]


def desktop_conf(s, monitors):
    out = ["# Written by DanteVera (Settings → Personalization). Change it there; your own rules go in custom.conf.", ""]
    out += workspace_conf(s, monitors)
    out += ["# Keyboard, mouse and touchpad (Settings → Bluetooth & devices, Time & language)",
            "input {",
            f"    kb_layout = {s['kb_layout']}",
            f"    sensitivity = {float(s['sensitivity']):.2f}",
            "    touchpad {",
            f"        natural_scroll = {'true' if s['natural_scroll'] else 'false'}",
            f"        tap-to-click = {'true' if s['tap_to_click'] else 'false'}",
            "    }",
            "}",
            f"env = XCURSOR_SIZE,{int(s['cursor_size'])}",
            f"env = HYPRCURSOR_SIZE,{int(s['cursor_size'])}", "",
            "# Electron apps (Lunar Client, Discord, VS Code…) as real Wayland windows: under XWayland they",
            "# sometimes took clicks but not typing until you switched to another window and back",
            "env = ELECTRON_OZONE_PLATFORM_HINT,auto", "",
            "# Password boxes for installs and updates", "exec-once = dantevera-polkit", "",
            "# Warns when the disk is nearly full", "exec-once = dantevera-disk-check", "",
            "# Says when an update needs you to sign out and back in, and when your files have no backup",
            "exec-once = dantevera-reminders", "",
            "# MouseVera (one mouse and keyboard for two computers), if it's installed and set to start",
            "exec-once = sh -c 'command -v mousevera >/dev/null && exec mousevera --background --if-enabled'", "",
            "# Remote Help: answers when someone on your Tailscale asks to help you (you choose Allow or Deny)",
            "exec-once = dantevera-remote-help --daemon", "",
            "# A window that asks for attention when it opens (a terminal from the Store, a game) gets it",
            "misc {", "    focus_on_activate = true", "}", "",
            "# Hyprland's own news window stays away: DanteVera shows What's new itself",
            "ecosystem {", "    no_update_news = true", "}", "",
            "# The pointer stays where you left it when a window opens or gets focus", "cursor {",
            "    no_warps = true", "}", "",
            "# Games: fullscreen games may skip waiting for the screen refresh (lower input lag)",
            "general {", "    allow_tearing = true", "}",
            r"windowrule = immediate on, match:class ^(steam_app_\d+|gamescope|.*\.exe)$", ""]
    if s["reduce_motion"]:
        out += ["# Settings → Accessibility → Reduce motion", "animations {", "    enabled = false", "}", ""]
    if s["mode"] == "floating":
        out += ["# Floating windows, like Windows: drag, resize, snap with Super+arrows",
                "windowrule = float on, match:class .*",
                "# Click a window to focus it (hovering doesn't steal focus)",
                "input {",
                "    follow_mouse = 2",
                "}",
] + ([] if s["titlebars"] else [
                "# Title bars with minimize, maximize and close on GTK apps (Files, Terminal…)",
                "env = GTK_CSD,1"]) + [""]
    top = s["taskbar"] == "top"
    y = bar_size(s)[0] + 6
    out += ["# The Start menu",
            f"windowrule = float on, pin on, size {START_W} {START_H}, "
            + (f"move 8 {y}" if top else f"move 8 monitor_h-{START_H + y}")
            + ", match:class org.dantevera.start", "",
            "# Quick settings (top right, by the clock) and the power screen",
            f"windowrule = float on, pin on, size {PANEL_W} {PANEL_H}, "
            + (f"move monitor_w-{PANEL_W + 8} {y}" if top else f"move monitor_w-{PANEL_W + 8} monitor_h-{PANEL_H + y}")
            + ", match:class org.dantevera.panel",
            "windowrule = float on, pin on, size monitor_w monitor_h, move 0 0, match:class org.dantevera.power",
            "# The STATS pop-up (by the STATS button on the right of the taskbar)",
            f"windowrule = float on, pin on, size {STATS_W} {STATS_H}, "
            + (f"move monitor_w-{STATS_W + 8} {y}" if top else f"move monitor_w-{STATS_W + 8} monitor_h-{STATS_H + y}")
            + ", match:class org.dantevera.stats",
            "windowrule = float on, size 1000 760, match:class org.dantevera.hello",
            "windowrule = float on, size 980 640, match:class org.dantevera.games",
            "windowrule = float on, pin on, size 634 300, match:class org.dantevera.snap", ""]
    if s["super_start"]:
        out += ["# Tap Super on its own to open Start", "bindr = SUPER, SUPER_L, exec, dantevera-start", ""]
    out += ["# Clicking anywhere else closes Start and quick settings (the click still goes through)",
            "bindn = , mouse:272, exec, /usr/lib/dantevera/popup-click", ""]
    if s["titlebars"]:
        out += ["# Title bars (hyprbars plugin, built by DanteVera for this Hyprland)",
                f"plugin = {HYPRBARS}" if hyprbars_installed() else "exec-once = hyprpm reload -n",
                "plugin {",
                "    hyprbars {",
                f"        bar_height = {TITLEBAR_H}",
                "        bar_color = rgb(181A1D)",
                "        col.text = rgb(E8E8E3)",
                "        bar_text_font = IBM Plex Sans",
                "        bar_text_size = 10",
                "        bar_part_of_window = true",
                "        bar_precedence_over_border = true",
                "        on_double_click = dantevera-wm maximize",
                "        hyprbars-button = rgb(E0301E), 16, ✕, hyprctl dispatch killactive, rgb(FFFFFF)",
                "        hyprbars-button = rgb(2A2E33), 16, □, dantevera-wm maximize, rgb(E8E8E3)",
                "        hyprbars-button = rgb(2A2E33), 16, –, dantevera-wm minimize, rgb(E8E8E3)",
                "    }",
                "}",
                "windowrule = hyprbars:no_bar on, match:class org.dantevera.(start|panel|power|snap)",
                "# Firefox is switched to the system title bar (this one), tabs just below", ""]
        if s["mode"] == "tiled":
            out += ["windowrule = hyprbars:no_bar on, match:float false", ""]
    return "\n".join(out)


# ------------------------------------------------------------------ taskbar
def _bar_can_show(icon):
    """Waybar's image module needs a picture loader: PNG always works, SVG only with librsvg's loader."""
    if not icon or icon.endswith(".xpm"):
        return False
    if icon.endswith(".svg"):
        import glob
        return bool(glob.glob("/usr/lib/*/gdk-pixbuf-2.0/*/loaders/libpixbufloader*svg*.so"))
    return True


PIN_CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "dantevera" / "pins"


def pin_icons(app_id, icon):
    """Two versions of a pinned app's icon for the taskbar: closed, and open (a bar underneath,
    like Windows). Returns (closed, open) PNG paths, or None if pictures can't be made here."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        src = GdkPixbuf.Pixbuf.new_from_file_at_size(icon, 22, 22)
    except Exception:
        return None
    PIN_CACHE.mkdir(parents=True, exist_ok=True)
    out = []
    accent = 0xE0301EFF
    try:  # the accent color of the current theme
        theme = (CFG / "dantevera" / "theme").read_text().strip()
        m = re.search(r"^ACCENT=#?([0-9A-Fa-f]{6})", Path(f"/usr/share/dantevera/themes/{theme}").read_text(), re.M)
        if m:
            accent = int(m.group(1) + "FF", 16)
    except OSError:
        pass
    for state in ("off", "on"):
        canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 26, 30)
        canvas.fill(0x00000000)
        src.copy_area(0, 0, src.get_width(), src.get_height(), canvas, 2, 2)
        if state == "on":
            canvas.new_subpixbuf(5, 27, 16, 3).fill(accent)
        path = PIN_CACHE / f"{app_id}-{state}.png"
        canvas.savev(str(path), "png", [], [])
        out.append(str(path))
    return tuple(out)


TASKBAR_MODULE = "/usr/lib/dantevera/dv-taskbar.so"  # from the dantevera-taskbar package
TASKBAR = {
    "format": "{icon}", "icon-size": 22, "icon-theme": "Papirus-Dark", "tooltip-format": "{title}",
    "on-click": "minimize-raise", "on-click-middle": "close",
    "app_ids-mapping": {"org.dantevera.vera": "dantevera-vera", "org.dantevera.glovestudio": "dantevera-glove",
                        "org.dantevera.flashstation": "dantevera-flash"},
}


def layout(s, width=0):
    """The taskbar's left side: START, pinned apps (which show a bar when open, and switch to the
    open window when clicked), then other open apps, like Windows. width: the narrowest screen, 0 = unknown.
    A bar that doesn't fit runs off the right edge, and the clock and power button with it."""
    p = desktopapps.pins()
    by_id = {a["id"]: a for a in desktopapps.apps()}
    height, _font, k = bar_size(s)
    mods, defs, pinned_classes = ["custom/start"], {}, []
    if s.get("search_box", True):  # a search box like Windows: opens Start to search apps, settings and Google
        mods.append("custom/search")
        # Without its word only the icon is left. Not "": Waybar hides a button that has no text at all.
        defs["custom/search"] = {"format": "\u00a0" if tight(width, k) else "<span size='9.5pt'>Search</span>", "tooltip": False,     # it would cover what you type
                                 "on-click": "dantevera-start --search", "align": 0}
    for i, app_id in enumerate(p["taskbar"]):
        a = by_id.get(app_id)
        icon = desktopapps.icon_path(a["icon"]) if a else None
        if not a or not _bar_can_show(icon):
            continue
        name = f"image#pin{i}"
        mods.append(name)
        icons = pin_icons(app_id, icon)
        cls = desktopapps.window_class(app_id)
        if icons:
            defs[name] = {"exec": f"dantevera-pin '{cls}' '{icons[0]}' '{icons[1]}' '{a['name']}'", "interval": 1,
                          "size": round(26 * k), "tooltip": True, "on-click": f"dantevera-start --launch {app_id}"}
            pinned_classes.append(cls)
        else:
            defs[name] = {"path": icon, "size": round(20 * k), "tooltip": True, "tooltip-format": a["name"],
                          "on-click": f"dantevera-start --launch {app_id}"}
    taskbar = dict(TASKBAR, **({"ignore-list": pinned_classes} if pinned_classes else {}))
    taskbar["icon-size"] = round(TASKBAR.get("icon-size", 18) * k)
    if os.path.exists(TASKBAR_MODULE):
        # DanteVera's own taskbar: when apps don't fit, the rest go into a "+N" menu, so the clock
        # and everything on the right stay visible.
        tb_name = "cffi/taskbar"
        taskbar = {"module_path": TASKBAR_MODULE, "icon-size": taskbar["icon-size"], "position": s["taskbar"],
                   "ignore-list": pinned_classes, "app_ids-mapping": TASKBAR["app_ids-mapping"]}
    else:
        tb_name = "wlr/taskbar"
    mods += ["hyprland/workspaces", "custom/desktop", tb_name]
    right, right_defs = right_side(s, width)
    data = {"position": s["taskbar"], "height": height, "modules-left": mods, "modules-right": right,
            tb_name: taskbar, **defs, **right_defs}
    return "// Written by DanteVera (Settings → Personalization → Taskbar). Change it there.\n" + json.dumps(data, indent=4) + "\n"


# ------------------------------------------------------------------ apply
def _write(path, text):
    old = path.read_text() if path.exists() else None
    if old == text:
        return False
    try:
        desktopapps.write_safely(path, text)
    except OSError as e:        # a full disk: keep the desktop you have
        print(f"dantevera-desk: couldn't write {path}: {e}", file=sys.stderr)
        return False
    return True


def _swaync(top):
    path = CFG / "swaync" / "config.json"
    try:
        text = path.read_text()
    except OSError:
        return
    new = re.sub(r'"positionY":\s*"\w+"', f'"positionY": "{"top" if top else "bottom"}"', text)
    if new != text:
        path.write_text(new)
        subprocess.run(["swaync-client", "-R"], capture_output=True)


FF_MARK = "// DanteVera title bars"


def _firefox_titlebar(ours):
    """With DanteVera's title bars, Firefox uses the system title bar (ours, so it drags, snaps and
    maximizes like every other window) and keeps its tabs just below. Without them, Firefox draws
    its own again. Takes effect the next time Firefox starts."""
    # Newer Firefoxes keep new profiles in ~/.config/mozilla. Before the first start there's no profile yet:
    # /etc/firefox/policies sets the system title bar as the default, so without ours it's always written.
    for base in (HOME / ".config/mozilla/firefox", HOME / ".mozilla/firefox", HOME / ".mozilla/firefox-esr"):
        for prefs in base.glob("*/prefs.js"):
            uj = prefs.parent / "user.js"
            try:
                lines = uj.read_text().splitlines() if uj.exists() else []
            except OSError:
                continue
            want = f'user_pref("browser.tabs.inTitlebar", {0 if ours else 1}); {FF_MARK}'
            new = [ln for ln in lines if FF_MARK not in ln] + [want]
            if new != lines:
                try:
                    uj.write_text("\n".join(new) + "\n")
                except OSError:
                    pass


# The right side of the taskbar. The computer stats can fold into a STATS tab that slides out.
STATS = ["cpu", "memory", "custom/glove", "custom/tailscale", "network", "bluetooth"]


# With the stats spelled out, the normal bar needs about 1490 pixels (measured on Waybar 0.12), and more
# for a few open apps. Without them about 1220 with the updates button, of which the search box's words are 150;
# a battery adds 70, and the open windows need at least 85 (one button and "+N").
ROOM_FOR_STATS, ROOM_FOR_SEARCH = 1600, 1400


def tight(width, k=1.0):
    return 0 < width < ROOM_FOR_SEARCH * k


def stats_in_tab(s, width=0):
    mode = s.get("taskbar_stats", "auto")
    return mode == "tab" or (mode == "auto" and (s.get("taskbar_size") == "large" or 0 < width < ROOM_FOR_STATS))


def right_side(s, width=0):
    if not stats_in_tab(s, width):
        return ["custom/updates", *STATS, "battery", "pulseaudio", "tray", "custom/notification", "custom/clock", "custom/power"], {}
    handle = {"format": "<span size='8.5pt' letter_spacing='1800'>STATS</span>",
              "tooltip-format": "CPU, memory, disk, temperatures, network, Bluetooth and the glove",
              "on-click": "dantevera-stats"}
    return (["custom/updates", "custom/stats", "battery", "pulseaudio", "tray", "custom/notification", "custom/clock", "custom/power"],
            {"custom/stats": handle})


def size_css(s, width=0):
    """Text and key sizes for the chosen taskbar size (imported by the taskbar's style.css)."""
    _h, font, k = bar_size(s)
    return (f"/* Written by DanteVera (Settings → Taskbar & Start → Taskbar size). */\n"
            f"window#waybar * {{ font-size: {font}px; }}\n"
            f"window#waybar #custom-start {{ background-size: {round(17 * k)}px {round(17 * k)}px, 100% 100%;"
            f" padding-left: {round(32 * k)}px; }}\n"
            f"window#waybar #custom-search {{ min-width: {round((12 if tight(width, k) else 150) * k)}px; background-size: {round(14 * k)}px {round(14 * k)}px; }}\n")


def remember_screens(s, monitors):
    """Remember which workspaces belong to which screen, so moving a screen doesn't move its windows; and,
    for places saved before Update 33, the size the screen had there (turning it then keeps its side)."""
    saved = dict(s["monitors"])
    for n, k in screens.slots(saved, [m["name"] for m in screen_order(s, monitors)]).items():
        saved[n] = {**saved.get(n, {}), "slot": k}
    for m in monitors:
        o = saved[m["name"]]
        if _xy(o.get("position")) and not _xy(o.get("area")):
            w, h = area_now(m)
            saved[m["name"]] = {**o, "area": f"{w}x{h}"}
    if saved != s["monitors"]:
        s["monitors"] = saved
        save(s, only="monitors")


def arrange(layout):
    """Save where the screens stand: {name: (x, y)} as dragged in Settings, for the connected ones."""
    s = load()
    monitors = hypr_json("monitors") or []
    plan = screen_plan(s, monitors)
    if set(layout) != set(plan):
        raise ValueError("The screens changed. Try again.")
    remember_screens(s, monitors)       # before they move: whose workspaces are whose
    areas = {n: p["area"] for n, p in plan.items()}
    pos = screens.tidy(areas, {n: (*layout[n], *areas[n]) for n in areas})
    saved = dict(s["monitors"])
    for n, (x, y) in pos.items():
        w, h = areas[n]
        saved[n] = {**saved.get(n, {}), "position": f"{x}x{y}", "area": f"{w}x{h}"}
    set_value("monitors", saved)


def write_bar(s, widths):
    """Write the taskbar's layout and sizes to fit the narrowest screen (they all have the same bar).
    widths: each screen's, in the pixels programs see. Returns whether anything changed."""
    width = min(widths, default=0)
    changed = _write(LAYOUT, layout(s, width))
    return _write(SIZE_CSS_PATH, size_css(s, width)) or changed


def fit_bar(widths):
    """The screens changed (one was turned, plugged in or unplugged): fit the taskbar to them."""
    if write_bar(load(), widths):
        reload_bar()


def reload_bar():
    """The taskbar reads its settings again, as soon as it can take it (see barkeeper.reload)."""
    try:
        subprocess.Popen(["dantevera-bar", "--reload"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def apply(s=None, quiet=False):
    """Write the generated files and tell Hyprland and Waybar to pick them up."""
    s = s or load()
    monitors = hypr_json("monitors") or []
    if monitors:
        remember_screens(s, monitors)
    changed_h = _write(DISPLAY_CONF, display_conf(s, monitors))
    changed_h |= _write(DESKTOP_CONF, desktop_conf(s, monitors))
    changed_w = write_bar(s, [p["area"][0] for p in screen_plan(s, monitors).values()])
    if changed_h and _sock(".socket.sock"):
        hypr("reload")
        if s["auto_rotate"] and turned() is not None:   # reloading put a turned tablet upright again
            turn(turned(), s)
        if s["mode"] == "floating":
            float_existing()
    if changed_w:
        reload_bar()
    _swaync(s["taskbar"] == "top")
    _gnome_settings(s)
    _firefox_titlebar(bool(s["titlebars"]) and hyprbars_installed())
    if changed_h and _sock(".socket.sock"):
        hypr(f"setcursor {_cursor_theme()} {int(s['cursor_size'])}")
    icons_running = desktop_running()
    if s["icons"] and not icons_running and _sock(".socket.sock"):
        subprocess.Popen(["dantevera-desktop", "start"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif not s["icons"] and icons_running:
        subprocess.run(["dantevera-desktop", "stop"], capture_output=True, timeout=10)
    elif icons_running:  # taskbar moved: give the icons room on its side
        subprocess.Popen(["dantevera-desktop", "refresh"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return s


def desktop_running():
    """The desktop icons are running (DanteVera's own or the classic pcmanfm-qt one)."""
    for pattern in ("pcmanfm-qt.*--desktop", "bin/dantevera-icons( |$)"):
        if subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", pattern], capture_output=True).returncode == 0:
            return True
    return False


def _cursor_theme():
    try:
        out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "cursor-theme"],
                             capture_output=True, text=True, timeout=3).stdout.strip().strip("'")
        return out or "Adwaita"
    except Exception:
        return "Adwaita"


def _gnome_settings(s):
    """Text size, cursor size and animations for GTK and other apps that read GNOME's settings."""
    try:  # minimize, maximize and close buttons on apps that draw their own title bar
        subprocess.run(["gsettings", "set", "org.gnome.desktop.wm.preferences", "button-layout",
                        "appmenu:minimize,maximize,close" if s["mode"] == "floating" else "appmenu:close"],
                       capture_output=True, timeout=3)
    except Exception:
        pass
    want = {"text-scaling-factor": f"{float(s['text_scale']):.2f}", "cursor-size": str(int(s["cursor_size"])),
            "enable-animations": "false" if s["reduce_motion"] else "true"}
    for key, val in want.items():
        try:
            cur = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", key],
                                 capture_output=True, text=True, timeout=3).stdout.strip()
            if cur and cur != val and not (key == "text-scaling-factor" and abs(float(cur) - float(val)) < 0.005):
                subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", key, val], capture_output=True, timeout=3)
        except Exception:
            pass


def float_existing():
    """Switching to floating: float the windows already open (rules only touch new ones)."""
    for c in hypr_json("clients") or []:
        if not c.get("floating") and c.get("mapped", True) and c["workspace"]["id"] > 0:
            hypr(f"dispatch setfloating address:{c['address']}")


def tile_existing():
    for c in hypr_json("clients") or []:
        if c.get("floating") and not c.get("pinned") and c["workspace"]["id"] > 0 \
                and c.get("class") != "org.dantevera.start":
            hypr(f"dispatch settiled address:{c['address']}")


def set_value(key, value):
    s = load()
    if key not in DEFAULTS:
        raise ValueError(f"Unknown setting: {key}")
    if key == "monitors":
        value = value if isinstance(value, dict) else json.loads(value)
    elif key in ("sensitivity", "text_scale"):
        value = float(value)
    elif key == "cursor_size":
        value = int(value)
    elif key == "kb_layout":
        if not re.fullmatch(r"[a-z]{2,5}", str(value)):
            raise ValueError("Unknown keyboard layout")
    elif isinstance(DEFAULTS[key], bool) or key == "titlebars":
        value = value if isinstance(value, bool) else str(value).lower() in ("1", "on", "true", "yes")
    elif key == "scale":
        value = str(value).rstrip("%")
        if value != "auto":
            v = float(value)
            value = f"{v / 100 if v > 4 else v:g}"
    elif key == "mode" and value not in ("floating", "tiled"):
        raise ValueError("mode is floating or tiled")
    elif key == "taskbar" and value not in ("top", "bottom"):
        raise ValueError("taskbar is top or bottom")
    elif key == "taskbar_stats" and value not in ("auto", "shown", "tab"):
        raise ValueError("taskbar stats is auto, shown or tab")
    elif key == "taskbar_size" and value not in BAR_SIZES:
        raise ValueError("taskbar size is small, normal or large")
    elif key == "desktop_engine" and value not in ("dantevera", "pcmanfm"):
        raise ValueError("desktop is dantevera or pcmanfm")
    old_mode = s["mode"]
    s[key] = value
    save(s, only=key)
    apply(s)
    if key == "mode" and value == "tiled" and old_mode == "floating":
        tile_existing()
    if key == "desktop_engine" and s["icons"] and _sock(".socket.sock"):
        subprocess.Popen(["dantevera-desktop", "restart"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return s


def current_scales():
    """What each monitor is using now, for Setup to show (e.g. 'auto picked 175%')."""
    return [{"name": m["name"], "scale": m.get("scale", 1), "width": m["width"], "height": m["height"]}
            for m in hypr_json("monitors") or []]
