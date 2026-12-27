"""The Start menu: every app A-Z, pinned tiles, search, places and power.
DV_FAKE=1 shows demo apps (for testing in a browser)."""
import os
import pwd
import subprocess
import threading
from pathlib import Path

from . import desk, desktopapps

HOME = Path.home()
FAKE_APPS = [
    ("dantevera-vera.desktop", "Vera", "AI assistant"), ("firefox-esr.desktop", "Firefox ESR", "Web browser"),
    ("thunar.desktop", "Files", "File manager"), ("dantevera-glove-studio.desktop", "Glove Studio", "Glove setup"),
    ("dantevera-flash-station.desktop", "Flash Station", "Flash boards"), ("dantevera-games.desktop", "Games", "Your games"),
    ("dantevera-terminal.desktop", "Terminal", "Command line"), ("dantevera-settings.desktop", "Settings", "Display, Wi-Fi, sound"), ("dantevera-setup.desktop", "DanteVera Setup", "Welcome and drivers"),
    ("org.gnome.Software.desktop", "App store", "Get software"), ("dantevera-get-apps.desktop", "Store", "Get apps"),
    ("org.inkscape.Inkscape.desktop", "Inkscape", "Vector drawing"), ("org.kde.kdeconnect.app.desktop", "KDE Connect", "Phone link"),
    ("openscad.desktop", "OpenSCAD", "3D CAD"), ("PrusaSlicer.desktop", "PrusaSlicer", "3D printing"),
    ("org.remmina.Remmina.desktop", "Remmina", "Remote desktop"), ("timeshift-gtk.desktop", "Timeshift", "Snapshots"),
    ("vlc.desktop", "VLC", "Media player"), ("com.obsproject.Studio.desktop", "OBS Studio", "Record and stream"),
]
PLACES = {"documents": "DOCUMENTS", "pictures": "PICTURES", "downloads": "DOWNLOAD"}


def xdg_dir(kind):
    try:
        out = subprocess.run(["xdg-user-dir", kind], capture_output=True, text=True, timeout=3).stdout.strip()
        if out:
            return out
    except Exception:
        pass
    return str(HOME / kind.capitalize())


class StartBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None
        self._apps = None
        self._stamp = None
        self._fake_pins = None
        # Get ready in the background, so the first key typed doesn't wait for this
        threading.Thread(target=self._warm_up, daemon=True).start()

    def _warm_up(self):
        try:
            from . import settings  # noqa: F401  (settings search)
            if not self.fake:
                self.rpc_apps()
        except Exception:  # noqa: BLE001  never stop the Start menu over this
            pass

    def _dirs_stamp(self):
        return desktopapps.apps_stamp()

    def rpc_apps(self, have=None):
        """All apps with icons, cached until an app is installed or removed. The page passes the
        stamp of the list it already has; when nothing changed only {"same": true} goes back, not
        every icon again (with many games that was megabytes on every open, and typing stalled)."""
        if self.fake:
            return {"stamp": "fake", "apps": [{"id": i, "name": n, "comment": c, "keywords": "", "generic": "", "icon": None}
                                              for i, n, c in FAKE_APPS]}
        stamp = self._dirs_stamp()
        if have is not None and self._apps is not None and str(stamp) == str(have) and stamp == self._stamp:
            return {"stamp": str(stamp), "same": True}
        if self._apps is None or stamp != self._stamp:
            self._stamp = stamp
            self._apps = [{"id": a["id"], "name": a["name"], "comment": a["comment"], "generic": a["generic"],
                           "keywords": a["keywords"], "icon": desktopapps.icon_data_uri(a["icon"])}
                          for a in desktopapps.apps()]
        return {"stamp": str(stamp), "apps": self._apps}

    def rpc_user(self):
        name = os.environ.get("USER") or pwd.getpwuid(os.getuid()).pw_name
        try:
            full = pwd.getpwnam(name).pw_gecos.split(",")[0]
        except KeyError:
            full = ""
        return {"name": full or name, "login": name}

    def rpc_pins(self):
        if self.fake:
            if self._fake_pins is None:
                self._fake_pins = {k: list(v) for k, v in desktopapps.DEFAULT_PINS.items()}
            return self._fake_pins
        return desktopapps.pins()

    def rpc_pin(self, id, where, on):
        p = self.rpc_pins()
        lst = p[where]
        if on and id not in lst:
            lst.append(id)
        if not on and id in lst:
            lst.remove(id)
        if not self.fake:
            desktopapps.save_pins(p)
            if where == "taskbar":
                desk.apply()
        return p

    def rpc_move_pin(self, id, to):
        p = self.rpc_pins()
        if id in p["start"]:
            p["start"].remove(id)
            p["start"].insert(max(0, min(int(to), len(p["start"]))), id)
            if not self.fake:
                desktopapps.save_pins(p)
        return p

    def rpc_settings(self, q):
        """Settings pages matching what you typed ("wifi", "brightness"…), like Windows' Start search."""
        q = q.lower().strip()
        if len(q) < 2:
            return []
        from .settings import KEYWORDS, NAV
        hits = []
        for c in NAV:
            for sid, name, icon, desc in [(c[0], c[1], c[2], c[3])] + list(c[4]):
                words = (name + " " + desc + " " + KEYWORDS.get(sid, "")).lower()
                if q in words or q.replace("-", "") in words.replace("-", ""):  # "wifi" finds "Wi-Fi"
                    hits.append({"page": sid, "name": name, "desc": desc, "icon": icon, "rank": 0 if name.lower().startswith(q) else 1})
        return sorted(hits, key=lambda h: h["rank"])[:4]

    def rpc_web(self, q):
        """Search Google in the web browser."""
        from urllib.parse import quote_plus
        q = q.strip()[:500]
        if q and not self.fake:
            subprocess.Popen(["xdg-open", "https://www.google.com/search?q=" + quote_plus(q)], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}

    def rpc_ask_vera(self, q):
        from .askvera import ask
        ask(q)
        return {"ok": True}

    def rpc_open_settings(self, page):
        if not page.isalpha():
            raise ValueError("Bad page")
        return self._run("dantevera-settings", page)

    def rpc_add_desktop(self, id):
        """Right-click an app → Add to desktop: a shortcut icon on the desktop, like Windows."""
        if self.fake:
            return {"ok": True}
        a = next((a for a in desktopapps.apps() if a["id"] == id), None)
        if not a or "/" in id:
            raise ValueError("Unknown app")
        import shutil
        desk_dir = Path(xdg_dir("DESKTOP"))
        desk_dir.mkdir(parents=True, exist_ok=True)
        dest = desk_dir / id
        shutil.copyfile(a["path"], dest)
        dest.chmod(0o755)  # desktop icons only start trusted, executable launchers
        subprocess.run(["gio", "set", str(dest), "metadata::trust", "true"], capture_output=True, timeout=5)
        return {"ok": True}

    def rpc_launch(self, id):
        if not self.fake:
            desktopapps.launch(id)
        return {"ok": True}

    def _run(self, *cmd):
        if not self.fake:
            subprocess.Popen(list(cmd), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}

    def rpc_open(self, place):
        if place == "setup":
            return self._run("dantevera-settings")
        if place == "home":
            return self._run("thunar", str(HOME))
        return self._run("thunar", xdg_dir(PLACES.get(place, "DOCUMENTS")))

    def rpc_power(self, action):
        cmds = {"lock": ["dantevera-lock"], "logout": ["hyprctl", "dispatch", "exit"], "sleep": ["systemctl", "suspend"],
                "restart": ["dantevera-restart", "restart"], "shutdown": ["dantevera-restart", "shutdown"]}
        if action not in cmds:
            raise RuntimeError("Unknown power action")
        if action in ("logout", "restart", "shutdown"):
            save_desktop()
        return self._run(*cmds[action])


def save_desktop():
    """Remember where the desktop icons are before the session ends."""
    try:
        subprocess.run(["dantevera-desktop", "save"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
