"""The taskbar keeper (dantevera-bar): starts Waybar, keeps exactly one of it, and brings it back
if it closes.

- One keeper per sign-in, held by a lock in XDG_RUNTIME_DIR. A keeper left over from an earlier
  Hyprland (the desktop restarted, or an older DanteVera's keeper) is stopped and this one takes
  over, so an old keeper can never put a second bar on the new desktop.
- Exactly one Waybar: other Waybars of yours (a leftover, or Waybar's own systemd service) are
  closed, and a watchdog reads Hyprland's list of layers every 2 seconds. Two bars on one screen,
  seen twice in a row, restarts the bar (at most 3 times in 10 minutes).
- If Waybar keeps failing to start with your settings, the simple built-in bar is shown instead, and
  yours is tried again a little later (a slow start-up can make a good bar fail).
- When Hyprland is gone, the keeper ends too.

What it did is written to $XDG_RUNTIME_DIR/dantevera-bar.log (dantevera-report shows it).
  dantevera-bar           run the keeper (Hyprland's autostart does this)
  dantevera-bar --status  show the bars on each screen
  dantevera-bar --reload  show the bar with its newest settings, by starting it afresh
Never use Waybar 0.12's own reload (SIGUSR2). It crashes if the signal comes while it's still opening, as
at sign-in; and it doesn't let go of the screens first, so after each reload it draws one more bar on
every screen you plug in (client.cpp, bindInterfaces: signal_monitor_added is connected again).
"""
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # not Linux (the tests still import this file)
    fcntl = None

SAFE = "/usr/share/dantevera/waybar-safe.jsonc"
NAMESPACE = "waybar"          # the layer name Waybar gives its bars
CHECK_EVERY = 2               # seconds between watchdog checks
QUICK_EXIT = 8                # a bar that closes sooner than this counts as a failed start
DUP_LIMIT, DUP_WINDOW = 3, 600
TRY_AGAIN = (20, 120)         # seconds on the simple bar before your own is tried again


def runtime_dir():
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")


def log(msg):
    path = runtime_dir() / "dantevera-bar.log"
    try:
        if path.exists() and path.stat().st_size > 64_000:
            path.write_text("")
        with open(path, "a") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------ Hyprland
class Gone(Exception):
    """Hyprland's socket is missing or refuses connections: that Hyprland has ended."""


def hypr(cmd, sig):
    """One request to Hyprland. Returns the reply, None if it didn't answer in time; raises Gone."""
    path = None
    for base in (runtime_dir() / "hypr" / sig, Path("/tmp/hypr") / sig):
        if (base / ".socket.sock").exists():
            path = base / ".socket.sock"
            break
    if path is None:
        raise Gone()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(3)
            s.connect(str(path))
            s.sendall(cmd.encode())
            out = b""
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                out += chunk
        return out.decode(errors="replace")
    except (ConnectionRefusedError, FileNotFoundError):
        raise Gone()
    except OSError:  # busy (timeout) and the like: not gone, just no answer this time
        return None


def bars_per_screen(layers):
    """{screen: [pid of each Waybar bar on it]} from Hyprland's j/layers."""
    out = {}
    if not isinstance(layers, dict):
        return out
    for mon, info in layers.items():
        levels = info.get("levels") if isinstance(info, dict) else None
        for items in (levels or {}).values():
            for it in items or []:
                if isinstance(it, dict) and it.get("namespace") == NAMESPACE:
                    out.setdefault(mon, []).append(it.get("pid"))
    return out


def doubled(layers):
    """Screens that show more than one bar."""
    return {m: p for m, p in bars_per_screen(layers).items() if len(p) > 1}


# ------------------------------------------------------------------ processes
def _procs():
    """(pid, ppid, comm, argv) of this user's running processes (not ones that have already ended)."""
    uid = os.getuid()
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            if d.stat().st_uid != uid:
                continue
            comm = (d / "comm").read_text().strip()
            argv = (d / "cmdline").read_bytes().split(b"\0")
            stat = (d / "stat").read_text().rsplit(")", 1)[1].split()
            if stat[0] in ("Z", "X"):
                continue  # already ended (a zombie): not a running bar or keeper
            ppid = int(stat[1])
        except (OSError, ValueError, IndexError):
            continue
        yield int(d.name), ppid, comm, [a.decode(errors="replace") for a in argv if a]


def is_keeper(argv):
    """A dantevera-bar keeper: 'dantevera-bar', 'bash /usr/bin/dantevera-bar', 'python3 …/dantevera-bar'
    (not 'sh -c dantevera-bar', which only waits for one)."""
    return (any(os.path.basename(a) == "dantevera-bar" for a in argv[:2])
            and not {"--status", "--reload"} & set(argv))


def stray_waybars(ours, procs=None):
    """Waybars of this user that aren't ours (or a child ours just forked)."""
    procs = list(_procs()) if procs is None else procs
    return [pid for pid, ppid, comm, _a in procs if comm == "waybar" and pid != ours and ppid != ours]


def other_keepers(procs=None):
    procs = list(_procs()) if procs is None else procs
    me = os.getpid()
    return [pid for pid, _pp, _c, argv in procs if pid != me and is_keeper(argv)]


def _kill(pids, why):
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            log(f"closed {why} (pid {pid})")
        except OSError:
            pass


# ------------------------------------------------------------------ one keeper per sign-in
def _alive(sig):
    """That Hyprland is still running."""
    if not sig:
        return False
    try:
        return hypr("j/version", sig) is not None
    except Gone:
        return False


def take_lock(sig, wait=6.0):
    """Hold the keeper lock. None if this desktop already has a keeper. A keeper from another
    (ended) Hyprland is asked to stop first."""
    path = runtime_dir() / "dantevera-bar.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + wait
    asked = False
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            try:
                holder = json.loads(os.pread(fd, 4096, 0).decode() or "{}")
            except ValueError:
                holder = {}
            if holder.get("sig") == sig or _alive(holder.get("sig")):
                os.close(fd)
                return None  # this desktop (or another one still running) has its keeper
            if not asked and isinstance(holder.get("pid"), int):
                _kill([holder["pid"]], "the keeper of an earlier desktop")
                asked = True
            if time.monotonic() > deadline:
                os.close(fd)
                return None
            time.sleep(0.2)
    os.ftruncate(fd, 0)
    os.pwrite(fd, json.dumps({"pid": os.getpid(), "sig": sig}).encode(), 0)
    return fd


# ------------------------------------------------------------------ the keeper
def waybar_command(safe):
    if not safe:
        return ["waybar"]
    css = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "waybar" / "style.css"
    return ["waybar", "-c", SAFE, "-s", str(css)]


def _drop_helpers():
    """The bell's swaync-client outlives its Waybar, until the next notification: one more for each new bar."""
    for pid, _pp, comm, argv in _procs():
        if comm == "swaync-client" and "-swb" in argv:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass


def _close(proc):
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def keep(sig):
    child = None

    def stop(*_a):
        if child and child.poll() is None:
            child.terminate()
        sys.exit(0)

    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, stop)

    _kill(other_keepers(), "another taskbar keeper")
    try:
        if subprocess.run(["systemctl", "--user", "--quiet", "is-active", "waybar.service"],
                          capture_output=True, timeout=5).returncode == 0:
            subprocess.run(["systemctl", "--user", "stop", "waybar.service"], capture_output=True, timeout=10)
            log("stopped Waybar's own systemd service (DanteVera starts the bar)")
    except (OSError, subprocess.TimeoutExpired):
        pass

    fails, dup_restarts, told, tries = 0, [], False, 0
    while True:
        _kill(stray_waybars(None), "a second Waybar")
        _drop_helpers()
        safe = fails >= 2
        if safe and tries and not told:  # not at the first failure: the next try usually works
            subprocess.run(["notify-send", "-a", "DanteVera", "-i", "dantevera", "Taskbar",
                            "Your taskbar settings didn't load, so the simple taskbar is shown. "
                            "Settings → Personalization → Taskbar can reset it."], capture_output=True)
            told = True
        start = time.monotonic()
        child = subprocess.Popen(waybar_command(safe), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f"started {'the simple ' if safe else ''}bar (pid {child.pid})")
        seen, gone, for_dup, again = 0, 0, False, False
        while True:
            try:
                child.wait(timeout=CHECK_EVERY)
                break
            except subprocess.TimeoutExpired:
                pass
            if safe and tries < len(TRY_AGAIN) and time.monotonic() - start >= TRY_AGAIN[tries]:
                log("trying your own bar again")
                tries += 1
                again = True
                _close(child)
                break
            if not sig:
                continue
            try:
                reply = hypr("j/layers", sig)
                gone = 0
            except Gone:
                gone += 1
                if gone >= 3:
                    log("Hyprland has ended; the keeper ends too")
                    child.terminate()
                    return 0
                continue
            try:
                layers = json.loads(reply) if reply else None
            except ValueError:
                layers = None
            if layers is None:
                continue
            others = {p for pids in bars_per_screen(layers).values() for p in pids if p and p != child.pid}
            if others:
                _kill(sorted(others & set(stray_waybars(child.pid))), "a second Waybar")
            two = doubled(layers)
            seen = seen + 1 if two else 0
            if seen >= 2:
                now = time.monotonic()
                dup_restarts = [t for t in dup_restarts if now - t < DUP_WINDOW]
                if len(dup_restarts) < DUP_LIMIT:
                    log("two bars on " + ", ".join(sorted(two)) + ": restarting the bar")
                    dup_restarts.append(now)
                    for_dup = True
                    _close(child)
                    break
                if len(dup_restarts) == DUP_LIMIT:
                    log("still two bars after 3 restarts; leaving it (see dantevera-report)")
                    dup_restarts.append(now)
                seen = 0
        if not again and not for_dup and _asked() == child.pid:
            log("new settings: starting the bar afresh")
            fails = 1 if safe else 0
            child = None
            continue
        child = None
        if again:
            fails = 1  # one more quick exit brings the simple bar back
            continue
        if for_dup:
            time.sleep(0.5)
            continue
        fails = fails + 1 if time.monotonic() - start < QUICK_EXIT else 0
        if fails > 6:
            log("the bar keeps closing right away; giving up")
            return 1
        time.sleep(1)


def _asked():
    """The Waybar that reload() closed last."""
    try:
        return int((runtime_dir() / "dantevera-bar.reload").read_text())
    except (OSError, ValueError):
        return None


def _shown(sig):
    """(pids of the Waybars that have a bar on a screen, does every screen have exactly one bar), or None if
    Hyprland doesn't say."""
    try:
        reply = hypr("j/layers", sig) if sig else None
        layers = json.loads(reply) if reply else None
        if not isinstance(layers, dict):
            return None
        bars = bars_per_screen(layers)
        return {p for pids in bars.values() for p in pids}, all(len(bars.get(m, [])) == 1 for m in layers)
    except (Gone, ValueError):
        return None


def _keepers_desktop():
    """The Hyprland the running keeper belongs to."""
    try:
        return json.loads((runtime_dir() / "dantevera-bar.lock").read_text() or "{}").get("sig")
    except (OSError, ValueError, AttributeError):
        return None


def reload(sig, wait=60.0):
    """Close the bar once it has finished opening; the keeper starts it again at once, with the newest
    settings. Several requests at the same time count as one."""
    fd = os.open(runtime_dir() / "dantevera-bar.reload", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return 0  # one is waiting already, and it will read the newest settings
    deadline = time.monotonic() + wait
    ready, steady = set(), 0
    while time.monotonic() < deadline:
        running = {pid for pid, _pp, comm, _a in _procs() if comm == "waybar"}
        # Look where the bar is now: whoever asks may know no desktop, or one that has ended, and would then
        # wait in vain while newer requests leave it to this one.
        shown, complete = _shown(_keepers_desktop() or sig) or (set(), False)
        ready = running & shown
        steady = steady + 1 if running and ready == running and complete else 0
        if steady == 3:
            break
        time.sleep(0.25)
    if not ready:
        os.close(fd)
        return 0      # no bar to refresh: the next one reads the new settings anyway
    os.ftruncate(fd, 0)
    os.pwrite(fd, str(max(ready)).encode(), 0)      # so the keeper doesn't take it for a crash
    os.close(fd)      # from here on, a newer request must do its own
    for pid in ready:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if not other_keepers():
        subprocess.Popen(["dantevera-bar"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    return 0


def status(sig):
    try:
        reply = hypr("j/layers", sig) if sig else None
    except Gone:
        reply = None
    try:
        bars = bars_per_screen(json.loads(reply)) if reply else {}
    except ValueError:
        bars = {}
    if not bars:
        print("No taskbar found (is Hyprland running?)")
    for mon, pids in sorted(bars.items()):
        print(f"{mon}: {len(pids)} bar{'s' if len(pids) != 1 else ''}" + ("  <- doubled" if len(pids) > 1 else ""))
    return 0


def main(argv):
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    if argv[:1] == ["--status"]:
        return status(sig)
    if argv[:1] == ["--reload"]:
        return reload(sig)
    if argv:
        print("usage: dantevera-bar [--status | --reload]")
        return 2
    if take_lock(sig) is None:
        return 0  # this desktop already has its taskbar keeper
    return keep(sig)
