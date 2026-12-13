"""Games: your library (every game from Steam, Heroic, Lutris, Windows programs you added…),
recently played, the game launchers (one click to get one you don't have), and game tools.
DV_FAKE=1 shows demo games (for testing in a browser)."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import desk, desktopapps, wineapps

HOME = Path.home()
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "dantevera"
RECENT = STATE / "games-recent.json"
KNOWN_EXE = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "dantevera" / "windows-programs"

# key, name, what it's for, Flathub id, .desktop ids it installs as
LAUNCHERS = [
    ("steam", "Steam", "Your Steam games, with Proton for Windows ones", "com.valvesoftware.Steam",
     ["com.valvesoftware.Steam.desktop", "steam.desktop"]),
    ("heroic", "Heroic", "Epic, GOG and Amazon games", "com.heroicgameslauncher.hgl", ["com.heroicgameslauncher.hgl.desktop"]),
    ("minecraft", "Minecraft Bedrock", "Bedrock Edition, with your Google Play copy",
     "io.mrarm.mcpelauncher", ["io.mrarm.mcpelauncher.desktop"]),
    ("roblox", "Roblox (Sober)", "Roblox for Linux, through its Android version", "org.vinegarhq.Sober", ["org.vinegarhq.Sober.desktop"]),
    ("lutris", "Lutris", "Every other launcher, in one place", "net.lutris.Lutris", ["net.lutris.Lutris.desktop"]),
    ("bottles", "Bottles", "Windows programs that need extra setup", "com.usebottles.bottles", ["com.usebottles.bottles.desktop"]),
    ("protonplus", "ProtonPlus", "Newer Proton for games that need it", "com.vysp3r.ProtonPlus", ["com.vysp3r.ProtonPlus.desktop"]),
]
# Game-category apps that aren't games (the launchers above, tools, this app)
NOT_GAMES = {"dantevera-games.desktop", "dantevera-windows-run.desktop", "dantevera-windows-options.desktop",
             "org.freedesktop.Piper.desktop", "org.openrgb.OpenRGB.desktop", "winetricks.desktop", "wine.desktop",
             "steam-installer.desktop", "com.valvesoftware.SteamLink.desktop", "net.davidotek.pupgui2.desktop"}
for _l in LAUNCHERS:
    NOT_GAMES.update(_l[4])

FAKE_GAMES = [("steam_app_1.desktop", "Portal 2", "Steam"), ("rocketleague.desktop", "Rocket League", "Heroic"),
              ("windows-1a2b3c4d.desktop", "Knuckles Week at Sonic's", "Windows program"),
              ("windows-9f8e7d6c.desktop", "Riddle School", "Windows program"), ("org.supertuxproject.SuperTux.desktop", "SuperTux", "Jump and run"),
              ("net.veloren.airshipper.desktop", "Veloren", "Voxel RPG"), ("org.openttd.OpenTTD.desktop", "OpenTTD", "Transport tycoon")]


def _source(app):
    """Where a game comes from, from how its shortcut starts it."""
    p = app.get("path", "")
    try:
        text = Path(p).read_text(errors="replace")
    except OSError:
        text = ""
    if "steam://" in text:
        return "Steam"
    if "heroic://" in text:
        return "Heroic"
    if "lutris:" in text:
        return "Lutris"
    if "dantevera-windows-run" in text or wineapps.kind(app):
        return "Windows program"
    if "bottles" in text:
        return "Bottles"
    return app.get("comment") or "Game"


class GamesBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None
        self.installing = set()
        self.fake_have = {"steam", "heroic"}
        self.fake_recent = {"rocketleague.desktop": time.time() - 3600, "windows-1a2b3c4d.desktop": time.time() - 86400}

    # ------------------------------------------------------------------ library
    def _recent(self):
        if self.fake:
            return self.fake_recent
        try:
            return json.loads(RECENT.read_text())
        except (OSError, ValueError):
            return {}

    def _played(self, app_id):
        if self.fake:
            self.fake_recent[app_id] = time.time()
            return
        r = self._recent()
        r[app_id] = time.time()
        STATE.mkdir(parents=True, exist_ok=True)
        RECENT.write_text(json.dumps(dict(sorted(r.items(), key=lambda kv: -kv[1])[:30])))

    def _flatpaks(self):
        if not shutil.which("flatpak"):
            return set()
        r = subprocess.run(["flatpak", "list", "--app", "--columns=application"], capture_output=True, text=True, timeout=20)
        return set(r.stdout.split())

    def _have(self, flat=None):
        if self.fake:
            return set(self.fake_have)
        flat = self._flatpaks() if flat is None else flat
        have = {k for k, _n, _d, ref, _ids in LAUNCHERS if ref in flat}
        if shutil.which("steam"):
            have.add("steam")
        return have

    def rpc_state(self):
        recent = self._recent()
        if self.fake:
            games = [{"id": i, "name": n, "source": s, "icon": None} for i, n, s in FAKE_GAMES]
        else:
            games = [{"id": a["id"], "name": a["name"], "source": _source(a), "icon": desktopapps.icon_data_uri(a["icon"])}
                     for a in desktopapps.apps()
                     if ("Game" in a["categories"].split(";") or wineapps.kind(a) == "installed") and a["id"] not in NOT_GAMES
                     and not a["name"].lower().startswith(("uninstall", "readme", "manual"))]
        for g in games:
            g["played"] = recent.get(g["id"], 0)
        flat = set() if self.fake else self._flatpaks()
        have = self._have(flat)
        launchers = [{"key": k, "name": n, "desc": d, "installed": k in have, "installing": k in self.installing,
                      "icon": None if self.fake else desktopapps.icon_data_uri(r if r in flat or k != "steam" else "steam")}
                     for k, n, d, r, _i in LAUNCHERS]
        return {"games": games, "launchers": launchers, "power": self._power()}

    def rpc_play(self, id):
        if not self.fake:
            desktopapps.launch(id)
        self._played(id)
        return {"ok": True}

    def rpc_pins(self):
        return {"start": [], "taskbar": []} if self.fake else desktopapps.pins()

    def rpc_pin(self, id, where, on):
        if self.fake:
            return {"ok": True}
        p = desktopapps.pins()
        lst = p[where]
        if on and id not in lst:
            lst.append(id)
        if not on and id in lst:
            lst.remove(id)
        desktopapps.save_pins(p)
        if where == "taskbar":
            desk.apply()
        return p

    def rpc_forget(self, id):
        """Remove a Windows program shortcut you added from here (the program itself stays)."""
        if not re.fullmatch(r"windows-[0-9a-f]{8}\.desktop", id):
            raise ValueError("Only Windows programs you added can be removed here")
        if not self.fake:
            p = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "applications" / id
            p.unlink(missing_ok=True)
        return {"ok": True}

    # ------------------------------------------------------------------ launchers
    def rpc_launcher(self, key):
        """Open a launcher, or get it if you don't have it yet (Installing window, no terminal)."""
        lau = next((x for x in LAUNCHERS if x[0] == key), None)
        if not lau:
            raise ValueError("Unknown launcher")
        _k, name, _d, ref, ids = lau
        if key in self._have():
            if not self.fake:
                if key == "steam" and ref not in self._flatpaks():
                    cmd = ["gamemoderun", "steam"] if shutil.which("gamemoderun") else ["steam"]
                    subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    subprocess.Popen(["flatpak", "run", ref], start_new_session=True,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"opened": True}
        if key in self.installing:
            return {"installing": True}
        self.installing.add(key)
        threading.Thread(target=self._get, args=(key, ref), daemon=True).start()
        return {"installing": True}

    def _get(self, key, ref):
        try:
            if self.fake:
                time.sleep(2)
                self.fake_have.add(key)
            else:
                subprocess.run(["dantevera-task", "flatpak", ref])
        finally:
            self.installing.discard(key)
            self.emit("changed", {"key": key, "installed": key in self._have()})

    # ------------------------------------------------------------------ Windows programs
    def rpc_exes(self):
        """Windows programs you've run before, then any .exe in Downloads, Desktop or Games."""
        if self.fake:
            return [{"path": "/home/demo/Downloads/riddle-school.exe", "name": "riddle-school.exe", "known": True},
                    {"path": "/home/demo/Downloads/setup.exe", "name": "setup.exe", "known": False}]
        out, seen = [], set()
        try:
            for line in KNOWN_EXE.read_text().splitlines():
                if line and os.path.isfile(line) and line not in seen:
                    seen.add(line)
                    out.append({"path": line, "name": os.path.basename(line), "known": True})
        except OSError:
            pass
        for d in ("Downloads", "Desktop", "Games"):
            base = HOME / d
            if not base.is_dir():
                continue
            for root, dirs, files in os.walk(base):
                if root.count(os.sep) - str(base).count(os.sep) >= 3:
                    dirs[:] = []
                dirs[:] = [x for x in dirs if not x.startswith(".")]
                for f in files:
                    if f.lower().endswith((".exe", ".msi")):
                        p = os.path.join(root, f)
                        if p not in seen:
                            seen.add(p)
                            out.append({"path": p, "name": f, "known": False})
        return out[:60]

    def rpc_run_exe(self, path, ask=False):
        if not path.lower().endswith((".exe", ".msi")) or (not self.fake and not os.path.isfile(path)):
            raise ValueError("That isn't a Windows program")
        if not self.fake:
            cmd = ["dantevera-windows-run"] + (["--ask"] if ask else []) + [path]
            subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}

    # ------------------------------------------------------------------ tools
    def rpc_will_it_run(self, q):
        from urllib.parse import quote
        q = q.strip()
        if not q:
            raise ValueError("Type a game's name")
        if not self.fake:
            subprocess.Popen(["firefox-esr", "https://www.protondb.com/search?q=" + quote(q),
                              "https://areweanticheatyet.com/?search=" + quote(q)],
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}

    def _power(self):
        if self.fake:
            return {"mode": getattr(self, "_fake_power", "balanced"), "modes": ["power-saver", "balanced", "performance"]}
        if not shutil.which("powerprofilesctl"):
            return None
        try:
            cur = subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True, timeout=5).stdout.strip()
            lst = subprocess.run(["powerprofilesctl", "list"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        return {"mode": cur, "modes": re.findall(r"^\s*\*?\s*([\w-]+):$", lst, re.M)}

    def rpc_power(self, mode):
        if mode not in ("power-saver", "balanced", "performance"):
            raise ValueError("Unknown power mode")
        if self.fake:
            self._fake_power = mode
        else:
            r = subprocess.run(["powerprofilesctl", "set", mode], capture_output=True, text=True, timeout=10)
            if r.returncode:
                raise RuntimeError(r.stderr.strip() or "This computer doesn't have that mode")
        return self._power()

    def rpc_tool(self, name):
        cmds = {"winecfg": ["winecfg"], "winetricks": ["winetricks", "--gui"], "store": ["dantevera-get-apps"],
                "controllers": ["dantevera-settings", "bluetooth"]}
        if name not in cmds:
            raise ValueError("Unknown tool")
        if not self.fake:
            if not shutil.which(cmds[name][0]):
                raise RuntimeError(f"{cmds[name][0]} isn't installed")
            subprocess.Popen(cmds[name], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}
