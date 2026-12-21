"""The Installing window: updates and installs with a progress bar and plain words instead of a
terminal. Jobs that need the password run /usr/lib/dantevera/pkhelper through pkexec, which shows
DanteVera's password box; app-store (Flatpak) jobs run as you and need no password.
The job comes from DV_TASK (a JSON list, set by dantevera-task). DV_FAKE=1 pretends."""
import json
import os
import re
import subprocess
import threading
import time

HELPER = "/usr/lib/dantevera/pkhelper"

TITLES = {
    "update": ("Updating DanteVera", "Everything is up to date. If DanteVera itself was updated, sign out and back in to finish.", "Updates didn't finish."),
    "install": ("Installing", "Installed. Find it in Start.", "It didn't install."),
    "remove": ("Removing", "Removed.", "It wasn't removed."),
    "deb": ("Installing an app", "Installed. Find it in Start.", "It didn't install."),
    "repair": ("Turning on updates", "Updates are on. Sign out and back in to finish.", "Updates couldn't be turned on."),
    "claude": ("Installing Claude", "Claude is installed. Open it from Start and sign in.", "Claude didn't install."),
    "flatpak": ("Installing apps", "Installed. Find them in Start.", "Some apps didn't install."),
    "flatpak-remove": ("Removing", "Removed.", "It wasn't removed."),
}


def online():
    """True unless NetworkManager is sure there's no connection (asks quickly, never waits long)."""
    try:
        r = subprocess.run(["nmcli", "-t", "networking", "connectivity"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() != "none"
    except (OSError, subprocess.SubprocessError):
        return True


def friendly_error(log):
    """Turn the last lines of a failed job into one sentence a person can act on."""
    text = "\n".join(log[-40:])
    if "No space left" in text:
        return "The drive is full. Free some space (Settings → Storage) and try again."
    if "dpkg was interrupted" in text:
        return "An earlier install was interrupted and couldn't be finished automatically. Ask Vera for help with it."
    if re.search(r"Could not get lock|Unable to acquire the dpkg frontend lock", text):
        return "Another update is already running in the background. Try again in a few minutes."
    if re.search(r"Could not resolve|Temporary failure resolving", text) or (
            re.search(r"Failed to fetch|Couldn't reach", text) and not online()):
        return "There's no internet connection right now. Connect and try again."
    if re.search(r"Failed to fetch|Couldn't reach", text):
        return "Some update files couldn't be downloaded. Try again in a few minutes."
    if re.search(r"Unable to locate package|has no installation candidate", text):
        return "That app isn't available from your update sources."
    if "would also remove" in text:
        return "Removing it would also remove other programs, so DanteVera stopped to keep them safe."
    return "Something went wrong. Show details has the full story."


class TaskBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None
        try:
            self.job = json.loads(os.environ.get("DV_TASK", "[]")) or ["update"]
        except ValueError:
            self.job = ["update"]
        self.state = {"running": False, "done": False, "ok": None, "percent": 0,
                      "status": "Getting ready", "message": "", "log": []}
        self.started = False

    def rpc_info(self):
        kind = self.job[0]
        title = TITLES.get(kind, TITLES["install"])[0]
        what = ", ".join(self.job[1:]) if kind in ("install", "remove", "flatpak", "flatpak-remove") else \
            os.path.basename(self.job[1]) if kind == "deb" and len(self.job) > 1 else ""
        return {"title": title, "what": what, **{k: v for k, v in self.state.items() if k != "log"},
                "log": "\n".join(self.state["log"][-400:])}

    def rpc_ask_vera(self):
        from .askvera import ask
        title = TITLES.get(self.job[0], TITLES["install"])[0]
        tail = "\n".join(self.state["log"][-40:])
        ask(f"\"{title}\" didn't work ({self.state['message']}). Here are the last lines it printed:\n\n{tail}\n\n"
            "What went wrong, and how do I fix it?")
        return {"ok": True}

    def rpc_start(self):
        if not self.started:
            self.started = True
            threading.Thread(target=self._run, daemon=True).start()
        return {"ok": True}

    # ---------------------------------------------------------------- running
    def _set(self, **kw):
        self.state.update(kw)
        self.emit("progress", {k: v for k, v in self.state.items() if k != "log"})

    def _line(self, line):
        line = line.rstrip()
        if not line:
            return
        self.state["log"].append(line)
        self.emit("log", {"line": line})
        if line.startswith("STEP "):
            self._set(status=line[5:])
        elif line.startswith(("pmstatus:", "dlstatus:")):
            parts = line.split(":", 3)
            try:
                pct = float(parts[2])
            except (IndexError, ValueError):
                return
            # downloads are the first half of the bar, installing the second
            pct = pct / 2 if parts[0] == "dlstatus" else 50 + pct / 2
            self._set(percent=max(self.state["percent"], round(pct)),
                      status=(parts[3] if len(parts) > 3 else self.state["status"]).strip())

    def _stream(self, cmd):
        # stdin from nowhere: an update must never wait on (or be paused by) a terminal.
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1)
        last = [time.time()]
        quiet = threading.Event()

        def watch():  # no news for 10 minutes: say so (never kill it: stopping an install halfway breaks things)
            while p.poll() is None:
                time.sleep(15)
                if p.poll() is None and time.time() - last[0] > 600 and not quiet.is_set():
                    quiet.set()
                    self._set(message=f"This step is taking unusually long ({self.state['status'] or 'working'}). "
                                      "It may still finish; if nothing changes for a while, ask Vera for help.")
        threading.Thread(target=watch, daemon=True).start()
        for line in p.stdout:
            last[0] = time.time()
            if quiet.is_set():
                quiet.clear()
                self._set(message="")
            self._line(line)
        return p.wait()

    def _run(self):
        kind = self.job[0]
        _title, ok_msg, fail_msg = TITLES.get(kind, TITLES["install"])
        self._set(running=True)
        try:
            if kind not in ("remove", "flatpak-remove") and not self.fake and not online():
                self._set(running=False, done=True, ok=False, status="No internet",
                          message="You're not connected to the internet. Connect (Wi-Fi is in the top-right corner) and try again.")
                return
            if self.fake:
                for i in range(0, 101, 10):
                    self._line(f"pmstatus:demo:{i}:Installing demo package")
                    time.sleep(0.25)
                code = 0
            elif kind == "flatpak-remove":
                self._set(status="Removing")
                code = self._stream(["flatpak", "uninstall", "-y", "--noninteractive", *self.job[1:]])
            elif kind == "flatpak":
                self._set(status="Installing from Flathub")
                subprocess.run(["flatpak", "remote-add", "--user", "--if-not-exists", "flathub",
                                "https://dl.flathub.org/repo/flathub.flatpakrepo"], capture_output=True)
                code = self._stream(["flatpak", "install", "-y", "--noninteractive", "--user", "flathub", *self.job[1:]])
            else:
                self._set(status="Waiting for your password")
                # The password box comes from the polkit agent: make sure it's running.
                subprocess.run(["dantevera-polkit"], capture_output=True, timeout=15)
                code = self._stream(["pkexec", HELPER, *self.job])
                started = any(x.startswith("STEP") for x in self.state["log"])
                if code == 126 and not started:
                    self._set(running=False, done=True, ok=False, status="Cancelled",
                              message="Cancelled. Nothing was changed.")
                    return
                if code == 127 and not started:
                    # No password box could be shown: ask for the password in a terminal instead.
                    self._set(status="Asking for your password in a terminal")
                    self._line("STEP The password box didn't open, so a terminal asks instead")
                    import tempfile
                    out = tempfile.NamedTemporaryFile(prefix="dv-task-", suffix=".log", delete=False).name
                    subprocess.run(["dantevera-terminal", "--title", "DanteVera needs your password", "-e", "bash", "-c",
                                    'sudo "$1" "${@:3}" 2>&1 | tee "$2"; grep -q "^STEP Done" "$2" || read -rp "Press Enter to close" _',
                                    "_", HELPER, out, *self.job])
                    try:
                        for line in open(out):
                            self._line(line)
                        os.unlink(out)
                    except OSError:
                        pass
                    code = 0 if any(x == "STEP Done" for x in self.state["log"]) else 1
                if code == 0 and kind == "update" and subprocess.run(["which", "flatpak"], capture_output=True).returncode == 0:
                    self._set(status="Updating apps from Flathub")
                    self._stream(["flatpak", "update", "-y", "--noninteractive"])
            ok = code == 0
            self._set(running=False, done=True, ok=ok, percent=100 if ok else self.state["percent"],
                      status="Done" if ok else "Stopped",
                      message=ok_msg if ok else fail_msg + " " + friendly_error(self.state["log"]))
        except OSError as e:
            self._set(running=False, done=True, ok=False, status="Stopped", message=f"{fail_msg} ({e})")
        finally:
            subprocess.run(["pkill", "-RTMIN+9", "waybar"], capture_output=True)
            self.emit("finished", {"ok": self.state["ok"]})
