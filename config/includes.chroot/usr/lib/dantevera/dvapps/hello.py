"""The welcome on first login, one step at a time like a new Windows PC:
hello → Wi-Fi → make it yours → PIN → stay safe → apps → done.
It reuses the Settings, Setup and Get apps back ends, so every choice here is the same as there."""
import os
from pathlib import Path

from .getapps import GetAppsBackend
from .settings import SettingsBackend


class HelloBackend:
    def __init__(self):
        self.settings = SettingsBackend()
        self.apps = GetAppsBackend()
        self.fake = self.settings.fake
        self._emit = lambda *a: None

    @property
    def emit(self):
        return self._emit

    @emit.setter
    def emit(self, fn):  # pass events (install progress, changes) through to the page
        self._emit = fn
        self.settings.emit = fn
        self.apps.emit = fn

    def rpc_state(self):
        s = self.settings.sys
        st = self.settings.setup.rpc_state()
        d = s.desk_get()
        mons = s.monitors()
        return {
            "user": os.environ.get("USER", "you"), "live": st["live"],
            "wifi": s.wifi(), "wifi_problems": self._wifi_problems(), "themes": s.themes(), "theme": s.theme(), "wallpapers": s.wallpapers()[:6], "wallpaper": s.wallpaper(),
            "desk": {k: d[k] for k in ("scale", "mode", "taskbar")}, "scale_now": [round(m["scale"] * 100) for m in mons],
            "pin": s.has_pin(), "fingerprint_reader": st["fingerprint"] or self._has_reader(),
            "safety": {"snapshots": st["snapshots"], "firewall": st["firewall"], "auto_updates": st["auto_updates"]},
            "gpu": st["gpu"], "busy": st["busy"], "surface": st["surface"], "surface_kernel": st["surface_kernel"], "apps": self.apps.rpc_state(),
        }

    def _wifi_problems(self):
        from . import wifidoc
        return wifidoc.diagnose(fake=False)["problems"] if not self.fake else []

    def _has_reader(self):
        if self.fake:
            return True
        return any("fingerprint" in p.read_text(errors="ignore").lower()
                   for p in Path("/sys/bus/usb/devices").glob("*/product") if p.is_file())

    def rpc_set(self, id, value):
        self.settings.rpc_set(id, value)
        return {"ok": True}

    def rpc_act(self, action, arg=None, input=None):
        return self.settings.rpc_act(action, arg, input)

    def rpc_install(self, ids):
        return self.apps.rpc_install(ids)

    def rpc_open_installer(self):
        if not self.fake:
            from .dvsys import spawn
            spawn("dantevera-install")
        return {"ok": True}

    def rpc_finish(self):
        d = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "dantevera"
        d.mkdir(parents=True, exist_ok=True)
        for f in ("welcome-shown", "get-apps-shown"):
            (d / f).touch()
        return {"ok": True}
