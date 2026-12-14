"""The STATS pop-up (click STATS on the taskbar): CPU and the busiest programs, memory, disk,
temperatures and graphics card, network, Bluetooth, the glove and Tailscale. Refreshed while open.
DV_FAKE=1 shows made-up numbers (for testing in a browser)."""
import json
import os
import random
import re
import shutil
import subprocess
import time
from pathlib import Path


def _run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _cpu_times():
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return sum(v), idle


class StatsBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None
        self._last = None
        self._slow, self._slow_at = {}, 0.0

    # ---- fast numbers (every refresh) ---------------------------------------------------------
    def _cpu(self):
        total, idle = _cpu_times()
        pct = 0.0
        if self._last:
            dt, di = total - self._last[0], idle - self._last[1]
            pct = 100.0 * (dt - di) / dt if dt > 0 else 0.0
        self._last = (total, idle)
        top = []
        for line in _run(["ps", "-eo", "comm=,%cpu=", "--sort=-%cpu"]).splitlines()[:4]:
            name, _, val = line.rstrip().rpartition(" ")
            if name.strip() and name.strip() not in ("ps",):
                top.append({"name": name.strip(), "pct": float(val or 0) / (os.cpu_count() or 1)})
        return {"pct": round(pct, 1), "cores": os.cpu_count(), "top": top[:3],
                "load": round(os.getloadavg()[0], 2)}

    def _mem(self):
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0]) * 1024
        total, avail = info["MemTotal"], info.get("MemAvailable", info["MemFree"])
        return {"used": total - avail, "total": total, "swap_used": info.get("SwapTotal", 0) - info.get("SwapFree", 0),
                "swap_total": info.get("SwapTotal", 0)}

    def _temps(self):
        best = {}
        for hw in Path("/sys/class/hwmon").glob("hwmon*"):
            try:
                name = (hw / "name").read_text().strip()
            except OSError:
                continue
            vals = []
            for t in hw.glob("temp*_input"):
                try:
                    vals.append(int(t.read_text()) / 1000)
                except (OSError, ValueError):
                    pass
            if vals:
                best[name] = max(vals)
        cpu = next((best[k] for k in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz") if k in best), None)
        return {"cpu": round(cpu) if cpu else None}

    def _gpu(self):
        if not shutil.which("nvidia-smi"):
            return None
        out = _run(["nvidia-smi", "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
                     "--format=csv,noheader,nounits"]).strip().splitlines()
        if not out:
            return None
        p = [x.strip() for x in out[0].split(",")]
        try:
            return {"name": p[0], "pct": int(p[1]), "temp": int(p[2]), "vram_used": int(p[3]), "vram_total": int(p[4])}
        except (ValueError, IndexError):
            return None

    # ---- slower things (every 10 s) -----------------------------------------------------------
    def _network(self):
        out = _run(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION,DEVICE", "device"])
        conn = None
        for line in out.splitlines():
            typ, state, name, dev = (line.split(":") + ["", "", "", ""])[:4]
            if state == "connected" and typ in ("wifi", "ethernet"):
                conn = {"type": typ, "name": name, "device": dev}
                break
        if conn and conn["type"] == "wifi":
            for line in _run(["nmcli", "-t", "-f", "IN-USE,SIGNAL", "device", "wifi", "list", "--rescan", "no"]).splitlines():
                if line.startswith("*:"):
                    conn["signal"] = int(line.split(":")[1] or 0)
        if conn:
            addr = _run(["ip", "-4", "-o", "addr", "show", "dev", conn["device"]])
            m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", addr)
            conn["ip"] = m.group(1) if m else ""
        return conn

    def _bluetooth(self):
        if not shutil.which("bluetoothctl"):
            return None
        on = "Powered: yes" in _run(["bluetoothctl", "show"])
        names = []
        if on:
            for line in _run(["bluetoothctl", "devices", "Connected"]).splitlines():
                parts = line.split(" ", 2)
                if len(parts) == 3:
                    names.append(parts[2])
        return {"on": on, "connected": names}

    def _json_status(self, cmd):
        try:
            return json.loads(_run(cmd, timeout=5) or "{}")
        except ValueError:
            return {}

    def _slow_parts(self):
        if time.time() - self._slow_at < 10 and self._slow:
            return self._slow
        du = shutil.disk_usage("/")
        glove = self._json_status(["dantevera-glove", "--status"]) if shutil.which("dantevera-glove") else {}
        ts = self._json_status(["dantevera-quick", "tailscale-waybar"]) if shutil.which("tailscale") else {}
        up = float(open("/proc/uptime").read().split()[0])
        self._slow = {"disk": {"used": du.used, "total": du.total}, "net": self._network(), "bt": self._bluetooth(),
                      "glove": {"text": re.sub(r"<[^>]+>", "", glove.get("text", "")).strip(), "tip": glove.get("tooltip", ""),
                                "cls": glove.get("class", "")} if glove else None,
                      "tailscale": {"text": re.sub(r"<[^>]+>", "", ts.get("text", "")).strip(), "tip": ts.get("tooltip", ""),
                                    "cls": ts.get("class", "")} if ts else None,
                      "uptime": int(up)}
        self._slow_at = time.time()
        return self._slow

    def rpc_read(self):
        if self.fake:
            return self._fake()
        return {"cpu": self._cpu(), "mem": self._mem(), "temps": self._temps(), "gpu": self._gpu(), **self._slow_parts()}

    def rpc_open(self, what):
        cmds = {"taskman": ["dantevera-taskman"], "wifi": ["dantevera-settings", "wifi"], "bluetooth": ["dantevera-settings", "bluetooth"],
                "storage": ["dantevera-settings", "storage"], "glove": ["dantevera-glove-studio"], "tailscale": ["dantevera-quick", "tailscale-toggle"]}
        if what not in cmds:
            raise ValueError("Unknown")
        if not self.fake:
            subprocess.Popen(cmds[what], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}

    def _fake(self):
        g = 1024 ** 3
        return {"cpu": {"pct": round(random.uniform(8, 35), 1), "cores": 4, "load": 0.8,
                        "top": [{"name": "firefox-esr", "pct": 12.4}, {"name": "Hyprland", "pct": 3.1}, {"name": "waybar", "pct": 0.9}]},
                "mem": {"used": 5.1 * g, "total": 7.6 * g, "swap_used": 0.3 * g, "swap_total": 4 * g},
                "temps": {"cpu": random.randint(48, 61)},
                "gpu": {"name": "NVIDIA GeForce RTX 3060", "pct": random.randint(2, 40), "temp": 46, "vram_used": 1800, "vram_total": 12288},
                "disk": {"used": 21.4 * g, "total": 27.2 * g},
                "net": {"type": "wifi", "name": "Home WiFi", "signal": 72, "ip": "192.168.1.42", "device": "wlp1s0"},
                "bt": {"on": True, "connected": ["DanteVera Glove"]},
                "glove": {"text": "GLOVE ●", "tip": "Connected · battery 81%", "cls": "on"},
                "tailscale": {"text": "TS", "tip": "Tailscale is off", "cls": "off"}, "uptime": 13 * 3600 + 420}
