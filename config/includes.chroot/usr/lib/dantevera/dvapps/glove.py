"""Glove Studio backend: live glove input, gesture mappings, and glove.toml read/write.

The glove bridge (dantevera-glove) reloads glove.toml as soon as it changes, so saving here
applies new mappings immediately.

DV_FAKE=1 runs a demo glove (no hardware needed) for testing the interface.
"""
import json
import os
import random
import re
import shutil
import subprocess
import threading
import time
import tomllib
from pathlib import Path

SYSTEM_CONFIG = Path("/etc/dantevera/glove.toml")
KEY_RE = re.compile(r"^[A-Z0-9_]{2,40}$")

# Ready-made actions shown in the action pickers. "" = custom command.
PRESETS = [
    {"label": "Play / pause", "command": "playerctl play-pause"},
    {"label": "Next track", "command": "playerctl next"},
    {"label": "Previous track", "command": "playerctl previous"},
    {"label": "Stop playback", "command": "playerctl stop"},
    {"label": "Volume up", "command": "wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+"},
    {"label": "Volume down", "command": "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-"},
    {"label": "Mute", "command": "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle"},
    {"label": "Ask Vera", "command": "dantevera-vera"},
    {"label": "DanteVera menu", "command": "dantevera-menu"},
    {"label": "Lab actions", "command": "dantevera-menu lab"},
    {"label": "Search apps", "command": "fuzzel"},
    {"label": "Terminal", "command": "dantevera-terminal"},
    {"label": "Files", "command": "thunar"},
    {"label": "Browser", "command": "firefox-esr"},
    {"label": "Screenshot an area", "command": "dantevera-capture region"},
    {"label": "Lock screen", "command": "loginctl lock-session"},
    {"label": "Next workspace", "command": "hyprctl dispatch workspace e+1"},
    {"label": "Previous workspace", "command": "hyprctl dispatch workspace e-1"},
    {"label": "Close window", "command": "hyprctl dispatch killactive"},
    {"label": "Fullscreen", "command": "hyprctl dispatch fullscreen"},
    {"label": "Do nothing", "command": ""},
]


def user_config():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "dantevera" / "glove.toml"


def toml_string(s):
    # JSON string escaping is valid TOML basic-string escaping.
    return json.dumps(str(s), ensure_ascii=False)


def load(path):
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    tap = {k.upper(): str(v) for k, v in raw.get("tap", {}).items()}
    hold = {k.upper(): str(v) for k, v in raw.get("hold", {}).items()}
    names = {k.upper(): str(v) for k, v in raw.get("names", {}).items()}
    disabled_tap = {k.upper(): str(v) for k, v in raw.get("disabled_tap", {}).items()}
    disabled_hold = {k.upper(): str(v) for k, v in raw.get("disabled_hold", {}).items()}
    order = [str(k).upper() for k in raw.get("order", [])]
    keys = list(dict.fromkeys(order + list(names) + list(tap) + list(hold) + list(disabled_tap) + list(disabled_hold)))
    mappings = []
    for k in keys:
        enabled = (k in tap or k in hold) or not (k in disabled_tap or k in disabled_hold)
        mappings.append({
            "key": k,
            "name": names.get(k, ""),
            "tap": tap.get(k, disabled_tap.get(k, "")),
            "hold": hold.get(k, disabled_hold.get(k, "")),
            "enabled": enabled,
        })
    return {
        "device": str(raw.get("device", "Glove")),
        "hold_ms": int(raw.get("hold_ms", 600)),
        "grab": bool(raw.get("grab", False)),
        "mappings": mappings,
    }


def dump(cfg):
    """Turn the Studio's config back into glove.toml. Disabled mappings are kept, but in
    [disabled_tap]/[disabled_hold], which the bridge doesn't read."""
    lines = [
        "# DanteVera glove settings, written by Glove Studio (Super+G).",
        "# You can also edit this file by hand; the glove bridge reloads it automatically.",
        "",
        f"device = {toml_string(cfg.get('device') or 'Glove')}",
        f"hold_ms = {int(cfg.get('hold_ms') or 600)}",
        f"grab = {'true' if cfg.get('grab') else 'false'}",
        "order = [" + ", ".join(toml_string(str(m.get("key", "")).upper()) for m in cfg.get("mappings", [])) + "]",
        "",
    ]
    names, tap, hold, dtap, dhold = [], [], [], [], []
    for m in cfg.get("mappings", []):
        key = str(m.get("key", "")).upper()
        if not KEY_RE.match(key):
            raise ValueError(f"'{key}' isn't a valid key name")
        if m.get("name"):
            names.append(f"{key} = {toml_string(m['name'])}")
        t, h = (m.get("tap") or "").strip(), (m.get("hold") or "").strip()
        if m.get("enabled", True):
            if t:
                tap.append(f"{key} = {toml_string(t)}")
            if h:
                hold.append(f"{key} = {toml_string(h)}")
        else:
            if t:
                dtap.append(f"{key} = {toml_string(t)}")
            if h:
                dhold.append(f"{key} = {toml_string(h)}")
    for title, rows in (("names", names), ("tap", tap), ("hold", hold), ("disabled_tap", dtap), ("disabled_hold", dhold)):
        lines += [f"[{title}]", *rows, ""]
    text = "\n".join(lines)
    tomllib.loads(text)  # never write a file the bridge can't read
    return text


class GloveBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.path = user_config()
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if SYSTEM_CONFIG.exists():
                shutil.copyfile(SYSTEM_CONFIG, self.path)
            else:
                self.path.write_text(dump({"device": "Glove", "hold_ms": 600, "mappings": []}))
        self.connected = None
        self.recording = False
        self.down = {}
        self.emit = lambda *a: None
        threading.Thread(target=self._fake_loop if self.fake else self._input_loop, daemon=True).start()

    # ---- calls from the page ------------------------------------------------
    def rpc_state(self):
        return {"config": load(self.path), "connected": self.connected, "presets": PRESETS,
                "path": str(self.path), "devices": self.rpc_devices()}

    def rpc_devices(self):
        if self.fake:
            return ["DanteVera Glove (demo)", "AT Translated Set 2 keyboard", "Logitech USB Receiver"]
        try:
            import evdev
        except ImportError:
            return []
        names = []
        for p in evdev.list_devices():
            try:
                d = evdev.InputDevice(p)
                names.append(d.name)
                d.close()
            except OSError:
                pass
        return sorted(set(names))

    def rpc_save(self, config):
        text = dump(config)
        tmp = self.path.with_suffix(".toml.tmp")
        tmp.write_text(text)
        os.replace(tmp, self.path)
        return {"saved": True}

    def rpc_record(self, on=True):
        self.recording = bool(on)
        return {"recording": self.recording}

    def rpc_test(self, command):
        if command and command.strip():
            subprocess.Popen(command, shell=True, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ran": command}
        return {"ran": None}

    # ---- live input -----------------------------------------------------------
    def _set_connected(self, name):
        if name != self.connected:
            self.connected = name
            self.emit("status", {"connected": name})

    def _key_event(self, key, value):
        now = time.monotonic()
        if value == 1:
            self.down[key] = now
            self.emit("input", {"key": key, "action": "down"})
            if self.recording:
                self.recording = False
                self.emit("recorded", {"key": key})
        elif value == 0:
            held = int((now - self.down.pop(key, now)) * 1000)
            self.emit("input", {"key": key, "action": "up", "held_ms": held})

    def _input_loop(self):
        try:
            import select
            import evdev
            from evdev import ecodes
        except ImportError:
            self.emit("status", {"connected": None, "error": "python3-evdev is missing"})
            return
        dev = None
        while True:
            try:
                match = load(self.path)["device"].lower()
            except Exception:
                match = "glove"
            if dev is None:
                for p in evdev.list_devices():
                    try:
                        d = evdev.InputDevice(p)
                    except OSError:
                        continue
                    if match in d.name.lower() and ecodes.EV_KEY in d.capabilities():
                        dev = d
                        break
                    d.close()
                self._set_connected(dev.name if dev else None)
                if dev is None:
                    time.sleep(2)
                    continue
            try:
                r, _, _ = select.select([dev.fd], [], [], 1.0)
                if r:
                    for ev in dev.read():
                        if ev.type == ecodes.EV_KEY and ev.value in (0, 1):
                            name = ecodes.KEY.get(ev.code) or ecodes.BTN.get(ev.code) or f"KEY_{ev.code}"
                            self._key_event(name[0] if isinstance(name, list) else name, ev.value)
            except OSError:
                try:
                    dev.close()
                except OSError:
                    pass
                dev = None
                self._set_connected(None)

    def _fake_loop(self):
        time.sleep(1)
        self._set_connected("DanteVera Glove (demo)")
        keys = ["KEY_F13", "KEY_F14", "KEY_F15", "KEY_F16", "KEY_F17"]
        while True:
            time.sleep(random.uniform(2.5, 4.5))
            k = random.choice(keys)
            self._key_event(k, 1)
            time.sleep(random.choice([0.15, 0.2, 0.8]))
            self._key_event(k, 0)
