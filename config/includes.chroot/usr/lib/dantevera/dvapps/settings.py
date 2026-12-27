"""DanteVera Settings: every setting in one place, laid out like Windows Settings.

The page asks for a page by id; this returns it as data (groups of rows, each with a control),
and the page draws it. Changing a control calls set(id, value); buttons call act(action, arg).
DV_FAKE=1 shows a pretend Surface tablet, for trying it in a browser."""
import os
import threading

from . import bluetooth, desktopapps, screens
from .dvsys import KB_LAYOUTS, FakeSys, Sys, have, spawn
from .setup import SetupBackend

NAV = [
    ("system", "System", "settings", "Display, sound, notifications, power, storage", [
        ("display", "Display", "desktop", "Size, resolution, brightness, night light"),
        ("sound", "Sound", "volume", "Speakers, headphones, microphone"),
        ("notifications", "Notifications", "bell", "Do not disturb"),
        ("power", "Power & battery", "power", "Battery, power mode, screen and sleep"),
        ("storage", "Storage", "files", "How much space is used"),
        ("backup", "Backup", "snapshot", "Copies of your files on another drive or online"),
        ("hardware", "Drivers & hardware", "flash", "Graphics driver, kernel, Windows"),
        ("about", "About", "settings", "Device name, specs, DanteVera version"),
    ]),
    ("devices", "Bluetooth & devices", "bluetooth", "Bluetooth, mouse, touchpad, printers, phone", [
        ("bluetooth", "Bluetooth", "bluetooth", "Headphones, controllers, keyboards, phones"),
        ("mouse", "Mouse & touchpad", "awake", "Speed, scrolling, tapping"),
        ("printers", "Printers & scanners", "print", "Add a printer or scanner"),
        ("phone", "Phone", "phone", "Notifications and files from your phone"),
        ("glove", "Glove", "glove", "Pair and map your glove"),
    ]),
    ("network", "Network & internet", "wifi", "Wi-Fi, airplane mode, Tailscale", [
        ("wifi", "Wi-Fi", "wifi", "Connect to a network"),
        ("remote", "Tailscale & Remote Help", "phone", "Reach this PC from your other devices"),
    ]),
    ("personalization", "Personalization", "look", "Background, colors, taskbar, Start, windows", [
        ("background", "Background", "look", "Wallpaper"),
        ("colors", "Colors", "night", "Accent color"),
        ("taskbar", "Taskbar & Start", "desktop", "Position, pinned apps, Start key"),
        ("windows", "Windows", "terminal", "Floating or tiled, title bars, desktop icons"),
    ]),
    ("apps", "Apps", "update", "Store, installed apps, default apps", [
        ("installed", "Installed apps", "update", "Open or uninstall apps"),
        ("defaults", "Default apps", "files", "Which app opens links, photos, videos"),
    ]),
    ("accounts", "Accounts", "vera", "Your info, password, fingerprint", []),
    ("time", "Time & language", "night", "Time zone, clock, keyboard layout", []),
    ("gaming", "Gaming", "games", "Games, Steam, game tweaks", []),
    ("accessibility", "Accessibility", "awake", "Text size, cursor, motion", []),
    ("privacy", "Privacy & security", "snapshot", "Firewall, snapshots, screen lock", []),
    ("update", "Update", "restart", "DanteVera and app updates", []),
]
KEYWORDS = {
    "display": "screen scale zoom bigger smaller resolution refresh hz brightness night light rotate rotation auto-rotate orientation monitor tablet",
    "sound": "volume speakers headphones microphone mic audio mute output input",
    "notifications": "do not disturb dnd quiet",
    "power": "battery sleep screen off power mode performance saver",
    "storage": "disk space free clean up",
    "backup": "backup back up restore copy files history external drive cloud google drive",
    "hardware": "nvidia driver graphics gpu kernel windows dual boot",
    "about": "name hostname specs version processor memory ram",
    "bluetooth": "pair headphones controller pen mouse",
    "mouse": "touchpad pointer speed scroll tap cursor",
    "printers": "print scanner scan",
    "wifi": "wireless internet network password",
    "remote": "tailscale vnc rdp remote ssh remote help remote desktop screen share",
    "background": "wallpaper picture",
    "colors": "accent theme color red amber ice",
    "taskbar": "start pin bar top bottom super key search box google size small big large bigger smaller",
    "windows": "floating tiled title bars desktop icons snap classic desktop style",
    "installed": "uninstall remove apps programs",
    "defaults": "default browser open with",
    "accounts": "password fingerprint user",
    "time": "clock date time zone keyboard layout language voice typing",
    "gaming": "steam games controller",
    "accessibility": "text size bigger cursor motion animations vision",
    "privacy": "firewall snapshots lock security vera",
    "update": "updates upgrade version new",
}
PARENT = {sub[0]: cat[0] for cat in NAV for sub in cat[4]}
TITLES = {**{c[0]: c[1] for c in NAV}, **{s[0]: s[1] for c in NAV for s in c[4]}}
MINUTES = [["1 minute", 1], ["2 minutes", 2], ["5 minutes", 5], ["10 minutes", 10], ["15 minutes", 15],
           ["30 minutes", 30], ["1 hour", 60], ["Never", 0]]


# Small builders for the page data
def row(name, desc=None, control=None, status=None, icon=None):
    return {"name": name, "desc": desc, "control": control, "status": status, "icon": icon}


def switch(id, value):
    return {"type": "switch", "id": id, "value": bool(value)}


def segment(id, value, options):
    return {"type": "segment", "id": id, "value": value, "options": options}


def select(id, value, options, confirm=False):
    return {"type": "select", "id": id, "value": value, "options": options, "confirm": confirm}


def slider(id, value, lo=0, hi=100, step=1, unit="%"):
    return {"type": "slider", "id": id, "value": value, "min": lo, "max": hi, "step": step, "unit": unit}


def buttons(*items):
    """items: (label, action, arg, primary?, prompt?)"""
    return {"type": "buttons", "buttons": [dict(zip(("label", "action", "arg", "primary", "prompt"), b)) for b in items]}


def ok(text):
    return {"text": text, "cls": "ok"}


def warn(text):
    return {"text": text, "cls": "warn"}


def info(text):
    return {"text": text, "cls": ""}


def gb(n):
    return f"{n / 1e9:.0f} GB" if n >= 10e9 else f"{n / 1e9:.1f} GB"


class SettingsBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.sys = FakeSys() if self.fake else Sys()
        self.setup = SetupBackend()
        self.setup.emit = lambda *a: self.emit("changed", {})
        self.emit = lambda *a: None
        self.bluetooth = None  # made when its page opens
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ navigation
    def rpc_nav(self):
        about = self.sys.about()
        return {"categories": [{"id": c[0], "name": c[1], "icon": c[2], "desc": c[3],
                                "subs": [{"id": s[0], "name": s[1], "icon": s[2], "desc": s[3]} for s in c[4]]} for c in NAV],
                "device": about["device"] or "This computer", "hostname": about["hostname"],
                "user": os.environ.get("USER", "you")}

    def rpc_page(self, id):
        fn = getattr(self, "_p_" + id, None)
        if fn is None:
            raise ValueError("No such page")
        cat = PARENT.get(id)
        crumbs = [[TITLES[cat], cat], [TITLES[id], id]] if cat else [[TITLES[id], id]]
        if any(c[0] == id and c[4] for c in NAV):  # a category with sub-pages: show them as big rows
            c = next(c for c in NAV if c[0] == id)
            groups = [{"rows": [dict(row(s[1], s[3], {"type": "open", "page": s[0]}), icon=s[2]) for s in c[4]]}]
            extra = fn()
            return {"id": id, "crumbs": crumbs, "groups": (extra or []) + groups}
        return {"id": id, "crumbs": crumbs, "groups": fn()}

    # ------------------------------------------------------------------ System
    def _p_system(self):
        b = self.sys.battery()
        a = self.sys.about()
        return [{"hero": {"title": a["hostname"], "sub": a["device"] or "This computer",
                          "facts": [f"{a['ram_gb']} GB memory", f"DanteVera {a['version']}"]
                          + ([f"Battery {b['percent']}%"] if b else [])}}]

    @staticmethod
    def _screens_on(mons):
        return sorted((m for m in mons if not m["disabled"]), key=lambda m: (m["x"], m["y"], m["name"]))

    def rpc_screens(self):
        """The connected screens and where they stand: the page looks again when this changes."""
        return [[m["name"], m["x"], m["y"], *m["area"]] for m in self._screens_on(self.sys.monitors())]

    def _p_display(self):
        d = self.sys.desk_get()
        groups = []
        mons = self.sys.monitors()
        scales = [["Auto", "auto"], ["100%", "1"], ["125%", "1.25"], ["150%", "1.5"], ["175%", "1.75"], ["200%", "2"], ["250%", "2.5"]]
        on = self._screens_on(mons)
        if on:
            groups.append({"screens": [{"name": m["name"], "desc": m["desc"], "n": i + 1, "x": m["x"], "y": m["y"],
                                        "w": m["area"][0], "h": m["area"][1], "transform": m["transform"], "here": m["here"]}
                                       for i, m in enumerate(on)]})     # drawn by apps/settings/screens.js
        now = " / ".join(f"{round(m['scale'] * 100)}%" for m in mons)
        rows = [row("Display size", "Makes text, apps and the taskbar bigger or smaller. Auto picks the size Windows would for this screen.",
                    segment("scale", d["scale"], scales), info("Now " + now) if now else None)]
        b = self.sys.brightness()
        if b is not None:
            rows.append(row("Brightness", None, slider("brightness", b, 5, 100, 5)))
        rows.append(row("Night light", "Warmer colors in the evening, easier on your eyes.", switch("night", self.sys.night())))
        if self.fake or os.path.exists(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "dantevera-rotate")):
            rows.append(row("Rotate automatically", "Turns the screen, touch and pen when you turn the device (tablets, Surface).",
                            switch("auto_rotate", d.get("auto_rotate", True))))
        groups.append({"title": "Scale & brightness", "rows": rows})
        for m in mons:
            o = d["monitors"].get(m["name"], {})
            cur = o.get("mode") or f"{m['width']}x{m['height']}@{m['refresh']}"
            modes = m["modes"] or [cur]
            if cur not in modes:
                modes = [cur] + modes
            best = modes[0]
            opts = [[f"{x.split('@')[0].replace('x', ' × ')} · {x.split('@')[1]} Hz" + (" (recommended)" if x == best else ""), x] for x in modes]
            groups.append({"title": m["desc"], "screen": m["name"], "rows": [
                row("Resolution and refresh rate", "If the picture goes wrong, wait 15 seconds: it changes back by itself.",
                    select("mode:" + m["name"], cur, opts, confirm=True)),
                row("Orientation", None, select("transform:" + m["name"], str(o.get("transform", m["transform"])),
                                                [["Landscape", "0"], ["Portrait", "1"], ["Landscape (flipped)", "2"], ["Portrait (flipped)", "3"]],
                                                confirm=True)),
            ]})
        # The chosen screen's own settings sit right under the picture of the screens.
        return [g for g in groups if "screens" in g] + [g for g in groups if "screen" in g] + \
            [g for g in groups if "screens" not in g and "screen" not in g]

    def _layout(self, layout):
        """Where you dropped the screens: {name: [x, y]}, exactly the ones that are on."""
        mons = {m["name"]: m for m in self.sys.monitors() if not m["disabled"]}
        if not isinstance(layout, dict) or set(layout) != set(mons):
            raise ValueError("The screens changed. Try again.")
        out = {}
        for n, p in layout.items():
            if not (isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) and abs(v) < 100000 for v in p)):
                raise ValueError("The screens changed. Try again.")
            out[n] = (round(p[0]), round(p[1]))
        return out, {n: tuple(m["area"]) for n, m in mons.items()}

    def rpc_arrange_try(self, layout):
        """How the screens would really stand if you dropped them like this."""
        at, areas = self._layout(layout)
        return screens.tidy(areas, {n: (*at[n], *areas[n]) for n in areas})

    def rpc_arrange(self, layout):
        self._screens_before = self.sys.arrange(self._layout(layout)[0])
        return {"ok": True}

    def rpc_arrange_back(self):
        before, self._screens_before = getattr(self, "_screens_before", None), None
        if before is not None:
            self.sys.arrange_back(before)
        return self.rpc_page("display")

    def _p_sound(self):
        a = self.sys.audio()
        out = next((s["id"] for s in a["sinks"] if s["default"]), None)
        inp = next((s["id"] for s in a["sources"] if s["default"]), None)
        return [
            {"title": "Output", "rows": [
                row("Play sound through", None, select("sink", out, [[s["name"], s["id"]] for s in a["sinks"]]) if a["sinks"] else None,
                    None if a["sinks"] else warn("No speakers found")),
                row("Volume", None, slider("volume", a["volume"], 0, 150, 5)),
                row("Mute", None, switch("mute", a["muted"])),
            ]},
            {"title": "Input", "rows": [
                row("Microphone", None, select("source", inp, [[s["name"], s["id"]] for s in a["sources"]]) if a["sources"] else None,
                    None if a["sources"] else warn("No microphone found")),
                row("Microphone volume", None, slider("in_volume", a["in_volume"], 0, 150, 5)),
            ]},
            {"rows": [row("More sound settings", "Every app's volume, and each device's options.", buttons(("Open mixer", "launch", "pavucontrol")))]},
        ]

    def _p_notifications(self):
        return [{"rows": [
            row("Do not disturb", "Notifications are kept quietly in the panel (Super + N) instead of popping up.", switch("dnd", self.sys.dnd())),
        ]}]

    def _p_power(self):
        rows = []
        b = self.sys.battery()
        if b:
            rows.append(row("Battery", None, None, (ok if b["status"] in ("Charging", "Full") else info)(f"{b['percent']}% · {b['status'].lower()}")))
        prof, profiles = self.sys.power_profile()
        names = {"power-saver": "Best battery", "balanced": "Balanced", "performance": "Best performance"}
        if prof:
            rows.append(row("Power mode", "Trade battery life for speed.", segment("profile", prof, [[names.get(p, p), p] for p in profiles])))
        idle = self.sys.idle()
        rows += [
            row("Turn off the screen after", None, select("idle:screen", idle["screen"], MINUTES)),
            row("Sleep after", "The computer sleeps when you haven't touched it for this long.", select("idle:sleep", idle["sleep"], MINUTES)),
        ]
        return [{"rows": rows}]

    def _p_storage(self):
        rows = [row(s["label"], s["path"], {"type": "meter", "used": s["used"], "total": s["total"]},
                    info(f"{gb(s['used'])} used of {gb(s['total'])} · {gb(s['total'] - s['used'])} free")) for s in self.sys.storage()]
        rows.append(row("Clean up", "Removes downloaded installers, old logs and apps nothing uses any more. Your files are never touched.",
                        buttons(("Clean up", "cleanup", None))))
        return [{"rows": rows}]

    def _p_backup(self):
        b = self.sys.backup()
        return [
            {"rows": [
                row("Back up your files", "Copies your home folder (documents, pictures, settings) to a USB drive, another computer or Google Drive, "
                    "and keeps older versions. Snapshots protect the system; this protects your files.",
                    buttons(("Set up" if not b["last"] else "Open backups", "launch", "deja-dup", not b["last"])),
                    ok("Last backup: " + b["last"]) if b["last"] else warn("Never backed up")),
                row("Back up automatically", "Every day or week, whenever the backup drive or network is there.", switch("backup_auto", b["auto"])),
                row("Back up now", None, buttons(("Back up now", "launch", "deja-dup --backup"))),
                row("Get files back", "Browse older versions and restore what you need.", buttons(("Restore", "launch", "deja-dup --restore"))),
            ]},
        ]

    def _p_hardware(self):
        st = self.setup.rpc_state()
        g = st["gpu"]
        gpu = (ok("NVIDIA driver running") if g["nvidia_loaded"] else warn(f"{g['nvidia_package']} recommended")) if g["vendor"] == "nvidia" \
            else ok("Built-in driver · nothing to install") if g["vendor"] in ("amd", "intel", "vm") else info("No graphics card found")
        rows = [
            row("Graphics driver", ", ".join(g["names"]) or "Graphics card", buttons(("Install NVIDIA driver", "setup", "nvidia", True))
                if g["vendor"] == "nvidia" and not g["nvidia_loaded"] else None, gpu),
            row("Kernel", "Newest kernel from Debian backports: helps with very new hardware. The current one stays as a backup.",
                buttons(("Use newer kernel", "setup", "kernel")), info(st["kernel"] + (" · Secure Boot on" if st["secure_boot"] else ""))),
        ]
        from .setup import missing_drivers
        d = [] if self.fake else missing_drivers()
        rows.insert(1, row("Drivers for your devices",
                           "DanteVera checks the hardware in this computer and anything plugged in against Debian's driver list."
                           + (f" Suggested: {', '.join(d[:6])}{'…' if len(d) > 6 else ''}." if d else ""),
                           buttons((f"Install {len(d)} driver{'s' if len(d) > 1 else ''}", "setup", "drivers", True)) if d else None,
                           warn(f"{len(d)} to install") if d else ok("Everything found has its driver")))
        if st["surface"]:
            rows.insert(0, row(f"{st['surface']} support", "Touch screen, pen, cameras, battery and buttons need the Surface kernel from the linux-surface project."
                               + (" The Surface Book's screen detach button works too." if st["surface"].startswith("Surface Book") else ""),
                               None if st["surface_kernel"] else buttons(("Install Surface support", "setup", "surface", True)),
                               ok("Surface kernel running") if st["surface_kernel"] else warn("Not installed yet")))
        if st["windows"]:
            rows.append(row("Windows", "Installed next to DanteVera.", buttons(("Restart into Windows", "setup", "windows")), ok("In the boot menu")))
        if st.get("clover"):
            rows.append(row("Clover", "Starts macOS and the other systems on this computer.", buttons(("Restart into Clover", "setup", "clover")), ok("In the boot menu")))
        if st["shared"]:
            rows.append(row("Shared folder", "The partition Windows and DanteVera both use.", buttons(("Open", "setup", "shared")), ok("~/Shared")))
        return [{"rows": rows}]

    def _p_about(self):
        a = self.sys.about()
        return [
            {"rows": [row("Device name", "How this computer appears on your network and to your phone.",
                          {"type": "text", "id": "hostname", "value": a["hostname"], "button": "Rename"})]},
            {"title": "Device specifications", "rows": [
                row("Device", None, None, info(a["device"] or "Unknown")),
                row("Processor", None, None, info(a["cpu"])),
                row("Memory", None, None, info(f"{a['ram_gb']} GB")),
                *[row("Graphics", None, None, info(gpu)) for gpu in a["gpus"]],
            ]},
            {"title": "DanteVera", "rows": [
                row("Version", None, None, info(a["version"])),
                row("Kernel", None, None, info(a["kernel"])),
                row("Windows", None, None, ok("Installed alongside") if a["windows"] else info("Not on this computer")),
            ]},
        ]

    # ------------------------------------------------------------------ Bluetooth & devices
    def _p_devices(self):
        return []

    def _p_bluetooth(self):
        return [{"bt": self.rpc_bt("state")}]      # drawn by apps/settings/bluetooth.js

    def rpc_bt(self, do, mac="", value=None):
        with self._lock:
            if self.bluetooth is None:
                self.bluetooth = bluetooth.make(lambda name, data: self.emit(name, data))
        return self.bluetooth.do(do, mac, value)

    def _p_mouse(self):
        d = self.sys.desk_get()
        return [
            {"title": "Mouse", "rows": [
                row("Pointer speed", None, slider("sensitivity", round(d["sensitivity"] * 10), -10, 10, 1, "")),
                row("Pointer size", None, segment("cursor_size", int(d["cursor_size"]), [["Normal", 24], ["Large", 32], ["Extra large", 48]])),
            ]},
            {"title": "Touchpad", "rows": [
                row("Tap to click", "Tap the touchpad instead of pressing it.", switch("tap_to_click", d["tap_to_click"])),
                row("Natural scrolling", "Content moves the way your fingers move, like a phone. Off: like a mouse wheel.",
                    switch("natural_scroll", d["natural_scroll"])),
            ]},
        ]

    def _p_printers(self):
        return [{"rows": [row("Printers & scanners", "Most printers on your Wi-Fi are found by themselves. Add others here.",
                              buttons(("Add or manage printers", "launch", "system-config-printer", True))),
                          row("Scan a document", None, buttons(("Open scanner", "launch", "simple-scan")))]}]

    def _p_phone(self):
        return [{"rows": [row("Link your phone", "Notifications, files and clipboard between your phone and this PC. Install KDE Connect on the phone (Play Store or F-Droid), then pair.",
                              buttons(("Pair a phone", "setup", "phone", True)))]}]

    def _p_glove(self):
        return [{"rows": [row("Glove Studio", "Pair your glove, map gestures, calibrate.", buttons(("Open Glove Studio", "setup", "glove", True)))]}]

    # ------------------------------------------------------------------ Network
    def _p_network(self):
        w = self.sys.wifi()
        active = next((n["ssid"] for n in w["networks"] if n["active"]), None)
        return [{"rows": [
            row("Airplane mode", "Turns off Wi-Fi and Bluetooth.", switch("airplane", w["airplane"])),
            row("Connected to", None, None, ok(active) if active else warn("Not connected")),
            row("Advanced network settings", "Wired, VPN, fixed addresses.", buttons(("Open", "launch", "nm-connection-editor"))),
        ]}]

    def _wifi_problems(self):
        from . import wifidoc
        d = wifidoc.diagnose(self.fake and getattr(self, "_fake_wifi_problem", True))
        if not d["problems"]:
            return []
        return [{"title": "Fix Wi-Fi", "rows": [row(p["title"], p["text"], buttons((p["fix_label"], "wifi_fix", p["fix"], True)) if p["fix"] else None,
                                                    warn("Needs a fix"), icon="wifi") for p in d["problems"]]}]

    def _p_wifi(self):
        w = self.sys.wifi()
        doctor = self._wifi_problems()
        if not w["available"]:
            return doctor + [{"rows": [row("Wi-Fi", "No working Wi-Fi adapter yet." + (" See above." if doctor else " Plug in a USB Wi-Fi adapter, or use a cable."), None, info("Not found"))]}]
        groups = doctor + [{"rows": [row("Wi-Fi", None, switch("wifi", w["enabled"]))]}]
        if w["enabled"]:
            nets = []
            for n in w["networks"]:
                strength = "strong" if n["signal"] >= 70 else "good" if n["signal"] >= 45 else "weak"
                desc = ("Saved" if n["saved"] else "Open network, not secured" if not n["secure"] else "Secured") + f" · {strength} signal"
                if n["active"]:
                    acts = buttons(("Disconnect", "wifi", "disconnect", False), ("Forget", "wifi", "forget"))
                elif n["saved"]:
                    acts = buttons(("Connect", "wifi", "connect", True), ("Forget", "wifi", "forget"))
                else:
                    acts = buttons(("Connect", "wifi", "join", True, f"Password for {n['ssid']}" if n["secure"] else None))
                for b in acts["buttons"]:
                    b["arg"] = b["arg"] + " " + n["ssid"]
                nets.append(row(n["ssid"], desc if not n["active"] else desc.replace("Saved · ", ""), acts, ok("Connected") if n["active"] else None, icon="wifi"))
            groups.append({"title": "Networks nearby", "rows": nets or [row("No networks found", "Move closer to the router, then refresh.")]})
            groups.append({"rows": [row("Refresh the list", None, buttons(("Refresh", "refresh", None)))]})
        return groups

    def _p_remote(self):
        st = self.setup.rpc_state()
        ts = st["tailscale"]
        return [{"rows": [
            row("Tailscale", "A private network for your devices: reach this PC from your phone or anywhere, securely.",
                buttons(("Install" if not ts["installed"] else "Turn off" if ts["on"] else "Turn on", "setup", "tailscale", not ts["on"])),
                ok("On") if ts["on"] else None),
            row("Remote Help", "Let a friend on your Tailscale see and use this PC to help you. You always choose Allow or Deny, "
                "and a red bar with Stop shows while they're connected.",
                buttons(("Open Remote Help", "setup", "remote")), ok("Friends can ask") if st["remote"] else None),
            row("Connect to another PC", "Windows (RDP), VNC or SSH.", buttons(("Open Remmina", "setup", "remmina"))),
        ]}]

    # ------------------------------------------------------------------ Personalization
    def _p_personalization(self):
        return [{"preview": {"wallpaper": self.sys.wallpaper(), "accent": next((t["color"] for t in self.sys.themes() if t["id"] == self.sys.theme()), "#E0301E")}}]

    def _p_background(self):
        return [{"title": "Choose a picture", "gallery": {"id": "wallpaper", "value": self.sys.wallpaper(), "items": self.sys.wallpapers()}},
                {"rows": [row("Use your own picture", "Pictures in Pictures/Wallpapers appear above too.", buttons(("Browse", "pick_wallpaper", None)))]}]

    def _p_colors(self):
        return [{"rows": [row("Accent color", "The thin line on the active window, the taskbar highlights, the lock screen.",
                              {"type": "swatches", "id": "theme", "value": self.sys.theme(),
                               "options": [[t["name"], t["id"], t["color"]] for t in self.sys.themes()]})]}]

    def _p_taskbar(self):
        d = self.sys.desk_get()
        by_id = {a["id"]: a for a in self.sys.installed()}
        pins = desktopapps.pins() if not self.fake else {"taskbar": desktopapps.DEFAULT_PINS["taskbar"]}
        pinned = [row(by_id[p]["name"], None, buttons(("Unpin", "unpin", p)), icon="desktop") for p in pins["taskbar"] if p in by_id]
        return [
            {"rows": [
                row("Taskbar position", None, segment("taskbar", d["taskbar"], [["Top", "top"], ["Bottom", "bottom"]])),
                row("Taskbar size", None, segment("taskbar_size", d.get("taskbar_size", "normal"), [["Small", "small"], ["Normal", "normal"], ["Large", "large"]])),
                row("Computer stats", "CPU, memory, network, Bluetooth and the glove. Tab: one STATS button that pops up a panel with them, plus disk, temperatures and the busiest programs (Auto does that when the taskbar is Large or a screen is narrow, like one on its side).",
                    segment("taskbar_stats", d.get("taskbar_stats", "auto"), [["Auto", "auto"], ["Shown", "shown"], ["Tab", "tab"]])),
                row("Search box", "A search box on the taskbar, like Windows: apps, settings and Google.", switch("search_box", d.get("search_box", True))),
                row("Open Start with the Super key", "Tap Super (the Windows key) on its own. Super + S always works.", switch("super_start", d["super_start"])),
            ]},
            {"title": "Pinned to the taskbar", "rows": pinned + [row("Pin more apps", "Open Start, right-click an app, choose Pin to taskbar.",
                                                                    buttons(("Open Start", "launch", "dantevera-start")))]},
        ]

    def _titlebars_row(self, d, st):
        how = st.get("titlebars_how")
        if how == "installed":
            return row("Title bars", "A bar on every window: drag it to move the window, double-click to maximize, "
                       "with minimize, maximize and close buttons. Updated together with Hyprland.",
                       buttons(("Turn off" if d["titlebars"] else "Turn on", "setup", "titlebars")),
                       ok("On") if d["titlebars"] else None)
        if how == "package":
            return row("Title bars", "A bar on every window: drag it to move the window, with minimize, maximize and close. "
                       "DanteVera builds them for your Hyprland version; this installs them (needs internet).",
                       buttons(("Turn off" if d["titlebars"] else "Install and turn on", "setup", "titlebars")),
                       ok("On") if d["titlebars"] else None)
        return row("Title bars", "Minimize, maximize and close buttons on every window. Built once for your Hyprland version (about 10 minutes, needs internet).",
                   buttons(("Turn off" if d["titlebars"] else "Build and turn on", "setup", "titlebars")) if how else None,
                   ok("On") if d["titlebars"] else None if how else info("Not available on this Hyprland yet"))

    def _p_windows(self):
        d = self.sys.desk_get()
        st = self.setup.rpc_state()["desk"]
        return [{"rows": [
            row("Window style", "Floating: drag, resize and snap windows (Super + arrows), like Windows. Tiled: windows arrange themselves side by side.",
                segment("mode", d["mode"], [["Floating", "floating"], ["Tiled", "tiled"]])),
            self._titlebars_row(d, st),
            row("Desktop icons", "Icons and shortcuts from your Desktop folder. Each extra screen shows the "
                "Screen 2, Screen 3… folder inside it.", switch("icons", d["icons"])),
            row("Desktop style", "DanteVera: icons on every screen, F2 to rename, type to find. "
                "Classic: the older desktop, if something doesn't work right.",
                segment("desktop_engine", d.get("desktop_engine", "dantevera"), [["DanteVera", "dantevera"], ["Classic", "pcmanfm"]])),
        ]}]

    # ------------------------------------------------------------------ Apps
    def _p_apps(self):
        return [{"rows": [row("Store", "Popular apps in one click (Discord, Spotify, VS Code, Steam…), and every app on Flathub.", buttons(("Open the Store", "setup", "getapps", True)))]}]

    def _p_installed(self):
        apps = self.sys.installed()
        return [{"title": f"{len(apps)} apps", "filter": True, "rows": [
            dict(row(a["name"], a["comment"], buttons(("Open", "open_app", a["id"]), ("Uninstall", "uninstall", a["id"]))),
                 appicon=desktopapps.icon_data_uri(a["icon"]) if not self.fake else None) for a in apps]}]

    def _p_defaults(self):
        kinds = self.sys.defaults()
        if not kinds:
            return [{"rows": [row("Default apps", "Couldn't read the list of apps on this computer.", None, warn("Unavailable"))]}]
        return [{"rows": [row(d["label"], None, select("default:" + d["kind"], d["current"], [[o["name"], o["id"]] for o in d["options"]])
                              if d["options"] else None, None if d["options"] else info("No app installed for this"))
                          for d in kinds]}]

    # ------------------------------------------------------------------ Accounts
    def _p_accounts(self):
        st = self.setup.rpc_state()
        user = os.environ.get("USER", "you")
        return [
            {"hero": {"title": user, "sub": "Administrator · can install apps and change settings", "facts": []}},
            {"title": "Sign-in options", "rows": [
                row("PIN", "A short number to unlock the lock screen, instead of your password. Signing in after a restart, sudo and installing software still use your password. 5 wrong PINs and only the password works for 15 minutes.",
                    buttons(("Change PIN", "pin", "set", False, "PIN"), ("Remove", "pin", "remove")) if self.sys.has_pin()
                    else buttons(("Set up a PIN", "pin", "set", True, "PIN")), ok("Set") if self.sys.has_pin() else None),
                row("Password", "Change the password you use to sign in and for sudo.", buttons(("Change", "password", None))),
                row("Fingerprint", "Use your finger to sign in and for sudo (laptops with a reader).", buttons(("Set up", "setup", "fingerprint")),
                    ok("Enrolled") if st["fingerprint"] else None),
            ]},
        ]

    # ------------------------------------------------------------------ Time & language
    def _p_time(self):
        t = self.sys.time()
        d = self.sys.desk_get()
        return [
            {"title": "Date & time", "rows": [
                row("Current time", None, None, info(t["now"])),
                row("Set the time automatically", None, switch("ntp", t["ntp"])),
                row("Time zone", None, select("timezone", t["zone"], [[z.replace("_", " "), z] for z in self.sys.timezones()], )),
            ]},
            {"title": "Keyboard", "rows": [
                row("Keyboard layout", "Which letters your keys type.", select("kb_layout", d["kb_layout"], [[n, c] for c, n in KB_LAYOUTS])),
                row("Voice typing", "Talk instead of type, anywhere (Super + Ctrl + D). Runs on this computer.", buttons(("Set up", "setup", "dictation"))),
            ]},
        ]

    # ------------------------------------------------------------------ Gaming
    def _p_gaming(self):
        st = self.setup.rpc_state()
        return [{"rows": [
            row("Games", "Steam, Heroic, Lutris, Bottles and your Windows games (Super + Shift + G).", buttons(("Open games", "launch", "dantevera-menu games", True))),
            row("Get game launchers", "Steam, Heroic, ProtonPlus and more.", buttons(("Open the Store", "setup", "getapps"))),
            row("Game tweaks", "Faster memory handling, controller support, full-screen game mode.", None,
                ok("On") if st["gaming_tweaks"] else warn("Off")),
        ]}]

    # ------------------------------------------------------------------ Accessibility
    def _p_accessibility(self):
        d = self.sys.desk_get()
        return [
            {"title": "Vision", "rows": [
                row("Text size", "Makes text bigger in apps without changing anything else. For everything bigger, use System → Display → Display size.",
                    slider("text_scale", round(d["text_scale"] * 100), 100, 200, 10)),
                row("Pointer size", None, segment("cursor_size", int(d["cursor_size"]), [["Normal", 24], ["Large", 32], ["Extra large", 48]])),
                row("Display size", None, buttons(("Open display settings", "goto", "display"))),
            ]},
            {"title": "Motion", "rows": [
                row("Reduce motion", "Turns off window and menu animations.", switch("reduce_motion", d["reduce_motion"])),
            ]},
        ]

    # ------------------------------------------------------------------ Privacy & security
    def _p_privacy(self):
        st = self.setup.rpc_state()
        idle = self.sys.idle()
        return [
            {"title": "Security", "rows": [
                row("Firewall", "Blocks connections coming in from the network. Phone link and printers still work.",
                    buttons(("Turn off" if st["firewall"] else "Turn on", "setup", "firewall", not st["firewall"])), ok("On") if st["firewall"] else warn("Off")),
                row("Snapshots", "Undo any update or change from a snapshot (daily, at boot, before every software change).",
                    buttons(("Open", "setup", "snapshots")), ok("On") if st["snapshots"] else warn("Off" if not st["live"] else "Turns on after you install")),
                row("Lock the screen after", "Locks when you haven't touched the computer for this long.", select("idle:lock", idle["lock"], MINUTES)),
                row("Lock now", "Super + L", buttons(("Lock", "launch", "dantevera-lock"))),
            ]},
            {"title": "Vera", "rows": [
                row("What Vera can do", "Vera runs on this computer; nothing leaves it. She asks before changing anything, always asks before anything needing your password, and only looks at your screen when you ask.",
                    buttons(("Open Vera", "setup", "vera"))),
            ]},
        ]

    # ------------------------------------------------------------------ Update
    def _p_update(self):
        u = self.sys.updates(check=getattr(self, "_check_now", False))
        self._check_now = False
        st = self.setup.rpc_state()
        a = self.sys.about()
        repair = [] if u["source_ok"] else [{"rows": [row(
            "DanteVera updates are switched off on this PC",
            "Its update source is missing (it can happen with an older USB stick). One click turns it back on and installs everything new.",
            buttons(("Turn on updates", "setup", "repair_updates", True)), warn("No update source"))]}]
        return repair + [
            {"rows": [
                row("DanteVera " + a["version"], "System and app updates come from DanteVera's signed update server, Debian and Flathub. DanteVera looks for new ones every 3 hours; Check for updates looks right now.",
                    buttons(("Install updates", "launch", "dantevera-updates", True)) if u["waiting"] else buttons(("Check for updates", "check_updates", None)),
                    warn(f"{u['waiting']} updates ready") if u["waiting"] else ok("You're up to date")),
                row("Automatic updates", "Security fixes and DanteVera updates install by themselves once a day in the background, after a snapshot. New settings apply at your next login.",
                    buttons(("Turn off" if st["auto_updates"] else "Turn on", "setup", "auto_updates")), ok("On") if st["auto_updates"] else warn("Off")),
            ]},
            {"title": "What's new", "notes": u["changes"]},
        ]

    # ------------------------------------------------------------------ changes
    def rpc_set(self, id, value, page=None):
        key, _, sub = id.partition(":")
        s = self.sys
        if key in ("mode", "transform") and sub:  # a monitor's resolution or rotation
            s.set_monitor(sub, **{key: int(value) if key == "transform" else str(value)})
        elif key in ("scale", "mode", "taskbar", "taskbar_size", "taskbar_stats", "desktop_engine"):
            s.desk_set(key, str(value))
        elif key in ("super_start", "search_box", "icons", "tap_to_click", "natural_scroll", "reduce_motion", "auto_rotate"):
            s.desk_set(key, bool(value))
        elif key == "sensitivity":
            s.desk_set("sensitivity", max(-1.0, min(1.0, float(value) / 10)))
        elif key == "cursor_size":
            s.desk_set("cursor_size", int(value))
        elif key == "text_scale":
            s.desk_set("text_scale", max(1.0, min(2.0, float(value) / 100)))
        elif key == "kb_layout":
            s.desk_set("kb_layout", str(value))
        elif key == "brightness":
            s.set_brightness(value)
        elif key == "night":
            s.set_night(bool(value))
        elif key == "sink" or key == "source":
            s.set_default(value)
        elif key == "volume":
            s.set_volume(value)
        elif key == "in_volume":
            s.set_volume(value, source=True)
        elif key == "mute":
            s.set_mute(bool(value))
        elif key == "dnd":
            s.set_dnd(bool(value))
        elif key == "profile":
            s.set_power_profile(str(value))
        elif key == "idle":
            s.set_idle(sub, int(value))
        elif key == "hostname":
            s.set_hostname(str(value).strip())
        elif key == "wifi":
            s.wifi_power(bool(value))
        elif key == "airplane":
            s.set_airplane(bool(value))
        elif key == "backup_auto":
            s.set_backup_auto(bool(value))
        elif key == "theme":
            s.set_theme(str(value))
        elif key == "wallpaper":
            s.set_wallpaper(str(value))
        elif key == "default":
            s.set_default_app(sub, str(value))
        elif key == "timezone":
            s.set_timezone(str(value))
        elif key == "ntp":
            s.set_ntp(bool(value))
        else:
            raise ValueError("Unknown setting")
        return self.rpc_page(page) if page else {"ok": True}

    def rpc_set_monitor(self, name, mode=None, transform=None, page="display"):
        self.sys.set_monitor(name, mode=mode, transform=int(transform) if transform is not None else None)
        return self.rpc_page(page)

    def rpc_act(self, action, arg=None, input=None, page=None):
        s = self.sys
        if action == "setup":
            self.setup.rpc_action(arg)
        elif action == "launch":
            if not self.fake:
                spawn(*arg.split())
        elif action == "goto":
            return {"goto": arg}
        elif action == "refresh":
            pass
        elif action == "check_updates":  # really look online (the page then shows what it found)
            self._check_now = True
        elif action == "wifi":
            verb, ssid = arg.split(" ", 1)
            if verb == "join":
                s.wifi_connect(ssid, input or None)
            else:
                s.wifi_do(verb, ssid)
        elif action == "wifi_fix":
            from . import wifidoc
            if arg == "kernel":
                self.setup.rpc_action("kernel")
            elif self.fake:
                self._fake_wifi_problem = False
            elif not wifidoc.fix(arg):
                raise ValueError("Unknown fix")
        elif action == "pick_wallpaper":
            path = s.pick_picture()
            if path:
                s.set_wallpaper(path)
        elif action == "unpin":
            if not self.fake:
                p = desktopapps.pins()
                if arg in p["taskbar"]:
                    p["taskbar"].remove(arg)
                    desktopapps.save_pins(p)
                    from . import desk
                    desk.apply()
        elif action == "open_app":
            if not self.fake:
                desktopapps.launch(arg)
        elif action == "pin":
            s.set_pin(input if arg == "set" else None)
        elif action == "uninstall":
            s.uninstall(arg)
        elif action == "password":
            if not self.fake:
                from .dvsys import terminal
                terminal("Change password", "echo 'Type your current password, then the new one twice.'; echo; passwd")
        elif action == "cleanup":
            if not self.fake:
                from .dvsys import terminal
                terminal("Clean up", """echo "Cleaning up. Your files are not touched."
echo
sudo apt-get clean && sudo apt-get autoremove -y
sudo journalctl --vacuum-size=100M
command -v flatpak >/dev/null && flatpak uninstall --unused -y
rm -rf "$HOME/.cache/thumbnails"
echo; df -h / | tail -1 | awk '{print "Free space now: " $4}'""")
        else:
            raise ValueError("Unknown action")
        return self.rpc_page(page) if page else {"ok": True}

    def rpc_search(self, q):
        """Find settings by name, like the search box in Windows Settings."""
        q = q.lower().strip()
        if not q:
            return []
        hits = []
        for c in NAV:
            for sid, name, icon, desc in [(c[0], c[1], c[2], c[3])] + list(c[4]):
                if q in name.lower() or q in desc.lower() or q in KEYWORDS.get(sid, ""):
                    hits.append({"page": sid, "name": name, "desc": desc, "icon": icon})
        return hits[:12]

    def rpc_has(self, tool):
        return have(tool)
