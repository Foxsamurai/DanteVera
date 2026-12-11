"""Get apps: a checklist of big, optional apps that stay out of the ISO.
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
            if (src == "flatpak" and pkg in flat) or (src == "apt" and aid == "steam" and shutil.which("steam")):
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
            lines = ['echo "DanteVera · Get apps"', "echo"]
            if flat:
                lines += ['echo "Installing from Flathub: ' + " ".join(a[1] for a in chosen if a[4] == "flatpak") + '"',
                          "flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo",
                          "flatpak install -y --user flathub " + " ".join(flat)]
            if apt:
                lines += ["echo", 'echo "Installing Steam. Steam shows its license here: read it and choose whether to agree."',
                          "sudo apt update && sudo apt install " + " ".join(apt)]
            lines += ["echo", "read -rp 'Finished. Press Enter to close' _"]
            for a in chosen:
                self.emit("progress", {"id": a[0], "status": "installing"})
            subprocess.run(["dantevera-terminal", "--title", "Get apps", "-e", "bash", "-lc", "\n".join(lines)])
            have = self._installed()
            for a in chosen:
                self.emit("progress", {"id": a[0], "status": "done" if a[0] in have else "failed"})
        finally:
            self.busy = False
            self.emit("finished", {})

    def rpc_first_run_done(self):
        (state_dir() / "get-apps-shown").touch()
        return {"ok": True}
