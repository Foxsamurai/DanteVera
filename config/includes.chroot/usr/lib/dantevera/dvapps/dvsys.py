"""Reading and changing the computer's settings, for the Settings app.

Everything here uses the normal tools (nmcli, bluetoothctl, wpctl, brightnessctl, powerprofilesctl,
timedatectl, hyprctl...). Changes that need an administrator ask through the usual password prompt.
FakeSys has the same methods and pretends, for testing the app in a browser (DV_FAKE=1)."""
import os
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import desk, desktopapps

HOME = Path.home()
CFG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
IDLE_CONF = CFG / "hypr" / "hypridle.conf"
THEMES = Path("/usr/share/dantevera/themes")
WALL_DIRS = [Path("/usr/share/wallpapers"), Path("/usr/share/backgrounds"), HOME / "Pictures" / "Wallpapers"]
KB_LAYOUTS = [("us", "English (US)"), ("gb", "English (UK)"), ("ca", "Canadian"), ("de", "German"), ("fr", "French"),
              ("es", "Spanish"), ("latam", "Spanish (Latin America)"), ("it", "Italian"), ("pt", "Portuguese"),
              ("br", "Portuguese (Brazil)"), ("nl", "Dutch"), ("se", "Swedish"), ("no", "Norwegian"), ("dk", "Danish"),
              ("fi", "Finnish"), ("pl", "Polish"), ("cz", "Czech"), ("hu", "Hungarian"), ("ru", "Russian"),
              ("ua", "Ukrainian"), ("tr", "Turkish"), ("gr", "Greek"), ("il", "Hebrew"), ("ara", "Arabic"),
              ("in", "Indian"), ("jp", "Japanese"), ("kr", "Korean"), ("cn", "Chinese"), ("ch", "Swiss")]
DEFAULT_KINDS = [("browser", "Web browser", "x-scheme-handler/https"), ("files", "Files", "inode/directory"),
                 ("images", "Photos", "image/png"), ("video", "Videos", "video/mp4"), ("music", "Music", "audio/mpeg"),
                 ("pdf", "PDFs", "application/pdf"), ("text", "Text files", "text/plain")]
KIND_MIMES = {"browser": ["x-scheme-handler/http", "x-scheme-handler/https", "text/html"],
              "images": ["image/png", "image/jpeg", "image/gif", "image/webp"],
              "video": ["video/mp4", "video/x-matroska", "video/webm"],
              "music": ["audio/mpeg", "audio/flac", "audio/ogg"]}


def run(cmd, timeout=10, check=False):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, shell=isinstance(cmd, str))
    except Exception as e:
        if check:
            raise RuntimeError(str(e))
        return 1, ""
    if check and r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "Failed")
    return r.returncode, r.stdout.strip()


MODE = re.compile(r"\d{3,5}x\d{3,5}(@\d{1,3}(\.\d{1,3})?)?")


def check_monitor(changes):
    """A resolution like 1920x1080@60 and a rotation 0-7, nothing else: these go straight into Hyprland's
    display.conf, where a bad value would stop the screens from being set up at every sign-in."""
    mode, t = changes.get("mode"), changes.get("transform")
    if mode is not None and mode != "" and not MODE.fullmatch(str(mode)):
        raise RuntimeError("Unknown screen resolution")
    if t is not None and (isinstance(t, bool) or not isinstance(t, int) or not 0 <= t <= 7):
        raise RuntimeError("Unknown screen rotation")


def have(tool):
    return shutil.which(tool) is not None


def spawn(*cmd):
    try:
        subprocess.Popen(list(cmd), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        raise RuntimeError(f"{cmd[0]} isn't installed")


def terminal(title, script):
    """For changes you should be able to watch (installing, removing): a terminal that waits for Enter."""
    full = script + "\necho; read -rp 'Press Enter to close' _"
    spawn("dantevera-terminal", "--title", title, "-e", "bash", "-lc", full)


def read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


class Sys:
    # ------------------------------------------------------------ display
    def monitors(self):
        out = []
        for m in desk.hypr_json("monitors all") or []:
            modes = []
            for md in m.get("availableModes", []):
                mm = re.match(r"(\d+)x(\d+)@([\d.]+)Hz", md)
                if mm:
                    modes.append(f"{mm[1]}x{mm[2]}@{round(float(mm[3]))}")
            modes = list(dict.fromkeys(modes))
            out.append({"name": m["name"], "desc": m.get("description") or m["name"], "width": m["width"],
                        "height": m["height"], "refresh": round(m.get("refreshRate", 60)), "scale": m.get("scale", 1),
                        "transform": m.get("transform", 0), "modes": modes, "disabled": m.get("disabled", False)})
        return out

    def set_monitor(self, name, **changes):
        check_monitor(changes)
        s = desk.load()
        mons = dict(s["monitors"])
        o = dict(mons.get(name, {}))
        o.update({k: v for k, v in changes.items() if v is not None})
        mons[name] = o
        desk.set_value("monitors", mons)

    def brightness(self):
        if not have("brightnessctl") or not list(Path("/sys/class/backlight").glob("*")):
            return None
        _, cur = run(["brightnessctl", "-m"])
        m = re.search(r",(\d+)%,", cur)
        return int(m[1]) if m else None

    def set_brightness(self, pct):
        run(["brightnessctl", "-q", "set", f"{max(5, int(pct))}%"])

    def night(self):
        return (CFG / "dantevera" / "nightlight").exists()

    def set_night(self, on):
        env = dict(os.environ, SWAYNC_TOGGLE_STATE="true" if on else "false")
        subprocess.run(["dantevera-quick", "nightlight-set"], env=env, capture_output=True, timeout=10)

    # ------------------------------------------------------------ sound
    def audio(self):
        _, st = run(["wpctl", "status"])
        sinks, sources, section, in_audio = [], [], None, False
        for line in st.splitlines():
            if line.startswith("Audio"):
                in_audio = True
                continue
            if line and not line.startswith((" ", "│", "├", "└")):
                in_audio = False
            if not in_audio:
                continue
            h = re.search(r"[├└]─ (\w+):", line)
            if h:
                section = h[1]
                continue
            m = re.search(r"(\*)?\s+(\d+)\.\s+(.+?)\s+\[vol:", line)
            if m and section in ("Sinks", "Sources"):
                (sinks if section == "Sinks" else sources).append(
                    {"id": m[2], "name": m[3].strip(), "default": bool(m[1])})
        vol, muted = self._vol("@DEFAULT_AUDIO_SINK@")
        ivol, imuted = self._vol("@DEFAULT_AUDIO_SOURCE@")
        return {"sinks": sinks, "sources": sources, "volume": vol, "muted": muted, "in_volume": ivol, "in_muted": imuted}

    def _vol(self, target):
        _, v = run(["wpctl", "get-volume", target])
        m = re.search(r"([\d.]+)", v)
        return (round(float(m[1]) * 100) if m else 0), "MUTED" in v

    def set_default(self, node):
        run(["wpctl", "set-default", str(int(node))])

    def set_volume(self, pct, source=False):
        run(["wpctl", "set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SOURCE@" if source else "@DEFAULT_AUDIO_SINK@", f"{int(pct)}%"])

    def set_mute(self, on, source=False):
        run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@" if source else "@DEFAULT_AUDIO_SINK@", "1" if on else "0"])

    # ------------------------------------------------------------ notifications
    def dnd(self):
        return run(["swaync-client", "-D"])[1] == "true"

    def set_dnd(self, on):
        run(["swaync-client", "-dn" if on else "-df"])

    # ------------------------------------------------------------ power
    def battery(self):
        for b in Path("/sys/class/power_supply").glob("BAT*"):
            cap = read(b / "capacity").strip()
            if cap:
                return {"percent": int(cap), "status": read(b / "status").strip() or "Unknown"}
        return None

    def power_profile(self):
        if not have("powerprofilesctl"):
            return None, []
        _, cur = run(["powerprofilesctl", "get"])
        _, lst = run(["powerprofilesctl", "list"])
        profiles = re.findall(r"^\s*\*?\s*([\w-]+):$", lst, re.M)
        return cur or None, profiles

    def set_power_profile(self, p):
        run(["powerprofilesctl", "set", p], check=True)

    def idle(self):
        text = read(IDLE_CONF)
        mins = {"lock": 0, "screen": 0, "sleep": 0}
        for block in re.findall(r"listener\s*\{(.*?)\}", text, re.S):
            t = re.search(r"timeout\s*=\s*(\d+)", block)
            if not t:
                continue
            m = int(t[1]) // 60
            if "lock-session" in block:
                mins["lock"] = m
            elif "dpms off" in block:
                mins["screen"] = m
            elif "suspend" in block:
                mins["sleep"] = m
        return mins

    def set_idle(self, key, minutes):
        if key not in ("lock", "screen", "sleep"):
            raise RuntimeError("Unknown power setting")
        mins = self.idle()
        mins[key] = max(0, min(24 * 60, int(minutes)))
        parts = ["# Written by DanteVera Settings → Power. 0 minutes = never.",
                 "general {", "    lock_cmd = pidof hyprlock || hyprlock", "    before_sleep_cmd = loginctl lock-session",
                 "    after_sleep_cmd = hyprctl dispatch dpms on", "}"]
        if mins["lock"]:
            parts += ["", "listener {", f"    timeout = {mins['lock'] * 60}", "    on-timeout = loginctl lock-session", "}"]
        if mins["screen"]:
            parts += ["", "listener {", f"    timeout = {mins['screen'] * 60}", "    on-timeout = hyprctl dispatch dpms off",
                      "    on-resume = hyprctl dispatch dpms on", "}"]
        if mins["sleep"]:
            parts += ["", "listener {", f"    timeout = {mins['sleep'] * 60}", "    on-timeout = systemctl suspend", "}"]
        IDLE_CONF.parent.mkdir(parents=True, exist_ok=True)
        IDLE_CONF.write_text("\n".join(parts) + "\n")
        run(["pkill", "-u", str(os.getuid()), "-x", "hypridle"])
        if have("hypridle"):
            spawn("hypridle")

    # ------------------------------------------------------------ storage / about
    def storage(self):
        out, seen = [], set()
        for label, path in [("System", "/"), ("Your files", str(HOME)), ("Shared with Windows", "/mnt/Shared")]:
            if not os.path.exists(path):
                continue
            st = os.statvfs(path)
            if st.f_fsid in seen and label != "System":
                continue
            seen.add(st.f_fsid)
            total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
            out.append({"label": label, "path": path, "total": total, "used": total - free})
        return out

    def about(self):
        cpu = ""
        for line in read("/proc/cpuinfo").splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
        mem = re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))
        _, gpus = run("lspci | grep -E ' (VGA compatible controller|3D controller|Display controller): ' | sed 's/^.* controller: //'")
        _, ver = run(["dpkg-query", "-W", "-f=${Version}", "dantevera"])
        product = read("/sys/class/dmi/id/product_name").strip()
        vendor = read("/sys/class/dmi/id/sys_vendor").strip()
        return {"hostname": platform.node(), "device": " ".join(x for x in (vendor, product) if x and x not in ("To Be Filled By O.E.M.",)),
                "cpu": cpu, "ram_gb": round(int(mem[1]) / 1048576) if mem else 0, "gpus": gpus.splitlines(),
                "kernel": os.uname().release, "version": ver or "development build",
                "windows": read("/var/lib/dantevera/windows").strip()}

    def set_hostname(self, name):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}", name):
            raise RuntimeError("Use letters, numbers and dashes (no spaces)")
        run(["hostnamectl", "set-hostname", name], timeout=60, check=True)

    # ------------------------------------------------------------ bluetooth
    def bt(self):
        _, show = run(["bluetoothctl", "show"])
        powered = "Powered: yes" in show
        devices = []
        _, paired = run(["bluetoothctl", "devices", "Paired"])
        for line in paired.splitlines():
            m = re.match(r"Device (\S+) (.+)", line)
            if m:
                _, info = run(["bluetoothctl", "info", m[1]], timeout=4)
                devices.append({"mac": m[1], "name": m[2], "connected": "Connected: yes" in info,
                                "kind": (re.search(r"Icon: (\S+)", info) or [None, ""])[1]})
        return {"available": bool(show), "powered": powered, "devices": devices}

    def bt_power(self, on):
        if on:
            run(["rfkill", "unblock", "bluetooth"])
        run(["bluetoothctl", "power", "on" if on else "off"], check=True)

    def bt_scan(self, seconds=8):
        run(["bluetoothctl", "--timeout", str(seconds), "scan", "on"], timeout=seconds + 5)
        _, all_ = run(["bluetoothctl", "devices"])
        _, paired = run(["bluetoothctl", "devices", "Paired"])
        known = set(re.findall(r"Device (\S+)", paired))
        found = []
        for line in all_.splitlines():
            m = re.match(r"Device (\S+) (.+)", line)
            if m and m[1] not in known and not re.fullmatch(r"([0-9A-F]{2}-){5}[0-9A-F]{2}", m[2]):
                found.append({"mac": m[1], "name": m[2]})
        return found

    def bt_do(self, action, mac):
        if not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", mac):
            raise RuntimeError("Bad device address")
        if action == "pair":
            run(["bluetoothctl", "--timeout", "20", "pair", mac], timeout=30, check=True)
            run(["bluetoothctl", "trust", mac])
            run(["bluetoothctl", "connect", mac], timeout=20)
        elif action in ("connect", "disconnect", "remove"):
            run(["bluetoothctl", action, mac], timeout=20, check=True)

    # ------------------------------------------------------------ network
    def wifi(self):
        _, radio = run(["nmcli", "radio", "wifi"])
        enabled = radio.strip() == "enabled"
        nets = {}
        if enabled:
            _, lst = run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "auto"], timeout=15)
            for line in lst.splitlines():
                parts = re.split(r"(?<!\\):", line)
                if len(parts) < 4 or not parts[1]:
                    continue
                ssid = parts[1].replace("\\:", ":")
                n = {"ssid": ssid, "signal": int(parts[2] or 0), "secure": bool(parts[3] and parts[3] != "--"),
                     "active": parts[0] == "*"}
                if ssid not in nets or n["active"] or n["signal"] > nets[ssid]["signal"]:
                    nets[ssid] = n
        _, saved = run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
        saved_wifi = {l.rsplit(":", 1)[0].replace("\\:", ":") for l in saved.splitlines() if l.endswith(":802-11-wireless")}
        for n in nets.values():
            n["saved"] = n["ssid"] in saved_wifi
        _, ap = run(["nmcli", "radio", "all"])
        return {"available": bool(radio), "enabled": enabled,
                "networks": sorted(nets.values(), key=lambda n: (not n["active"], -n["signal"])),
                "airplane": ap.count("disabled") >= 2 if ap else False}

    def wifi_power(self, on):
        run(["nmcli", "radio", "wifi", "on" if on else "off"], check=True)

    def wifi_connect(self, ssid, password=None):
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
        run(cmd, timeout=45, check=True)

    def wifi_do(self, action, ssid):
        if action == "disconnect":
            run(["nmcli", "connection", "down", "id", ssid], timeout=20, check=True)
        elif action == "forget":
            run(["nmcli", "connection", "delete", "id", ssid], timeout=20, check=True)
        elif action == "connect":
            run(["nmcli", "connection", "up", "id", ssid], timeout=45, check=True)

    def set_airplane(self, on):
        env = dict(os.environ, SWAYNC_TOGGLE_STATE="true" if on else "false")
        subprocess.run(["dantevera-quick", "airplane-set"], env=env, capture_output=True, timeout=10)

    def tailscale(self):
        if not have("tailscale"):
            return None
        return run(["tailscale", "status"], 5)[0] == 0

    # ------------------------------------------------------------ look
    def themes(self):
        names = []
        for f in sorted(THEMES.glob("*")):
            m = re.search(r'^NAME="?([^"\n]+)', read(f), re.M)
            a = re.search(r'^ACCENT="?#?([0-9A-Fa-f]{6})', read(f), re.M)
            names.append({"id": f.name, "name": m[1] if m else f.name, "color": "#" + (a[1] if a else "E0301E")})
        return names

    def theme(self):
        return read(CFG / "dantevera" / "theme").strip() or "signal-red"

    def set_theme(self, name):
        run(["dantevera-theme", name], timeout=20, check=True)

    def wallpapers(self):
        """DanteVera's pictures first, then yours (Pictures/Wallpapers), then the rest. One size per picture."""
        found, seen = [], set()

        def add(f):
            key = re.sub(r"[-_]?\d{3,4}x\d{3,4}", "", str(f.parent.parent.parent) if "contents/images" in str(f) else str(f))
            if "contents/images" in str(f):
                key += re.sub(r"\d{3,4}x\d{3,4}", "", f.name)  # classic-… and the plain set stay separate
            if key not in seen:
                seen.add(key)
                found.append(str(f))

        def pictures(d):
            if not d.is_dir():
                return []
            pics = [f for f in d.rglob("*") if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                    and f.is_file() and f.stat().st_size < 40_000_000]
            # biggest size of each set first, so the 4K version is the one kept
            return sorted(pics, key=lambda f: (str(f.parent), -int((re.search(r"(\d{3,4})x", f.name) or [0, 0])[1]), f.name))

        for f in pictures(Path("/usr/share/wallpapers/DanteVera")) + pictures(HOME / "Pictures" / "Wallpapers"):
            add(f)
        for d in (Path("/usr/share/wallpapers"), Path("/usr/share/backgrounds")):
            for f in pictures(d):
                if "/DanteVera/" not in str(f):
                    add(f)
            if len(found) > 60:
                break
        return found[:60]

    def wallpaper(self):
        return read(CFG / "dantevera" / "wallpaper").strip()

    def set_wallpaper(self, path):
        if not os.path.isfile(path):
            raise RuntimeError("That picture isn't there any more")
        # Saved straight away, so Settings shows the new choice and the desktop sees it at once;
        # dantevera-wallpaper then sets it everywhere else.
        saved = CFG / "dantevera" / "wallpaper"
        try:
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_text(path + "\n")
        except OSError:
            pass
        spawn("dantevera-wallpaper", path)

    def pick_picture(self):
        if not have("zenity"):
            raise RuntimeError("Put pictures in Pictures/Wallpapers and they show up here")
        code, out = run(["zenity", "--file-selection", "--title=Choose a picture",
                         "--file-filter=Pictures | *.png *.jpg *.jpeg *.webp"], timeout=600)
        return out if code == 0 and out else None

    # ------------------------------------------------------------ apps
    def installed(self):
        return [{"id": a["id"], "name": a["name"], "comment": a["comment"], "icon": a["icon"], "path": a["path"]}
                for a in desktopapps.apps()]

    def uninstall(self, app_id):
        app = next((a for a in desktopapps.apps() if a["id"] == app_id), None)
        if not app:
            raise RuntimeError("App not found")
        path = app["path"]
        from . import wineapps
        if wineapps.kind(app):  # Windows programs: their own uninstaller, through Wine
            return wineapps.uninstall(app)
        if "flatpak" in path:
            ref = app_id[:-8] if app_id.endswith(".desktop") else app_id
            subprocess.Popen(["dantevera-task", "flatpak-remove", ref], start_new_session=True)
            return
        code, owner = run(["dpkg-query", "-S", path])
        pkg = owner.split(":", 1)[0] if code == 0 else ""
        if not pkg or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", pkg):
            raise RuntimeError("This app wasn't installed as a package, so it can't be removed here")
        if pkg.startswith("dantevera") or pkg in ("hyprland", "waybar", "thunar"):
            raise RuntimeError("This is part of DanteVera and can't be removed")
        subprocess.Popen(["dantevera-task", "remove", pkg], start_new_session=True)

    def defaults(self):
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio
        except (ImportError, ValueError):
            return []
        out = []
        for kind, label, mime in DEFAULT_KINDS:
            cur = Gio.AppInfo.get_default_for_type(mime, False)
            opts = [{"id": a.get_id(), "name": a.get_display_name()} for a in Gio.AppInfo.get_all_for_type(mime) if a.should_show()]
            out.append({"kind": kind, "label": label, "current": cur.get_id() if cur else None, "options": opts})
        return out

    def set_default_app(self, kind, app_id):
        if not re.fullmatch(r"[\w.+-]+\.desktop", app_id):
            raise RuntimeError("Bad app")
        mimes = KIND_MIMES.get(kind) or [m for k, _l, m in DEFAULT_KINDS if k == kind]
        run(["xdg-mime", "default", app_id, *mimes], check=True)
        if kind == "browser" and have("xdg-settings"):
            run(["xdg-settings", "set", "default-web-browser", app_id])

    # ------------------------------------------------------------ time
    def time(self):
        _, out = run(["timedatectl", "show"])
        kv = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
        return {"zone": kv.get("Timezone", "UTC"), "ntp": kv.get("NTP") == "yes", "now": time.strftime("%H:%M · %A %-d %B")}

    def timezones(self):
        _, out = run(["timedatectl", "list-timezones"])
        return out.splitlines()

    def set_timezone(self, zone):
        if zone not in self.timezones():
            raise RuntimeError("Unknown time zone")
        run(["timedatectl", "set-timezone", zone], timeout=60, check=True)

    def set_ntp(self, on):
        run(["timedatectl", "set-ntp", "true" if on else "false"], timeout=60, check=True)

    # ------------------------------------------------------------ backup (Déjà Dup)
    def backup(self):
        _, last = run(["gsettings", "get", "org.gnome.DejaDup", "last-backup"])
        _, auto = run(["gsettings", "get", "org.gnome.DejaDup", "periodic"])
        last = last.strip("'")
        if last:
            last = last.replace("T", " ")[:16]
        return {"last": last, "auto": auto == "true"}

    def set_backup_auto(self, on):
        run(["gsettings", "set", "org.gnome.DejaDup", "periodic", "true" if on else "false"], check=True)

    # ------------------------------------------------------------ updates / security
    def updates(self, check=False):
        _, n = run(["dantevera-updates", "--check" if check else "--count"], timeout=360 if check else 90)
        changes = read("/usr/share/dantevera/CHANGES.md")
        return {"waiting": int(n) if n.isdigit() else 0, "changes": changes,
                "source_ok": os.path.exists("/etc/apt/sources.list.d/dantevera.sources")}

    def firewall(self):
        return "ENABLED=yes" in read("/etc/ufw/ufw.conf")

    def snapshots(self):
        return '"btrfs_mode" : "true"' in read("/etc/timeshift/timeshift.json")

    def auto_updates(self):
        return 'Unattended-Upgrade "1"' in read("/etc/apt/apt.conf.d/20dantevera-periodic")

    def has_pin(self):
        import pwd
        return os.path.exists(f"/etc/dantevera/pin/{pwd.getpwuid(os.getuid()).pw_name}")

    def set_pin(self, pin):
        """Asks for your password (pkexec), then stores the PIN hashed. pin=None removes it."""
        if pin is not None and not (str(pin).isdigit() and 4 <= len(str(pin)) <= 12):
            raise RuntimeError("A PIN is 4 to 12 digits")
        cmd = ["pkexec", "/usr/lib/dantevera/set-pin", "set" if pin else "remove"]
        try:
            r = subprocess.run(cmd, input=(str(pin) + "\n") if pin else "", capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Timed out waiting for your password")
        if r.returncode == 126:
            raise RuntimeError("Cancelled")
        if r.returncode:
            raise RuntimeError((r.stderr.strip().splitlines() or ["Couldn't save the PIN"])[-1])

    def fingerprint(self):
        if not have("fprintd-list"):
            return False
        out = run(["fprintd-list", os.environ.get("USER", "")], 5)[1].lower()
        return "finger" in out and "no fingers" not in out


class FakeSys(Sys):
    """A pretend laptop for testing the Settings app in a browser."""

    def __init__(self):
        self.s = {"bright": 70, "night": False, "vol": 45, "muted": False, "ivol": 80, "sink": "48", "source": "49",
                  "dnd": False, "profile": "balanced", "idle": {"lock": 10, "screen": 15, "sleep": 0},
                  "bt": True, "bt_conn": {"AA:BB:CC:11:22:33": True, "AA:BB:CC:44:55:66": False}, "wifi": True,
                  "active": "Home-5G", "air": False, "theme": "signal-red", "wall": "/usr/share/wallpapers/DanteVera/contents/images/3840x2160.png",
                  "zone": "America/Los_Angeles", "ntp": True, "hostname": "lab-laptop", "mon": {}, "desk": dict(desk.DEFAULTS, titlebars=False),
                  "defaults": {"browser": "firefox-esr.desktop", "files": "thunar.desktop", "images": "ristretto.desktop",
                               "video": "vlc.desktop", "music": "vlc.desktop", "pdf": "org.gnome.Papers.desktop", "text": "org.gnome.TextEditor.desktop"}}

    def monitors(self):
        o = self.s["mon"].get("eDP-1", {})
        mode = o.get("mode", "2880x1920@60")
        w, h = (int(v) for v in mode.split("@")[0].split("x"))
        return [{"name": "eDP-1", "desc": "Built-in display", "width": w, "height": h, "refresh": 60, "scale": 2,
                 "transform": o.get("transform", 0), "modes": ["2880x1920@60", "2560x1600@60", "1920x1280@60", "1440x960@60"], "disabled": False}]

    def set_monitor(self, name, **changes):
        check_monitor(changes)
        self.s["mon"].setdefault(name, {}).update({k: v for k, v in changes.items() if v is not None})

    def brightness(self): return self.s["bright"]
    def set_brightness(self, pct): self.s["bright"] = int(pct)
    def night(self): return self.s["night"]
    def set_night(self, on): self.s["night"] = on

    def audio(self):
        sinks = [{"id": "48", "name": "Speakers (built-in)", "default": self.s["sink"] == "48"},
                 {"id": "50", "name": "Headphones (Bluetooth)", "default": self.s["sink"] == "50"}]
        sources = [{"id": "49", "name": "Microphone array", "default": True}]
        return {"sinks": sinks, "sources": sources, "volume": self.s["vol"], "muted": self.s["muted"], "in_volume": self.s["ivol"], "in_muted": False}

    def set_default(self, node): self.s["sink"] = str(node)

    def set_volume(self, pct, source=False): self.s["ivol" if source else "vol"] = int(pct)
    def set_mute(self, on, source=False): self.s["muted"] = on
    def dnd(self): return self.s["dnd"]
    def set_dnd(self, on): self.s["dnd"] = on
    def battery(self): return {"percent": 83, "status": "Discharging"}
    def power_profile(self): return self.s["profile"], ["power-saver", "balanced", "performance"]
    def set_power_profile(self, p): self.s["profile"] = p
    def idle(self): return dict(self.s["idle"])
    def set_idle(self, key, minutes): self.s["idle"][key] = int(minutes)

    def storage(self):
        return [{"label": "System", "path": "/", "total": 120e9, "used": 21e9},
                {"label": "Shared with Windows", "path": "/mnt/Shared", "total": 30e9, "used": 4.2e9}]

    def about(self):
        return {"hostname": self.s["hostname"], "device": "Example Laptop 13", "cpu": "Intel(R) Core(TM) i7 CPU",
                "ram_gb": 16, "gpus": ["Intel Corporation UHD Graphics 620", "NVIDIA Corporation GP107M [GeForce GTX 1050 Mobile]"],
                "kernel": "6.12.48+deb13-amd64", "version": "1.0.9", "windows": "/dev/nvme0n1p1@/EFI/Microsoft/Boot/bootmgfw.efi"}

    def set_hostname(self, name):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}", name):
            raise RuntimeError("Use letters, numbers and dashes (no spaces)")
        self.s["hostname"] = name

    def bt(self):
        names = {"AA:BB:CC:11:22:33": ("Surface Pen", "input-tablet"), "AA:BB:CC:44:55:66": ("WH-1000XM4", "audio-headphones")}
        return {"available": True, "powered": self.s["bt"],
                "devices": [{"mac": m, "name": names[m][0], "kind": names[m][1], "connected": c} for m, c in self.s["bt_conn"].items()] if self.s["bt"] else []}

    def bt_power(self, on): self.s["bt"] = on

    def bt_scan(self, seconds=8):
        time.sleep(1.5)
        return [{"mac": "AA:BB:CC:77:88:99", "name": "Xbox Wireless Controller"}, {"mac": "AA:BB:CC:00:11:22", "name": "MX Master 3"}]

    def bt_do(self, action, mac):
        time.sleep(0.6)
        if action == "remove":
            self.s["bt_conn"].pop(mac, None)
        else:
            self.s["bt_conn"][mac] = action in ("connect", "pair")

    def wifi(self):
        nets = [("Home-5G", 92, True), ("Home", 80, True), ("Neighbors", 54, True), ("CoffeeShop Guest", 38, False)]
        return {"available": True, "enabled": self.s["wifi"], "airplane": self.s["air"],
                "networks": [{"ssid": n, "signal": sg, "secure": sec, "active": n == self.s["active"], "saved": n in ("Home-5G", "Home")}
                             for n, sg, sec in nets] if self.s["wifi"] else []}

    def wifi_power(self, on): self.s["wifi"] = on

    def wifi_connect(self, ssid, password=None):
        time.sleep(1)
        if ssid == "Neighbors" and password != "letmein":
            raise RuntimeError("Wrong password")
        self.s["active"] = ssid

    def wifi_do(self, action, ssid):
        self.s["active"] = ssid if action == "connect" else (None if self.s["active"] == ssid else self.s["active"])

    def set_airplane(self, on):
        self.s["air"] = on
        self.s["wifi"] = not on

    def tailscale(self): return None

    def themes(self):
        return [{"id": "signal-red", "name": "Signal Red", "color": "#E0301E"}, {"id": "amber-forge", "name": "Amber Forge", "color": "#F2A900"},
                {"id": "ice-lab", "name": "Ice Lab", "color": "#4FB3E8"}]

    def theme(self): return self.s["theme"]
    def set_theme(self, name): self.s["theme"] = name
    def wallpapers(self): return ["/usr/share/wallpapers/DanteVera/contents/images/3840x2160.png", "/usr/share/backgrounds/grid.png", "/usr/share/backgrounds/dusk.jpg"]
    def wallpaper(self): return self.s["wall"]
    def set_wallpaper(self, path): self.s["wall"] = path
    def pick_picture(self): return None

    def installed(self):
        from .start import FAKE_APPS
        return [{"id": i, "name": n, "comment": c, "icon": None, "path": ""} for i, n, c in FAKE_APPS]

    def uninstall(self, app_id):
        if app_id.startswith("dantevera"):
            raise RuntimeError("This is part of DanteVera and can't be removed")

    def defaults(self):
        opts = {"browser": [("firefox-esr.desktop", "Firefox ESR"), ("chromium.desktop", "Chromium")],
                "files": [("thunar.desktop", "Files")], "images": [("ristretto.desktop", "Image viewer"), ("org.inkscape.Inkscape.desktop", "Inkscape")],
                "video": [("vlc.desktop", "VLC"), ("mpv.desktop", "mpv")], "music": [("vlc.desktop", "VLC")],
                "pdf": [("org.gnome.Papers.desktop", "Papers"), ("firefox-esr.desktop", "Firefox ESR")],
                "text": [("org.gnome.TextEditor.desktop", "Text Editor"), ("code.desktop", "VS Code")]}
        return [{"kind": k, "label": l, "current": self.s["defaults"][k], "options": [{"id": i, "name": n} for i, n in opts[k]]}
                for k, l, _m in DEFAULT_KINDS]

    def set_default_app(self, kind, app_id): self.s["defaults"][kind] = app_id
    def time(self): return {"zone": self.s["zone"], "ntp": self.s["ntp"], "now": time.strftime("%H:%M · %A %-d %B")}
    def timezones(self): return ["America/Chicago", "America/Denver", "America/Los_Angeles", "America/New_York", "Europe/London", "UTC"]
    def set_timezone(self, zone): self.s["zone"] = zone
    def set_ntp(self, on): self.s["ntp"] = on
    def updates(self, check=False): return {"source_ok": True, "waiting": 3, "changes": read(Path(__file__).resolve().parents[5] / "packaging/CHANGES.md") or "## Update 3\n- Settings app"}
    def firewall(self): return True
    def snapshots(self): return True
    def auto_updates(self): return True
    def fingerprint(self): return False
    def backup(self): return {"last": self.s.get("bk_last", ""), "auto": self.s.get("bk_auto", False)}
    def set_backup_auto(self, on): self.s["bk_auto"] = on
    def has_pin(self): return bool(self.s.get("pin"))

    def set_pin(self, pin):
        if pin is not None and not (str(pin).isdigit() and 4 <= len(str(pin)) <= 12):
            raise RuntimeError("A PIN is 4 to 12 digits")
        self.s["pin"] = pin


# Desktop settings (desk.py) go through these so the browser demo never touches real files.
def _desk_get(self):
    return desk.load()


def _desk_set(self, key, value):
    return desk.set_value(key, value)


def _fake_desk_get(self):
    return dict(self.s["desk"])


def _fake_desk_set(self, key, value):
    self.s["desk"][key] = value
    return dict(self.s["desk"])


Sys.desk_get, Sys.desk_set = _desk_get, _desk_set
FakeSys.desk_get, FakeSys.desk_set = _fake_desk_get, _fake_desk_set
