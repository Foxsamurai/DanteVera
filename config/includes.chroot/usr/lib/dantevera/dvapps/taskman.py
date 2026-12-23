"""Task Manager (Ctrl + Shift + Esc), like Windows': which apps are using the computer, End task,
live performance, and the apps that start when you sign in. Reads /proc directly (no extra
packages). DV_FAKE=1 shows a pretend computer."""
import os
import random
import re
import signal
import threading
import time
from pathlib import Path

from . import desk, desktopapps

HOME = Path.home()
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "autostart"
TICK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
NCPU = os.cpu_count() or 1


def _read(p):
    try:
        with open(p) as f:
            return f.read()
    except OSError:
        return ""


def processes():
    """pid → {ppid, name, cmd, uid, ticks, rss}."""
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        stat = _read(f"/proc/{d}/stat")
        if not stat:
            continue
        try:
            name = stat[stat.index("(") + 1:stat.rindex(")")]
            f = stat[stat.rindex(")") + 2:].split()
            ppid, ticks, rss = int(f[1]), int(f[11]) + int(f[12]), int(f[21]) * PAGE
        except (ValueError, IndexError):
            continue
        try:
            uid = os.stat(f"/proc/{d}").st_uid
        except OSError:
            continue
        cmd = _read(f"/proc/{d}/cmdline").replace("\0", " ").strip()
        out[int(d)] = {"ppid": ppid, "name": name, "cmd": cmd, "uid": uid, "ticks": ticks, "rss": rss}
    return out


def cpu_total():
    parts = _read("/proc/stat").splitlines()[0].split()[1:]
    vals = [int(x) for x in parts]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return sum(vals), idle


def cpu_cores():
    cores = []
    for line in _read("/proc/stat").splitlines()[1:]:
        if not line.startswith("cpu"):
            break
        vals = [int(x) for x in line.split()[1:]]
        cores.append((sum(vals), vals[3] + (vals[4] if len(vals) > 4 else 0)))
    return cores


def meminfo():
    m = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        m[k] = int(v.split()[0]) * 1024 if v.split() else 0
    return m


def net_bytes():
    rx = tx = 0
    for line in _read("/proc/net/dev").splitlines()[2:]:
        name, _, rest = line.partition(":")
        if name.strip() == "lo":
            continue
        f = rest.split()
        if len(f) >= 9:
            rx, tx = rx + int(f[0]), tx + int(f[8])
    return rx, tx


def disk_bytes():
    """Bytes read and written on whole drives (not partitions, loops or zram)."""
    import re
    rd = wr = 0
    for line in _read("/proc/diskstats").splitlines():
        f = line.split()
        if len(f) >= 10 and re.fullmatch(r"(sd[a-z]+|vd[a-z]+|hd[a-z]+|nvme\d+n\d+|mmcblk\d+)", f[2]):
            rd, wr = rd + int(f[5]) * 512, wr + int(f[9]) * 512
    return rd, wr


class _Handle:
    """One process, by a pidfd when the system has them (signals then can't reach a newer process
    that got the same number), else by its number plus start time."""

    def __init__(self, pid):
        self.pid, self.fd = pid, None
        try:
            self.fd = os.pidfd_open(pid)
        except (AttributeError, OSError):
            pass
        self.start = _start_time(pid)

    def send(self, sig):
        try:
            if self.fd is not None:
                signal.pidfd_send_signal(self.fd, sig)
            elif self.start is not None and _start_time(self.pid) == self.start:
                os.kill(self.pid, sig)
        except (OSError, AttributeError):
            pass

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def _start_time(pid):
    stat = _read(f"/proc/{pid}/stat")
    try:
        return int(stat[stat.rindex(")") + 2:].split()[19])
    except (ValueError, IndexError):
        return None


class TaskManBackend:
    KILL_AFTER = 3   # seconds before a process that didn't close is forced

    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None
        self.uid = os.getuid()
        self._last = None          # (time, {pid: ticks}, cpu_total, cores, net, disk)
        self._lock = threading.Lock()
        self._names = None

    # ------------------------------------------------------------ app names
    def _app_names(self):
        """Window class → friendly app name and icon, from the installed apps."""
        if self._names is None:
            names = {}
            for a in desktopapps.apps():
                stem = a["id"][:-8] if a["id"].endswith(".desktop") else a["id"]
                info = {"name": a["name"], "icon": a["icon"]}
                names[stem.lower()] = info
                names[stem.split(".")[-1].lower()] = info
                entry = desktopapps._parse(Path(a["path"]))
                if entry.get("StartupWMClass"):
                    names[entry["StartupWMClass"].lower()] = info
            self._names = names
        return self._names

    # ------------------------------------------------------------ snapshot
    def rpc_snapshot(self):
        return self._fake() if self.fake else self._real()

    def _real(self):
        with self._lock:
            now = time.monotonic()
            procs = processes()
            total, idle = cpu_total()
            cores = cpu_cores()
            net, dsk = net_bytes(), disk_bytes()
            last = self._last
            self._last = (now, {p: v["ticks"] for p, v in procs.items()}, (total, idle), cores, net, dsk)
        dt = (now - last[0]) if last else 0
        for pid, p in procs.items():
            prev = last[1].get(pid) if last else None
            p["cpu"] = round(100 * (p["ticks"] - prev) / TICK / dt / NCPU, 1) if (prev is not None and dt > 0) else 0.0

        # Windows: which process tree belongs to which app
        windows = {}
        for c in desk.hypr_json("clients") or []:
            if c.get("pid", -1) > 0:
                windows.setdefault(c["pid"], []).append(c)
        names = self._app_names()

        def owner(pid):
            seen = 0
            while pid in procs and seen < 64:
                if pid in windows:
                    return pid
                pid = procs[pid]["ppid"]
                seen += 1
            return None

        apps, background = {}, []
        for pid, p in procs.items():
            if p["uid"] != self.uid:
                continue
            o = owner(pid)
            if o is not None:
                a = apps.setdefault(o, {"pid": o, "cpu": 0.0, "mem": 0, "count": 0, "windows": windows[o]})
                a["cpu"] += p["cpu"]
                a["mem"] += p["rss"]
                a["count"] += 1
            elif p["rss"] > 0:
                background.append({"pid": pid, "name": p["name"], "cmd": p["cmd"][:120], "cpu": p["cpu"], "mem": p["rss"]})
        app_list = []
        for o, a in apps.items():
            w = a["windows"][0]
            cls = (w.get("class") or w.get("initialClass") or "").lower()
            info = names.get(cls) or names.get(cls.split(".")[-1]) or {}
            app_list.append({"pid": o, "name": info.get("name") or w.get("class") or procs[o]["name"],
                             "title": w.get("title", ""), "icon": desktopapps.icon_data_uri(info.get("icon")) if info.get("icon") else None,
                             "cpu": round(a["cpu"], 1), "mem": a["mem"], "count": a["count"], "windows": len(a["windows"]),
                             "address": w.get("address")})
        app_list.sort(key=lambda a: -a["mem"])
        background.sort(key=lambda b: (-b["cpu"], -b["mem"]))

        m = meminfo()
        perf = {"cpu": 0, "cores": [], "mem_used": m.get("MemTotal", 0) - m.get("MemAvailable", 0), "mem_total": m.get("MemTotal", 0),
                "swap_used": m.get("SwapTotal", 0) - m.get("SwapFree", 0), "swap_total": m.get("SwapTotal", 0),
                "net_rx": 0, "net_tx": 0, "disk_r": 0, "disk_w": 0, "uptime": int(float(_read("/proc/uptime").split()[0] or 0)),
                "procs": len(procs), "ncpu": NCPU, "cpu_name": self._cpu_name()}
        if last and dt > 0:
            dtot, didle = total - last[2][0], idle - last[2][1]
            perf["cpu"] = round(100 * (dtot - didle) / dtot, 1) if dtot else 0
            perf["cores"] = [round(100 * ((t - pt) - (i - pi)) / (t - pt), 0) if t - pt else 0
                             for (t, i), (pt, pi) in zip(cores, last[3])]
            perf["net_rx"], perf["net_tx"] = (net[0] - last[4][0]) / dt, (net[1] - last[4][1]) / dt
            perf["disk_r"], perf["disk_w"] = (dsk[0] - last[5][0]) / dt, (dsk[1] - last[5][1]) / dt
        return {"apps": app_list, "background": background[:80], "perf": perf}

    def _cpu_name(self):
        for line in _read("/proc/cpuinfo").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
        return "Processor"

    def _fake(self):
        r = random.random
        apps = [{"pid": 101, "name": "Firefox ESR", "title": "ESP32-S3 · Get started", "icon": None, "cpu": round(4 + r() * 8, 1), "mem": 1.4e9, "count": 9, "windows": 1, "address": "0x1"},
                {"pid": 102, "name": "Files", "title": "Home", "icon": None, "cpu": 0.2, "mem": 9.8e7, "count": 1, "windows": 1, "address": "0x2"},
                {"pid": 103, "name": "Terminal", "title": "user@laptop: ~", "icon": None, "cpu": 0.0, "mem": 4.1e7, "count": 2, "windows": 1, "address": "0x3"},
                {"pid": 104, "name": "Vera", "title": "Vera", "icon": None, "cpu": round(r() * 30, 1), "mem": 3.9e9, "count": 4, "windows": 1, "address": "0x4"}]
        bg = [{"pid": 201, "name": "waybar", "cmd": "waybar", "cpu": 0.4, "mem": 6.0e7}, {"pid": 202, "name": "ollama", "cmd": "ollama serve", "cpu": round(r() * 25, 1), "mem": 2.2e9},
              {"pid": 203, "name": "pipewire", "cmd": "/usr/bin/pipewire", "cpu": 0.3, "mem": 2.0e7}]
        perf = {"cpu": round(10 + r() * 30, 1), "cores": [round(r() * 60) for _ in range(8)], "mem_used": 9.1e9, "mem_total": 16e9,
                "swap_used": 2.0e8, "swap_total": 8e9, "net_rx": r() * 2e6, "net_tx": r() * 2e5, "disk_r": r() * 5e6, "disk_w": r() * 1e6,
                "uptime": 12345, "procs": 312, "ncpu": 8, "cpu_name": "Intel(R) Core(TM) i7-8650U CPU @ 1.90GHz"}
        return {"apps": apps, "background": bg, "perf": perf}

    # ------------------------------------------------------------ End task
    def rpc_end(self, pid, tree=True):
        """End an app (its whole process tree) or a single background process. Your own only."""
        if self.fake:
            return {"ok": True}
        pid = int(pid)
        procs = processes()
        if pid not in procs or procs[pid]["uid"] != self.uid:
            raise RuntimeError("That isn't one of your apps")
        targets = [pid]
        if tree:
            kids = {}
            for p, v in procs.items():
                kids.setdefault(v["ppid"], []).append(p)
            i = 0
            while i < len(targets):
                targets += kids.get(targets[i], [])
                i += 1
        targets = [t for t in targets if procs.get(t, {}).get("uid") == self.uid]
        # Hold on to each process itself, not just its number: if one closes in the next 3 seconds,
        # its number can be given to a new program, which must not be force-closed by mistake.
        handles = [_Handle(t) for t in targets]
        for h in handles:
            h.send(signal.SIGTERM)

        def finish():  # like Windows: whatever doesn't close within 3 seconds is forced
            time.sleep(self.KILL_AFTER)
            for h in handles:
                h.send(signal.SIGKILL)
                h.close()
            self.emit("changed", {})
        threading.Thread(target=finish, daemon=True).start()
        return {"ok": True, "count": len(targets)}

    def rpc_switch(self, address):
        if not address:
            return {"ok": True}
        if not re.fullmatch(r"(0x)?[0-9a-fA-F]{1,16}", str(address)):
            raise RuntimeError("Bad window")
        if not self.fake:
            desk.hypr(f"dispatch focuswindow address:{address}")
        return {"ok": True}

    # ------------------------------------------------------------ Startup apps
    def rpc_startup(self):
        if self.fake:
            return [{"id": "discord.desktop", "name": "Discord", "comment": "Voice and text chat", "on": True},
                    {"id": "steam.desktop", "name": "Steam", "comment": "Games", "on": False}]
        out = []
        for f in sorted(AUTOSTART.glob("*.desktop")) if AUTOSTART.is_dir() else []:
            e = desktopapps._parse(f)
            if e.get("Type", "Application") != "Application":
                continue
            out.append({"id": f.name, "name": e.get("Name", f.stem), "comment": e.get("Comment", ""),
                        "on": e.get("Hidden") != "true" and e.get("X-GNOME-Autostart-enabled", "true") != "false"})
        return out

    def rpc_set_startup(self, id, on):
        if self.fake:
            return self.rpc_startup()
        f = AUTOSTART / Path(id).name
        if not f.exists() or f.suffix != ".desktop":
            raise RuntimeError("Startup app not found")
        lines = [l for l in f.read_text(errors="replace").splitlines() if not l.startswith("Hidden=")]
        out, done = [], False
        for l in lines:
            out.append(l)
            if l.strip() == "[Desktop Entry]" and not done:
                out.append("Hidden=" + ("false" if on else "true"))
                done = True
        f.write_text("\n".join(out) + "\n")
        return self.rpc_startup()
