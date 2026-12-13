"""The Store (was Get apps): a checklist of popular apps, plus search across every app on Flathub.
Ticked apps install in a terminal you can watch (Flathub for most, apt for Steam).
DV_FAKE=1 pretends to install, for testing the interface."""
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

APPS = [
    # id, name, what it is, group, source, package
    ("discord", "Discord", "Voice and text chat", "Talk and media", "flatpak", "com.discordapp.Discord"),
    ("spotify", "Spotify", "Music", "Talk and media", "flatpak", "com.spotify.Client"),
    ("obs", "OBS Studio", "Record and stream your screen", "Talk and media", "flatpak", "com.obsproject.Studio"),
    ("claude", "Claude", "Anthropic's AI assistant: chat, Cowork and Claude Code", "Work", "anthropic", "claude-desktop"),
    ("libreoffice", "LibreOffice", "Documents, spreadsheets, slides", "Work", "flatpak", "org.libreoffice.LibreOffice"),
    ("vscode", "VS Code", "Code editor", "Work", "flatpak", "com.visualstudio.code"),
    ("gimp", "GIMP", "Photo and image editing", "Work", "flatpak", "org.gimp.GIMP"),
    ("kicad", "KiCad", "Circuit boards and schematics", "Making", "flatpak", "org.kicad.KiCad"),
    ("freecad", "FreeCAD", "3D CAD for parts", "Making", "flatpak", "org.freecad.FreeCAD"),
    ("arduino", "Arduino IDE 2", "Program Arduino and ESP32 boards", "Making", "flatpak", "cc.arduino.IDE2"),
    ("steam", "Steam", "Games, with Proton for Windows games", "Games", "apt", "steam-installer"),
    ("heroic", "Heroic", "Epic, GOG and Amazon games", "Games", "flatpak", "com.heroicgameslauncher.hgl"),
    ("bottles", "Bottles", "Windows programs and games", "Games", "flatpak", "com.usebottles.bottles"),
    ("protonplus", "ProtonPlus", "Newer Proton versions for Steam and Heroic", "Games", "flatpak", "com.vysp3r.ProtonPlus"),
    ("piper", "Piper", "Gaming mouse buttons and DPI", "Games", "flatpak", "org.freedesktop.Piper"),
    ("openrgb", "OpenRGB", "RGB lighting for PC parts and peripherals", "Games", "flatpak", "org.openrgb.OpenRGB"),
]
GROUPS = ["Talk and media", "Work", "Making", "Games"]


def state_dir():
    d = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "dantevera"
    d.mkdir(parents=True, exist_ok=True)
    return d


class GetAppsBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.fake_installed = {"steam"} if self.fake else set()
        self.emit = lambda *a: None
        self.busy = False

    def _flatpaks(self):
        if not shutil.which("flatpak"):
            return set()
        r = subprocess.run(["flatpak", "list", "--app", "--columns=application"], capture_output=True, text=True)
        return set(r.stdout.split())

    def _installed(self):
        if self.fake:
            return set(self.fake_installed)
        flat = self._flatpaks()
        have = set()
        for aid, _n, _d, _g, src, pkg in APPS:
            if ((src == "flatpak" and pkg in flat) or (src == "apt" and aid == "steam" and shutil.which("steam"))
                    or (src == "anthropic" and shutil.which(pkg))):
                have.add(aid)
        return have

    def rpc_state(self):
        have = self._installed()
        return {"groups": GROUPS, "busy": self.busy,
                "apps": [{"id": a, "name": n, "desc": d, "group": g, "source": s, "installed": a in have}
                         for a, n, d, g, s, _p in APPS]}

    def rpc_install(self, ids):
        if self.busy:
            raise RuntimeError("Already installing")
        chosen = [a for a in APPS if a[0] in ids]
        if not chosen:
            return {"started": False}
        self.busy = True
        threading.Thread(target=self._install, args=(chosen,), daemon=True).start()
        return {"started": True}

    def _install(self, chosen):
        try:
            if self.fake:
                for a in chosen:
                    self.emit("progress", {"id": a[0], "status": "installing"})
                    time.sleep(0.8)
                    self.fake_installed.add(a[0])
                    self.emit("progress", {"id": a[0], "status": "done"})
                return
            flat = [a[5] for a in chosen if a[4] == "flatpak"]
            apt = [a[5] for a in chosen if a[4] == "apt"]
            lines = ['echo "DanteVera · Store"', "echo"]
            if flat:
                lines += ['echo "Installing from Flathub: ' + " ".join(a[1] for a in chosen if a[4] == "flatpak") + '"',
                          "flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo",
                          "flatpak install -y --user flathub " + " ".join(flat)]
            if apt:
                lines += ["echo", 'echo "Installing Steam. Steam shows its license here: read it and choose whether to agree."',
                          "sudo apt update && sudo apt install " + " ".join(apt)]
            if any(a[4] == "anthropic" for a in chosen):
                # Anthropic's own apt repository (as in Claude's install guide), so Claude updates with
                # the rest of the system.
                lines += ["echo", 'echo "Installing Claude from Anthropic (it updates with your other updates)."',
                          "sudo curl -fsSLo /usr/share/keyrings/claude-desktop-archive-keyring.asc "
                          "https://downloads.claude.ai/claude-desktop/key.asc",
                          'echo "deb [signed-by=/usr/share/keyrings/claude-desktop-archive-keyring.asc] '
                          'https://downloads.claude.ai/claude-desktop/apt/stable stable main" '
                          "| sudo tee /etc/apt/sources.list.d/claude-desktop.list >/dev/null",
                          "sudo apt update && sudo apt install -y claude-desktop",
                          'echo; echo "Open Claude from Start and sign in."']
            lines += ["echo", "read -rp 'Finished. Press Enter to close' _"]
            for a in chosen:
                self.emit("progress", {"id": a[0], "status": "installing"})
            subprocess.run(["dantevera-terminal", "--title", "Store", "-e", "bash", "-lc", "\n".join(lines)])
            have = self._installed()
            for a in chosen:
                self.emit("progress", {"id": a[0], "status": "done" if a[0] in have else "failed"})
        finally:
            self.busy = False
            self.emit("finished", {})

    # ------------------------------------------------------------ search all of Flathub
    def rpc_search(self, q):
        q = q.strip()
        if len(q) < 2:
            return []
        if self.fake:
            demo = [("org.blender.Blender", "Blender", "3D creation suite"), ("org.kde.krita", "Krita", "Digital painting"),
                    ("com.github.tchx84.Flatseal", "Flatseal", "Manage app permissions"), ("org.videolan.VLC", "VLC", "Media player")]
            return [{"ref": r, "name": n, "desc": d, "installed": False} for r, n, d in demo if q.lower() in (n + d).lower()] or \
                   [{"ref": "org.example." + q, "name": q.title(), "desc": "Demo result", "installed": False}]
        if not shutil.which("flatpak"):
            raise RuntimeError("Flatpak isn't installed")
        subprocess.run(["flatpak", "remote-add", "--user", "--if-not-exists", "flathub",
                        "https://dl.flathub.org/repo/flathub.flatpakrepo"], capture_output=True, timeout=60)
        r = subprocess.run(["flatpak", "search", "--columns=application,name,description", q],
                           capture_output=True, text=True, timeout=60)
        have = self._flatpaks()
        out, seen = [], set()
        for line in r.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) < 3 or parts[0] in seen or not parts[0].count(".") >= 2:
                continue
            seen.add(parts[0])
            out.append({"ref": parts[0], "name": parts[1], "desc": parts[2], "installed": parts[0] in have})
        return out[:40]

    def rpc_install_ref(self, ref, name):
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+){2,}", ref):
            raise RuntimeError("Bad app id")
        if self.fake:
            return {"started": True}
        script = (f'echo "Installing {name} from Flathub."; echo\n'
                  "flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo\n"
                  f"flatpak install -y --user flathub {ref}\necho; read -rp 'Finished. Press Enter to close' _")

        def work():
            subprocess.run(["dantevera-terminal", "--title", "Store", "-e", "bash", "-lc", script])
            self.emit("finished", {})
        threading.Thread(target=work, daemon=True).start()
        return {"started": True}

    def rpc_details(self, ref):
        if not self.fake and shutil.which("gnome-software"):
            subprocess.Popen(["gnome-software", "--details=" + ref], start_new_session=True)
        return {"ok": True}

    def rpc_first_run_done(self):
        (state_dir() / "get-apps-shown").touch()
        return {"ok": True}
