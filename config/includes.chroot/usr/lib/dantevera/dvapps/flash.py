"""Flash Station backend: find boards, identify the chip, flash firmware with esptool,
and a serial monitor.

DV_FAKE=1 runs a demo board (no hardware needed) for testing the interface.
"""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

USB_GUESS = {
    0x303A: "Espressif (built-in USB: ESP32-S2/S3/C3/C6)",
    0x10C4: "CP210x USB-serial (common on ESP32 boards)",
    0x1A86: "CH340/CH9102 USB-serial (common on ESP32 boards)",
    0x0403: "FTDI USB-serial",
    0x2341: "Arduino",
    0x2E8A: "Raspberry Pi Pico",
}
PROGRESS_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?%")
SKIP_DIRS = {"node_modules", ".git", ".cache", ".local", ".mozilla", ".var", "__pycache__", ".platformio"}


def config_dir():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    d = base / "dantevera"
    d.mkdir(parents=True, exist_ok=True)
    return d


def esptool_cmd():
    for name in ("esptool", "esptool.py"):
        path = shutil.which(name)
        if path:
            return [path]
    return [sys.executable, "-m", "esptool"]


def suggested_offset(path):
    n = Path(path).name.lower()
    if any(w in n for w in ("merged", "factory", "full", "combined")):
        return "0x0"
    return "0x10000"


def parse_chip(text):
    info = {}
    m = re.search(r"Chip (?:is|type:)\s*(.+)", text)
    if m:
        info["chip"] = m.group(1).strip()
    else:
        m = re.search(r"Detecting chip type\.*\s*(ESP[\w-]+)", text)
        if m:
            info["chip"] = m.group(1)
    m = re.search(r"Detected flash size:\s*(\S+)", text)
    if m:
        info["flash"] = m.group(1)
    m = re.search(r"Features:\s*(.+)", text)
    if m:
        info["features"] = m.group(1).strip()
    m = re.search(r"MAC:\s*([0-9a-fA-F:]{17})", text)
    if m:
        info["mac"] = m.group(1)
    return info


class FlashBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.proc = None
        self.monitor = None      # (serial object, thread)
        self.monitor_stop = threading.Event()
        self.emit = lambda *a: None
        self.history_file = config_dir() / "flash-history.json"

    # ---- boards ---------------------------------------------------------------
    def rpc_ports(self):
        if self.fake:
            return [{"port": "/dev/ttyACM0", "description": "USB JTAG/serial debug unit", "guess": USB_GUESS[0x303A]},
                    {"port": "/dev/ttyUSB0", "description": "CP2102 USB to UART Bridge", "guess": USB_GUESS[0x10C4]}]
        try:
            from serial.tools import list_ports
        except ImportError:
            raise RuntimeError("python3-serial is missing")
        out = []
        for p in list_ports.comports():
            if not re.search(r"tty(USB|ACM)\d+$", p.device):
                continue
            out.append({"port": p.device, "description": p.description or p.product or "USB serial",
                        "guess": USB_GUESS.get(p.vid or -1, "USB serial device")})
        return out

    def rpc_identify(self, port):
        self._stop_monitor()
        if self.fake:
            time.sleep(1.2)
            return {"chip": "ESP32-S3 (QFN56) (revision v0.2)", "flash": "8MB", "features": "WiFi, BLE, Embedded PSRAM 8MB",
                    "mac": "f4:12:fa:3c:88:20"}
        try:
            r = subprocess.run(esptool_cmd() + ["--port", port, "flash_id"], capture_output=True, text=True, timeout=40)
        except subprocess.TimeoutExpired:
            raise RuntimeError("The board didn't answer. Hold its BOOT button, tap RESET, then try again.")
        info = parse_chip(r.stdout + r.stderr)
        if r.returncode != 0 and "chip" not in info:
            last = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["no answer"]
            raise RuntimeError("Couldn't talk to the board: " + last[0])
        return info

    # ---- firmware -------------------------------------------------------------
    def rpc_firmware(self):
        if self.fake:
            now = time.time()
            return [{"path": "/home/dante/Lab/glove/.pio/build/esp32-s3/firmware.bin", "name": "Glove firmware", "detail": "PlatformIO build · glove", "size": 912384, "mtime": now - 600, "offset": "0x10000"},
                    {"path": "/home/dante/Lab/sensor-node/.pio/build/c3/firmware.bin", "name": "Lab sensor node", "detail": "PlatformIO build · sensor-node", "size": 734002, "mtime": now - 86400 * 2, "offset": "0x10000"},
                    {"path": "/home/dante/Downloads/blink-merged.bin", "name": "blink-merged.bin", "detail": "Downloads", "size": 241664, "mtime": now - 86400 * 9, "offset": "0x0"}]
        home = Path.home()
        roots = [home / d for d in ("Lab", "Projects", "Documents", "Downloads", "Arduino", "esp")] + [home]
        seen, found = set(), []
        for root in roots:
            if not root.is_dir():
                continue
            base_depth = len(root.parts)
            for dirpath, dirnames, filenames in os.walk(root):
                depth = len(Path(dirpath).parts) - base_depth
                limit = 1 if root == home else 7
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and (not d.startswith(".") or d == ".pio")] if depth < limit else []
                for fn in filenames:
                    if not fn.endswith(".bin") or fn in ("bootloader.bin", "partitions.bin", "boot_app0.bin"):
                        continue
                    p = Path(dirpath) / fn
                    if p in seen:
                        continue
                    seen.add(p)
                    st = p.stat()
                    parts = p.parts
                    if ".pio" in parts:
                        proj = parts[parts.index(".pio") - 1]
                        name, detail = proj, f"PlatformIO build · {parts[parts.index('.pio') + 2] if len(parts) > parts.index('.pio') + 2 else ''}"
                    else:
                        name, detail = fn, str(p.parent).replace(str(home), "~")
                    found.append({"path": str(p), "name": name, "detail": detail, "size": st.st_size, "mtime": st.st_mtime,
                                  "offset": suggested_offset(p)})
        found.sort(key=lambda f: f["mtime"], reverse=True)
        return found[:40]

    def rpc_check_file(self, path):
        p = Path(os.path.expanduser(path))
        if not p.is_file():
            raise RuntimeError("That file doesn't exist")
        return {"path": str(p), "name": p.name, "size": p.stat().st_size, "offset": suggested_offset(p)}

    # ---- flashing -------------------------------------------------------------
    def rpc_flash(self, port, path, offset="0x10000", baud=921600, erase=False):
        if self.proc:
            raise RuntimeError("Already flashing")
        if not re.fullmatch(r"0x[0-9a-fA-F]+|\d+", str(offset)):
            raise RuntimeError("The offset must look like 0x10000")
        self._stop_monitor()
        threading.Thread(target=self._flash, args=(port, path, str(offset), int(baud), bool(erase)), daemon=True).start()
        return {"started": True}

    def rpc_cancel(self):
        if self.proc and self.proc != "fake":
            self.proc.terminate()
        self.proc = None
        return {"cancelled": True}

    def _flash(self, port, path, offset, baud, erase):
        started = time.time()
        ok = False
        try:
            if self.fake:
                self.proc = "fake"
                for line in ["esptool.py v4.8 · serial port " + port, "Connecting....", "Chip is ESP32-S3 (QFN56) (revision v0.2)",
                             "Uploading stub... Running stub...", f"Changing baud rate to {baud}", f"Flash will be erased from {offset} to 0x000ebfff..."]:
                    self.emit("flash_log", line); time.sleep(0.35)
                for pct in range(0, 101, 4):
                    if self.proc is None:
                        raise RuntimeError("Cancelled")
                    self.emit("flash_log", f"Writing at 0x{0x10000 + pct * 0x2400:08x}... ({pct} %)")
                    self.emit("flash_progress", pct); time.sleep(0.18)
                self.emit("flash_log", "Hash of data verified.")
                ok = True
            else:
                cmd = esptool_cmd() + ["--port", port, "--baud", str(baud), "write_flash"]
                if erase:
                    cmd.append("--erase-all")
                cmd += [offset, path]
                self.emit("flash_log", "$ " + " ".join(cmd))
                self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
                buf = b""
                while True:
                    ch = self.proc.stdout.read(1)
                    if not ch:
                        break
                    if ch in (b"\n", b"\r"):
                        line = buf.decode(errors="replace").strip()
                        buf = b""
                        if line:
                            self.emit("flash_log", line)
                            if line.startswith("Wrote "):
                                self.emit("flash_progress", 100)
                            elif "Writing at" in line:
                                m = PROGRESS_RE.search(line)
                                if m:
                                    self.emit("flash_progress", float(m.group(1)))
                    else:
                        buf += ch
                ok = self.proc.wait() == 0
        except Exception as e:
            self.emit("flash_log", f"Error: {e}")
        finally:
            self.proc = None
            secs = round(time.time() - started, 1)
            self.emit("flash_done", {"ok": ok, "seconds": secs})
            self._add_history({"name": Path(path).name if "/.pio/" not in path else path.split("/.pio/")[0].rsplit("/", 1)[-1],
                               "path": path, "port": port, "ok": ok, "seconds": secs, "when": time.time()})

    # ---- serial monitor -------------------------------------------------------
    def rpc_monitor_start(self, port, baud=115200):
        self._stop_monitor()
        self.monitor_stop.clear()
        if self.fake:
            t = threading.Thread(target=self._fake_monitor, daemon=True)
            self.monitor = (None, t)
            t.start()
            return {"open": True}
        import serial
        try:
            ser = serial.Serial(port, int(baud), timeout=0.2)
        except serial.SerialException as e:
            raise RuntimeError(f"Couldn't open {port}: {e}")
        t = threading.Thread(target=self._read_serial, args=(ser,), daemon=True)
        self.monitor = (ser, t)
        t.start()
        return {"open": True}

    def rpc_monitor_stop(self):
        self._stop_monitor()
        return {"open": False}

    def rpc_monitor_send(self, text):
        if not self.monitor:
            raise RuntimeError("The serial monitor isn't connected")
        ser = self.monitor[0]
        if ser is None:
            self.emit("serial", "> " + text)
            return {"sent": True}
        ser.write((text + "\n").encode())
        return {"sent": True}

    def _read_serial(self, ser):
        buf = b""
        while not self.monitor_stop.is_set():
            try:
                chunk = ser.read(256)
            except Exception as e:
                self.emit("serial", f"[disconnected: {e}]")
                break
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                self.emit("serial", line.decode(errors="replace").rstrip("\r"))
        try:
            ser.close()
        except Exception:
            pass

    def _fake_monitor(self):
        lines = ["ESP-ROM:esp32s3-20210327", "boot:0x8 (SPI_FAST_FLASH_BOOT)", "DanteVera glove firmware v0.4", "BLE: advertising as \"DanteVera Glove\"",
                 "IMU ready · touch ready", "BLE: connected to dantevera"]
        i = 0
        while not self.monitor_stop.is_set():
            self.emit("serial", lines[i] if i < len(lines) else f"battery {random.randint(80, 83)}% · flex idx {random.randint(10, 95)}")
            i += 1
            self.monitor_stop.wait(0.9)

    def _stop_monitor(self):
        if self.monitor:
            self.monitor_stop.set()
            ser, t = self.monitor
            t.join(timeout=1)
            self.monitor = None

    # ---- history --------------------------------------------------------------
    def rpc_history(self):
        try:
            return json.loads(self.history_file.read_text())[:8]
        except Exception:
            return []

    def _add_history(self, item):
        hist = self.rpc_history()
        hist.insert(0, item)
        self.history_file.write_text(json.dumps(hist[:20]))
