"""Installed apps (from .desktop files), their icon files, and the user's pins.
Shared by the Start menu and the taskbar."""
import base64
import json
import os
from pathlib import Path

HOME = Path.home()
CFG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
PINS = CFG / "dantevera" / "pinned.json"
DEFAULT_PINS = {
    "start": ["dantevera-vera.desktop", "firefox-esr.desktop", "thunar.desktop", "dantevera-glove-studio.desktop",
              "dantevera-flash-station.desktop", "dantevera-games.desktop", "dantevera-terminal.desktop", "dantevera-settings.desktop"],
    "taskbar": ["thunar.desktop", "firefox-esr.desktop", "dantevera-vera.desktop", "dantevera-games.desktop"],
}
APP_DIRS = [Path("/usr/share/applications"), Path("/usr/local/share/applications"),
            Path("/var/lib/flatpak/exports/share/applications"), DATA / "flatpak/exports/share/applications",
            DATA / "applications"]
# Shown elsewhere: the Store replaces GNOME Software (its Details button still opens it),
# and DanteVera has its own installer launcher.
HIDDEN = {"org.gnome.Software.desktop", "install-debian.desktop", "calamares.desktop",
          # other desktops' settings apps (pulled in with an extra desktop): DanteVera's Settings is the one
          "org.gnome.Settings.desktop", "gnome-control-center.desktop", "xfce-settings-manager.desktop",
          "lxqt-config.desktop", "systemsettings.desktop", "kdesystemsettings.desktop", "mate-control-center.desktop",
          "cinnamon-settings.desktop", "lxde-control-center.desktop"}
ICON_THEMES = ["Papirus-Dark", "Papirus", "hicolor", "Adwaita"]
ICON_ROOTS = [Path("/usr/share/icons"), DATA / "icons", Path("/var/lib/flatpak/exports/share/icons"),
              DATA / "flatpak/exports/share/icons"]
ICON_SIZES = ["scalable", "64x64", "48x48", "128x128", "256x256", "32x32", "512x512"]
_icon_cache = {}


def _parse(path):
    """Read the [Desktop Entry] group of a .desktop file."""
    entry, group = {}, None
    try:
        for line in path.read_text(errors="replace").splitlines():
            line = line.strip()
            if line.startswith("["):
                group = line
                continue
            if group == "[Desktop Entry]" and "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                entry.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return entry


def apps():
    """All visible apps, newest location wins, sorted by name."""
    found = {}
    desktops = set(filter(None, os.environ.get("XDG_CURRENT_DESKTOP", "Hyprland").split(":")))
    for d in APP_DIRS:
        if not d.is_dir():
            continue
        # Subfolders too (Wine puts programs it installs in applications/wine/Programs/…);
        # their id is the path with / turned into -, as the desktop menu standard says.
        for f in sorted(d.rglob("*.desktop")):
            app_id = str(f.relative_to(d)).replace("/", "-")
            e = _parse(f)
            if e.get("Type") != "Application" or e.get("NoDisplay") == "true" or e.get("Hidden") == "true" or app_id in HIDDEN:
                continue
            only = set(filter(None, e.get("OnlyShowIn", "").split(";")))
            never = set(filter(None, e.get("NotShowIn", "").split(";")))
            if (only and not only & desktops) or (never & desktops):
                continue
            found[app_id] = {"id": app_id, "path": str(f), "name": e.get("Name", f.stem),
                             "generic": e.get("GenericName", ""), "comment": e.get("Comment", ""),
                             "keywords": e.get("Keywords", ""), "icon": e.get("Icon", ""),
                             "categories": e.get("Categories", "")}
    return sorted(found.values(), key=lambda a: a["name"].lower())


def icon_path(name):
    """Find the file for an icon name (or return it if it's already a path)."""
    if not name:
        return None
    if name in _icon_cache:
        return _icon_cache[name]
    result = None
    if name.startswith("/") and os.path.exists(name):
        result = name
    else:
        for root in ICON_ROOTS:
            for theme in ICON_THEMES:
                for size in ICON_SIZES:
                    for ext in ("svg", "png"):
                        p = root / theme / size / "apps" / f"{name}.{ext}"
                        if p.exists():
                            result = str(p)
                            break
                    if result:
                        break
                if result:
                    break
            if result:
                break
        if not result:
            for ext in ("svg", "png", "xpm"):
                p = Path("/usr/share/pixmaps") / f"{name}.{ext}"
                if p.exists():
                    result = str(p)
                    break
    _icon_cache[name] = result
    return result


def icon_data_uri(name):
    p = icon_path(name)
    if not p or p.endswith(".xpm"):
        return None
    try:
        data = Path(p).read_bytes()
    except OSError:
        return None
    mime = "image/svg+xml" if p.endswith(".svg") else "image/png"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def pins():
    try:
        p = json.loads(PINS.read_text())
        return {"start": list(p.get("start", [])), "taskbar": list(p.get("taskbar", []))}
    except (OSError, ValueError):
        return {k: list(v) for k, v in DEFAULT_PINS.items()}


def write_safely(path, text):
    """Replace a settings file in one step: a full disk or a power cut leaves the old one, not an empty one."""
    path = Path(os.path.realpath(path))         # a link (dotfiles kept elsewhere) stays a link
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.new")
    try:
        tmp.write_text(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def save_pins(p):
    PINS.parent.mkdir(parents=True, exist_ok=True)
    write_safely(PINS, json.dumps(p, indent=2))


def window_class(app_id):
    """The window class an app's windows will have (best guess), to match pinned icons with open windows."""
    stem = app_id[:-8] if app_id.endswith(".desktop") else app_id
    for d in APP_DIRS:
        p = d / app_id
        if p.exists():
            wm = _parse(p).get("StartupWMClass")
            if wm:
                return wm
            break
    if stem.startswith("dantevera-"):  # the DanteVera apps (dvapps.webapp): org.dantevera.<name without dashes>
        return "org.dantevera." + stem[len("dantevera-"):].replace("-", "")
    return stem


def _norm(s):
    import re
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def matches(app_id, window):
    """Does this open window belong to this app?"""
    want = _norm(window_class(app_id))
    for k in ("class", "initialClass"):
        got = _norm(window.get(k))
        if got and want and (got == want or got.endswith(want) or want.endswith(got)):
            return True
    return False


def launch_or_focus(app_id):
    """Like a pinned taskbar icon on Windows: open the app, or switch to it if it's open,
    or minimize it if it's the window you're using (clicking again cycles its windows)."""
    from . import desk
    clients = [c for c in desk.hypr_json("clients") or [] if matches(app_id, c)]
    if not clients:
        return launch(app_id)
    active = desk.hypr_json("activewindow") or {}
    clients.sort(key=lambda c: c.get("focusHistoryID", 99))
    if active.get("address") == clients[0]["address"]:
        if len(clients) == 1:
            desk.hypr(f"dispatch movetoworkspacesilent special:minimized,address:{clients[0]['address']}")
            return None
        target = clients[-1]  # several windows: go to the next one
    else:
        target = clients[0]
    if target["workspace"]["name"] == "special:minimized":
        mons = desk.hypr_json("monitors") or []
        ws = next((m["activeWorkspace"]["id"] for m in mons if m.get("focused")), 1)
        desk.hypr(f"dispatch movetoworkspace {ws},address:{target['address']}")
    desk.hypr(f"dispatch focuswindow address:{target['address']}")
    desk.hypr(f"dispatch alterzorder top,address:{target['address']}")
    return None


def app_path(app_id):
    """The .desktop file for an app id (also ids of files in subfolders, like Wine's)."""
    for d in reversed(APP_DIRS):
        p = d / app_id
        if p.exists():
            return p
    a = next((a for a in apps() if a["id"] == app_id), None)
    return Path(a["path"]) if a else None


def apps_stamp():
    """Changes when an app is installed or removed (also deep in subfolders, where Wine adds them)."""
    out = []
    for d in APP_DIRS:
        if not d.is_dir():
            out.append(0)
            continue
        m = d.stat().st_mtime
        if d == DATA / "applications":
            for root, _dirs, _files in os.walk(d):
                m = max(m, os.stat(root).st_mtime)
        out.append(int(m))
    return tuple(out)


def launch(app_id):
    """Start an app the way the desktop would (Gio handles Exec codes, terminals and Flatpaks)."""
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio
    p = app_path(app_id)
    info = Gio.DesktopAppInfo.new_from_filename(str(p)) if p else None
    if info is None:
        info = Gio.DesktopAppInfo.new(app_id)
    if info is None:
        raise RuntimeError(f"App not found: {app_id}")
    info.launch([], None)
