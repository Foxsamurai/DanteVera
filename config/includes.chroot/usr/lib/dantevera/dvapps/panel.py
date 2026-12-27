"""Quick settings (Super + N, or click Wi-Fi / volume / battery on the taskbar), like Windows'.
Big toggles, volume and brightness sliders, what's playing, battery, and your notifications.
Also the power screen (lock, sleep, sign out, restart, shut down). DV_FAKE=1 pretends."""
import os
import re
import subprocess

from .dvsys import FakeSys, Sys, have, run, spawn

TOGGLES = ["wifi", "bt", "airplane", "nightlight", "dnd", "mic", "awake"]


def quick_state(key):
    if key == "dnd":
        return run(["swaync-client", "-D"])[1] == "true"
    return run(["dantevera-quick", f"{key}-state"])[1] == "true"


class PanelBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.sys = FakeSys() if self.fake else Sys()
        self.emit = lambda *a: None
        self.f = {"wifi": True, "bt": True, "airplane": False, "nightlight": False, "dnd": False, "mic": True, "awake": False,
                  "playing": True, "notifs": 3}

    def rpc_state(self):
        s = self.sys
        if self.fake:
            t = {k: self.f[k] for k in TOGGLES}
            wifi_name, bt_count = ("Home-5G" if t["wifi"] else None), (1 if t["bt"] else 0)
            media = {"title": "Lo-fi beats to wire glove firmware to", "artist": "Radio DanteVera", "playing": self.f["playing"]}
            notifs = self.f["notifs"]
        else:
            t = {k: quick_state(k) for k in TOGGLES}
            _, act = run(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"])
            wifi_name = next((l.split(":", 1)[1].replace("\\:", ":") for l in act.splitlines() if l.startswith("yes:")), None)
            if not wifi_name:
                _, dev = run(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "dev"])
                wired = next((l.split(":")[2] for l in dev.splitlines() if l.startswith("ethernet:connected")), None)
                wifi_name = ("Wired · " + wired) if wired else None
            _, info = run("bluetoothctl devices Connected")
            bt_count = len(info.splitlines()) if info else 0
            media = self._media()
            _, n = run(["swaync-client", "-c"])
            notifs = int(n) if n.isdigit() else 0
        a = s.audio()
        out = next((x["name"] for x in a["sinks"] if x["default"]), "Speakers")
        prof, _ = s.power_profile()
        run_dir = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        rotate = self.fake or os.path.exists(os.path.join(run_dir, "dantevera-rotate"))
        from . import desk
        rot_lock = not (self.f.get("rot", True) if self.fake else desk.load().get("auto_rotate", True))
        return {"toggles": t, "wifi_name": wifi_name, "rotate": rotate, "rotation_lock": rot_lock, "bt_count": bt_count, "volume": a["volume"], "muted": a["muted"],
                "output": out, "brightness": s.brightness(), "battery": s.battery(), "profile": prof, "media": media,
                "notifications": notifs, "user": os.environ.get("USER", "you")}

    def _media(self):
        if not have("playerctl"):
            return None
        code, out = run(["playerctl", "metadata", "--format", "{{status}}\t{{title}}\t{{artist}}"], timeout=3)
        if code or not out:
            return None
        status, title, artist = (out.split("\t") + ["", "", ""])[:3]
        return {"title": title or "Playing", "artist": artist, "playing": status == "Playing"} if title or artist else None

    def rpc_toggle(self, key, on):
        if key not in TOGGLES:
            raise ValueError("Unknown toggle")
        if self.fake:
            self.f[key] = bool(on)
            if key == "airplane":
                self.f["wifi"] = self.f["bt"] = not on
            return self.rpc_state()
        if key == "dnd":
            run(["swaync-client", "-dn" if on else "-df"])
        else:
            env = dict(os.environ, SWAYNC_TOGGLE_STATE="true" if on else "false")
            subprocess.run(["dantevera-quick", f"{key}-set"], env=env, capture_output=True, timeout=15)
        return self.rpc_state()

    # ------------------------------------------------------------ Wi-Fi list (the arrow on the Wi-Fi tile)
    def rpc_wifi(self):
        return self.sys.wifi()

    def rpc_wifi_connect(self, ssid, password=None, saved=False):
        if saved:
            self.sys.wifi_do("connect", ssid)
        else:
            self.sys.wifi_connect(ssid, password or None)
        return self.sys.wifi()

    def rpc_wifi_disconnect(self, ssid):
        self.sys.wifi_do("disconnect", ssid)
        return self.sys.wifi()

    def rpc_keyboard(self):
        if not self.fake:
            spawn("dantevera-osk", "toggle")
        return {"ok": True}

    def rpc_rotation_lock(self, on):
        if self.fake:
            self.f["rot"] = not on
        else:
            from . import desk
            desk.set_value("auto_rotate", not on)
        return self.rpc_state()

    def rpc_volume(self, pct):
        self.sys.set_volume(int(pct))
        if self.sys.audio()["muted"]:
            self.sys.set_mute(False)
        return {"ok": True}

    def rpc_mute(self, on):
        self.sys.set_mute(bool(on))
        return self.rpc_state()

    def rpc_brightness(self, pct):
        self.sys.set_brightness(int(pct))
        return {"ok": True}

    def rpc_profile(self, profile):
        self.sys.set_power_profile(profile)
        return self.rpc_state()

    def rpc_media(self, cmd):
        if cmd not in ("play-pause", "next", "previous"):
            raise ValueError("Unknown media command")
        if self.fake:
            if cmd == "play-pause":
                self.f["playing"] = not self.f["playing"]
        else:
            run(["playerctl", cmd])
        return self.rpc_state()

    def rpc_open(self, what):
        """Buttons that open something else; the panel closes itself afterwards."""
        cmds = {"settings": ["dantevera-settings"], "wifi": ["dantevera-settings", "wifi"], "bt": ["dantevera-settings", "bluetooth"],
                "sound": ["dantevera-settings", "sound"], "display": ["dantevera-settings", "display"], "power-settings": ["dantevera-settings", "power"],
                "notifications": ["swaync-client", "-op"], "power": ["dantevera-power"], "lock": ["dantevera-lock"],
                "screenshot": ["dantevera-capture", "region"]}
        if what not in cmds:
            raise ValueError("Unknown")
        if self.fake:
            if what == "notifications":
                self.f["notifs"] = 0
        else:
            spawn(*cmds[what])
        return {"ok": True}


def _read_windows():
    try:
        return open("/var/lib/dantevera/windows").read().strip()
    except OSError:
        return ""


class PowerBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None

    def rpc_info(self):
        user = os.environ.get("USER", "you")
        updates = 0
        if not self.fake:
            _, n = run(["cat", os.path.expanduser("~/.cache/dantevera/updates")])
            updates = int(n) if re.fullmatch(r"\d+", n or "") else 0
        windows = self.fake or bool(_read_windows())
        clover = os.path.exists("/var/lib/dantevera/clover")
        return {"user": user, "updates": updates if not self.fake else 2, "windows": windows, "clover": clover}

    def rpc_do(self, action):
        if action in ("windows", "clover"):  # restart straight into Windows / Clover, once (asks for your password)
            if not self.fake:
                from .setup import SetupBackend
                SetupBackend().rpc_action(action)
            return {"ok": True}
        cmds = {"lock": ["dantevera-lock"], "sleep": ["systemctl", "suspend"], "logout": ["hyprctl", "dispatch", "exit"],
                "restart": ["dantevera-restart", "restart"], "shutdown": ["dantevera-restart", "shutdown"],
                "update-restart": ["dantevera-terminal", "--title", "Update and restart", "-e", "bash", "-lc",
                                   "sudo apt-get update && sudo apt-get -y full-upgrade && systemctl reboot"]}
        if action not in cmds:
            raise ValueError("Unknown action")
        if not self.fake:
            if action in ("logout", "restart", "shutdown", "update-restart"):
                save_desktop()
            spawn(*cmds[action])
        return {"ok": True}


def save_desktop():
    """Remember where the desktop icons are before the session ends."""
    try:
        subprocess.run(["dantevera-desktop", "save"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
