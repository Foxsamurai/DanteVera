"""DanteVera Setup: the welcome screen and one place for drivers, safety, remote access and
personal setup. Every change runs in a terminal you can watch (and asks for your password
when it needs one). DV_FAKE=1 shows a demo machine."""
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from . import desk


def _remote_help_accepts():
    """Remote Help lets friends on Tailscale ask to help (they still need this PC's Allow)."""
    p = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dantevera" / "remote-help.json"
    try:
        return json.loads(p.read_text()).get("accept", True) is not False
    except (OSError, ValueError, AttributeError):
        return True

HOME = Path.home()
CFG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
PERIODIC = Path("/etc/apt/apt.conf.d/20dantevera-periodic")

NVIDIA_HYPR = """
# Added by DanteVera Setup for the NVIDIA driver
env = LIBVA_DRIVER_NAME,nvidia
env = __GLX_VENDOR_LIBRARY_NAME,nvidia
env = NVD_BACKEND,direct
cursor {
    no_hardware_cursors = true
}
"""


def titlebars_how():
    """How title bars can be had here: "installed" (DanteVera's package is in), "package" (it can be
    installed from DanteVera updates), "build" (only by building with hyprpm), or None."""
    if desk.hyprbars_installed():
        return "installed"
    try:
        pol = subprocess.run(["apt-cache", "policy", "dantevera-hyprbars"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        pol = ""
    m = re.search(r"Candidate:\s*(\S+)", pol)
    if m and m.group(1) != "(none)":
        return "package"
    return "build" if shutil.which("hyprpm") else None


def sh(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, shell=isinstance(cmd, str))
        return r.returncode, r.stdout.strip()
    except Exception:
        return 1, ""


def read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def gpu_info():
    code, out = sh(["lspci", "-nn"])
    gpus = [l.split(": ", 1)[-1] for l in out.splitlines() if re.search(r" (VGA compatible controller|3D controller|Display controller) \[", l)]
    vendor = "other"
    text = " ".join(gpus).lower()
    if "nvidia" in text:
        vendor = "nvidia"
    elif "amd" in text or "ati " in text or "radeon" in text:
        vendor = "amd"
    elif "intel" in text:
        vendor = "intel"
    elif "vmware" in text or "virtualbox" in text or "qxl" in text or "virtio" in text:
        vendor = "vm"
    return vendor, gpus


_drivers_cache = {"at": 0.0, "list": []}


def missing_drivers(fresh=False):
    """Cached for 5 minutes: the lookup takes a few seconds."""
    import time
    if fresh or time.monotonic() - _drivers_cache["at"] > 300:
        _drivers_cache.update(at=time.monotonic(), list=_missing_drivers())
    return _drivers_cache["list"]


def _missing_drivers():
    """Driver and firmware packages Debian suggests for the hardware in (or plugged into) this
    computer, that aren't installed yet. Uses isenkram, which matches each device's ID against
    Debian's package list. NVIDIA and Surface have their own buttons, so they're left out."""
    if not shutil.which("isenkram-lookup"):
        return []
    code, out = sh(["isenkram-lookup"], 60)
    if code != 0:
        return []
    pkgs = [p.strip() for p in out.splitlines() if re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", p.strip())]
    pkgs = [p for p in pkgs if not p.startswith(("nvidia", "linux-image", "linux-headers"))]
    if not pkgs:
        return []
    code, out = sh(["dpkg-query", "-W", "-f=${Package} ${Status}\\n", *pkgs], 20)
    have = {line.split()[0] for line in out.splitlines() if "ok installed" in line}
    return [p for p in pkgs if p not in have]


def nvidia_recommendation():
    code, out = sh(["nvidia-detect"], timeout=20)
    m = re.search(r"recommended to install the\s+(\S+)", out)
    return m.group(1) if m else "nvidia-driver"


def surface_model():
    """'Surface Book 2' etc. on a Microsoft Surface, else ''."""
    vendor = read("/sys/class/dmi/id/sys_vendor").strip()
    product = read("/sys/class/dmi/id/product_name").strip()
    return product if vendor.startswith("Microsoft") and product.startswith("Surface") else ""


SURFACE_SCRIPT = r"""set -e
echo "Installing Surface support from the linux-surface project (github.com/linux-surface)."
echo "It adds their kernel with touch screen, pen, cameras, battery and buttons support,"
echo "and their package source, so it keeps updating with the rest of DanteVera."
echo "Your current kernel stays as a backup in the boot menu under 'Advanced options'."
echo
key=$(mktemp)
wget -qO "$key" https://raw.githubusercontent.com/linux-surface/linux-surface/master/pkg/keys/surface.asc
gpg --dearmor < "$key" > "$key.gpg"
sudo install -D -m 0644 "$key.gpg" /usr/share/keyrings/linux-surface.gpg      # only for their own source
rm -f "$key" "$key.gpg"
echo "deb [arch=amd64 signed-by=/usr/share/keyrings/linux-surface.gpg] https://pkg.surfacelinux.com/debian release main" | sudo tee /etc/apt/sources.list.d/linux-surface.list >/dev/null
sudo apt-get update
sudo apt-get install -y linux-image-surface linux-headers-surface iptsd
case "$(cat /sys/class/dmi/id/product_name)" in
  "Surface Book"*) sudo apt-get install -y surface-dtx-daemon && sudo systemctl enable surface-dtx-daemon || true ;;
esac
if mokutil --sb-state 2>/dev/null | grep -qi enabled; then
  echo
  echo "Secure Boot is on, so the Surface kernel's key has to be added once."
  sudo apt-get install -y linux-surface-secureboot-mok
  echo
  echo "After restarting, a blue screen appears: choose Enroll MOK → Continue → Yes,"
  echo "and type the password:  surface"
fi
sudo update-grub
echo
echo "Done. Restart to use the Surface kernel."
"""


class SetupBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None
        self.busy = None

    # ---------------------------------------------------------------- checks
    def rpc_state(self):
        return self._fake_state() if self.fake else self._state()

    def _state(self):
        live = Path("/run/live").exists()
        vendor, gpus = gpu_info()
        nvidia_loaded = Path("/sys/module/nvidia").exists()
        kernel = os.uname().release
        ts = read("/etc/timeshift/timeshift.json")
        snapshots = '"btrfs_mode" : "true"' in ts
        fw = "ENABLED=yes" in read("/etc/ufw/ufw.conf")
        auto = 'Unattended-Upgrade "1"' in read(PERIODIC)
        tailscale = shutil.which("tailscale") is not None
        ts_on = tailscale and sh(["tailscale", "status"], 5)[0] == 0
        remote = _remote_help_accepts()
        dictation = (DATA / "dantevera/whisper/bin/python").exists()
        _c, sb = sh(["mokutil", "--sb-state"])
        fp_out = sh(["fprintd-list", os.environ.get("USER", "")], 5)[1].lower() if shutil.which("fprintd-list") else ""
        fp_enrolled = "finger" in fp_out and "no fingers" not in fp_out
        return {
            "live": live,
            "gpu": {"vendor": vendor, "names": gpus, "nvidia_loaded": nvidia_loaded,
                    "nvidia_package": nvidia_recommendation() if vendor == "nvidia" and not nvidia_loaded else None},
            "kernel": kernel, "secure_boot": "enabled" in sb.lower(),
            "snapshots": snapshots, "firewall": fw, "auto_updates": auto,
            "tailscale": {"installed": tailscale, "on": ts_on}, "remote": remote,
            "dictation": dictation, "fingerprint": fp_enrolled,
            "vera": shutil.which("ollama") is not None,
            "gaming_tweaks": Path("/etc/sysctl.d/80-dantevera-gaming.conf").exists(),
            "windows": read("/var/lib/dantevera/windows").strip(),
            "clover": read("/var/lib/dantevera/clover").strip(),
            "shared": os.path.ismount("/mnt/Shared"),
            "busy": self.busy,
            "surface": surface_model(), "surface_kernel": "surface" in kernel,
            "desk": self._desk_state(),
        }

    def _desk_state(self):
        if self.fake:
            st = getattr(self, "_fake_desk", None) or dict(desk.DEFAULTS, titlebars=False)
            self._fake_desk = st
            return dict(st, monitors=[{"name": "eDP-1", "scale": 2, "width": 2736, "height": 1824}],
                        titlebars_possible=True, titlebars_how="package")
        how = titlebars_how()
        return dict(desk.load(), monitors=desk.current_scales(), titlebars_possible=how is not None, titlebars_how=how)

    def rpc_desk(self, key, value):
        """Desktop settings apply straight away (no terminal, no password)."""
        if self.fake:
            self._desk_state()
            self._fake_desk[key] = value
        else:
            desk.set_value(key, value)
        self.emit("changed", {"key": "desk"})
        return self._desk_state()

    def _fake_state(self):
        st = getattr(self, "_fs", None)
        if st is None:
            st = self._fs = {
                "live": False,
                "gpu": {"vendor": "nvidia", "names": ["NVIDIA Corporation GA104 [GeForce RTX 3070]"], "nvidia_loaded": False, "nvidia_package": "nvidia-driver"},
                "kernel": "6.12.48+deb13-amd64", "secure_boot": True,
                "snapshots": True, "firewall": True, "auto_updates": True,
                "tailscale": {"installed": False, "on": False}, "remote": False,
                "dictation": False, "fingerprint": False, "vera": True, "gaming_tweaks": True, "busy": None,
                "windows": "/dev/nvme0n1p1@/EFI/Microsoft/Boot/bootmgfw.efi:Windows Boot Manager:Windows:efi", "shared": True,
                "surface": "Surface Book 2", "surface_kernel": False,
            }
        return dict(st, busy=self.busy, desk=self._desk_state())

    # ---------------------------------------------------------------- actions
    def _task(self, key, job, after=None):
        """Run a software job in the Installing window (progress bar, password box), then call after."""
        if self.busy:
            raise RuntimeError("Another setup step is still running")
        self.busy = key

        def work():
            try:
                if not self.fake:
                    subprocess.run(["dantevera-task", *job])
                if after:
                    after()
            finally:
                self.busy = None
                self.emit("changed", {"key": key})
        threading.Thread(target=work, daemon=True).start()
        return {"started": True}

    def _terminal(self, key, title, script, after=None):
        if self.busy:
            raise RuntimeError("Another setup step is still running")
        self.busy = key

        def work():
            try:
                if self.fake:
                    import time
                    time.sleep(1.2)
                    if after:
                        after()
                else:
                    full = script + "\necho; read -rp 'Press Enter to close' _"
                    subprocess.run(["dantevera-terminal", "--title", title, "-e", "bash", "-lc", full])
                    if after:
                        after()
            finally:
                self.busy = None
                self.emit("changed", {"key": key})
        threading.Thread(target=work, daemon=True).start()
        return {"started": True}

    def _launch(self, *cmd):
        if not self.fake:
            subprocess.Popen(list(cmd), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"opened": True}

    def rpc_action(self, key):
        fs = getattr(self, "_fs", None)

        def fake_set(**kw):
            if fs is not None:
                fs.update(kw)

        if key == "install":
            return self._launch("dantevera-install")
        if key == "nvidia":
            pkg = nvidia_recommendation() if not self.fake else "nvidia-driver"
            script = f"""set -e
echo "Installing the NVIDIA driver ({pkg}). This builds a kernel module, so it takes a few minutes."
if mokutil --sb-state 2>/dev/null | grep -qi enabled; then
  echo
  echo "Secure Boot is on. You'll be asked to make a one-time password (MOK)."
  echo "After restarting, a blue screen appears: choose 'Enroll MOK', then type that password."
fi
echo
sudo apt update
sudo apt install -y linux-headers-amd64 {pkg} firmware-misc-nonfree
sudo dpkg --add-architecture i386 2>/dev/null || true
sudo apt install -y nvidia-driver-libs:i386 || echo "(32-bit driver parts skipped)"
echo 'options nvidia-drm modeset=1 fbdev=1' | sudo tee /etc/modprobe.d/dantevera-nvidia.conf >/dev/null
echo
echo "Done. Restart the computer to start using the NVIDIA driver."
"""

            def after():
                conf = CFG / "hypr/custom.conf"
                text = read(conf)
                if "LIBVA_DRIVER_NAME,nvidia" not in text:
                    conf.parent.mkdir(parents=True, exist_ok=True)
                    with open(conf, "a") as f:
                        f.write(NVIDIA_HYPR)
                fake_set(gpu=dict(fs["gpu"], nvidia_loaded=True, nvidia_package=None) if fs else None)
            return self._terminal(key, "NVIDIA driver", script, after)
        if key == "windows":
            script = r"""restart_windows() {
    # 1st choice: tell the computer's firmware to start Windows Boot Manager next time, once.
    # Works even if Windows isn't in DanteVera's boot menu.
    local num
    num=$(sudo efibootmgr 2>/dev/null | grep -m1 -i "Windows Boot Manager" | grep -oP '^Boot\K[0-9A-Fa-f]{4}')
    if [ -n "$num" ] && sudo efibootmgr --bootnext "$num" >/dev/null; then
        echo "Restarting into Windows (this time only; next time DanteVera starts as usual)."
        dantevera-desktop save; sleep 1; systemctl reboot; return 0
    fi
    # 2nd choice: DanteVera's boot menu.
    local entry
    entry=$(sudo grep -m1 -oP "menuentry '\K[^']*Windows[^']*" /boot/grub/grub.cfg)
    if [ -z "$entry" ]; then
        echo "Adding Windows to the boot menu…"
        sudo sed -i 's/^#\?GRUB_DISABLE_OS_PROBER=.*/GRUB_DISABLE_OS_PROBER=false/' /etc/default/grub
        sudo update-grub
        entry=$(sudo grep -m1 -oP "menuentry '\K[^']*Windows[^']*" /boot/grub/grub.cfg)
    fi
    if [ -n "$entry" ]; then
        echo "Restarting into: $entry (this time only)"
        sudo grub-reboot "$entry" && { dantevera-desktop save; sleep 1; systemctl reboot; }; return 0
    fi
    echo "Couldn't find Windows' boot entry on this computer."
    echo "You can still pick Windows by hand: restart and hold Volume Down (Surface) or press F12/Esc while it starts."
}
restart_windows
"""
            return self._terminal(key, "Restart into Windows", script)
        if key == "clover":  # restart into Clover (macOS and the other systems it starts), once
            script = r"""num=$(sudo efibootmgr 2>/dev/null | grep -m1 -i "clover" | grep -oP '^Boot\K[0-9A-Fa-f]{4}')
if [ -n "$num" ] && sudo efibootmgr --bootnext "$num" >/dev/null; then
    echo "Restarting into Clover (this time only)."; dantevera-desktop save; sleep 1; systemctl reboot; exit 0
fi
if sudo grub-reboot "Clover (macOS and other systems)"; then
    echo "Restarting into Clover (this time only)."; dantevera-desktop save; sleep 1; systemctl reboot; exit 0
fi
echo "Couldn't set Clover for the next start. Restart and pick Clover in the boot menu instead."
"""
            return self._terminal(key, "Restart into Clover", script)
        if key == "drivers":
            pkgs = missing_drivers(fresh=True)
            if not pkgs:
                return {"started": False}
            return self._task(key, ["install", *pkgs], lambda: missing_drivers(fresh=True))
        if key == "repair_updates":
            return self._task(key, ["repair"])
        if key == "surface":
            return self._terminal(key, "Surface support", SURFACE_SCRIPT, lambda: fake_set(surface_kernel=True))
        if key == "titlebars":
            st = self.rpc_state()["desk"]
            if st["titlebars"] or st["titlebars_how"] == "installed":
                on = not st["titlebars"]
                if self.fake:
                    self._fake_desk["titlebars"] = on
                else:
                    desk.set_value("titlebars", on)
                    if not on and not desk.hyprbars_installed():
                        sh("hyprpm disable hyprbars")
                self.emit("changed", {"key": key})
                return {"ok": True}
            if st["titlebars_how"] == "package":
                return self._task(key, ["install", "dantevera-hyprbars"],
                                  lambda: self.fake and self._fake_desk.update(titlebars=True) or
                                  (desk.hyprbars_installed() and desk.set_value("titlebars", True)))
            return self._terminal(key, "Title bars", "/usr/lib/dantevera/titlebars-setup",
                                  lambda: self.fake and self._fake_desk.update(titlebars=True))
        if key == "pins":
            return self._launch("dantevera-start")
        if key == "shared":
            return self._launch("thunar", "/mnt/Shared")
        if key == "kernel":
            script = """echo "Installing the newest kernel from Debian backports (better support for new hardware)."
echo "Your current kernel stays installed: pick it from the boot menu under 'Advanced options' if needed."
echo
sudo apt update && sudo apt install -y -t trixie-backports linux-image-amd64 linux-headers-amd64 && echo && echo "Done. Restart to use it."
"""
            return self._terminal(key, "Newer kernel", script)
        if key == "firewall":
            on = self.rpc_state()["firewall"]
            script = "sudo ufw disable && echo 'Firewall off.'" if on else "sudo /usr/lib/dantevera/firewall-setup && echo 'Firewall on.'"
            return self._terminal(key, "Firewall", script, lambda: fake_set(firewall=not on))
        if key == "auto_updates":
            on = self.rpc_state()["auto_updates"]
            val = "0" if on else "1"
            script = (f"sudo sed -i 's/Unattended-Upgrade \"[01]\"/Unattended-Upgrade \"{val}\"/' {PERIODIC} && "
                      f"echo 'Automatic security updates {'off' if on else 'on'}.'")
            return self._terminal(key, "Automatic updates", script, lambda: fake_set(auto_updates=not on))
        if key == "tailscale":
            st = self.rpc_state()["tailscale"]
            if not st["installed"]:
                # Tailscale's own install.sh only knows ID=debian, and DanteVera's os-release says
                # ID=dantevera, so do what it does on Debian: add their package source and install.
                script = """echo "Installing Tailscale from Tailscale's own Debian package source."
echo "It's added to your package sources, so it updates with the rest of DanteVera."
echo
set -o pipefail
. /etc/os-release; codename="${VERSION_CODENAME:-trixie}"
base="https://pkgs.tailscale.com/stable/debian/$codename"
sudo mkdir -p --mode=0755 /usr/share/keyrings \\
&& curl -fsSL "$base.noarmor.gpg" | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null \\
&& curl -fsSL "$base.tailscale-keyring.list" | sudo tee /etc/apt/sources.list.d/tailscale.list >/dev/null \\
&& sudo chmod 0644 /usr/share/keyrings/tailscale-archive-keyring.gpg /etc/apt/sources.list.d/tailscale.list \\
&& sudo apt-get update && sudo apt-get install -y tailscale tailscale-archive-keyring \\
&& sudo systemctl enable --now tailscaled \\
&& echo && echo "Now sign in: a link appears below. Open it on any device." && sudo tailscale up
"""
                return self._terminal(key, "Tailscale", script, lambda: fake_set(tailscale={"installed": True, "on": True}))
            script = "sudo tailscale down && echo 'Tailscale off.'" if st["on"] else "sudo tailscale up"
            return self._terminal(key, "Tailscale", script, lambda: fake_set(tailscale={"installed": True, "on": not st["on"]}))
        if key == "remote":  # Remote Help, on its "Get help" page
            if not self.fake:
                subprocess.Popen(["dantevera-remote-help"], env=dict(os.environ, DV_APP_QUERY="tab=get"),
                                 start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": True}
        if key == "fingerprint":
            script = """echo "Touch your fingerprint reader when asked, several times."
fprintd-enroll && echo && echo "Done. You can now use your finger for sudo and the login screen."
"""
            return self._terminal(key, "Fingerprint", script, lambda: fake_set(fingerprint=True))
        if key == "dictation":
            if self.fake:
                fake_set(dictation=True)
                self.emit("changed", {"key": key})
                return {"ok": True}
            return self._launch("dantevera-dictate", "--setup")
        simple = {
            "getapps": ("dantevera-get-apps",), "store": ("gnome-software",), "snapshots": ("timeshift-launcher",),
            "theme": ("dantevera-menu", "style"), "vera": ("dantevera-vera",), "phone": ("kdeconnect-app",),
            "keys": ("dantevera-keys",), "settings": ("dantevera-settings",), "remmina": ("remmina",), "glove": ("dantevera-glove-studio",),
            "printers": ("system-config-printer",), "displays": ("dantevera-arrange",), "power": ("dantevera-menu", "setup"),
        }
        if key in simple:
            return self._launch(*simple[key])
        raise RuntimeError("Unknown step: " + key)

    def rpc_done(self):
        d = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "dantevera"
        d.mkdir(parents=True, exist_ok=True)
        (d / "welcome-shown").touch()
        return {"ok": True}

    def rpc_raw(self):  # for debugging from the page's console
        return json.dumps(self.rpc_state())
