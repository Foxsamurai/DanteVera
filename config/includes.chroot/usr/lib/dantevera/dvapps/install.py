"""Install helper: looks at this computer's drives and picks the simplest safe way to install,
then opens the installer (Calamares) already set to that choice, with plain steps beside it.

  empty drive (30 GB+)                 → use that whole drive; anything else is left alone
  free (unallocated) space next to Windows → put DanteVera in it; Windows untouched
  Windows without BitLocker, room to spare → install alongside (shrinks Windows a little)
  Windows with BitLocker, no free space → explain how to make space from Windows, with a restart button
  nothing else on the drive            → use the whole drive
Manual partitioning is always offered for people who want it.
DV_FAKE=1 pretends to be a Surface with BitLocker and space already made."""
import json
import os
import re
import subprocess

NEED = 30 * 10**9         # minimum for DanteVera
GOOD = 60 * 10**9         # comfortable
PART_CONF = "/etc/calamares/modules/partition.conf"


def run(cmd, timeout=20, sudo=False):
    if sudo and os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except Exception:
        return 1, ""


def gb(n):
    return f"{n / 10**9:.0f} GB"


def scan():
    """Drives, what's on them, and free space. The USB stick DanteVera runs from is left out."""
    _, out = run(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,PARTTYPENAME,MODEL,TRAN,RM,MOUNTPOINTS"])
    try:
        tree = json.loads(out)["blockdevices"]
    except (ValueError, KeyError):
        return []
    disks = []
    for d in tree:
        if d.get("type") != "disk" or d.get("size", 0) < 8 * 10**9 or d["name"].startswith(("zram", "loop", "sr")):
            continue
        parts = d.get("children") or []
        mounts = [m for p in parts + [d] for m in (p.get("mountpoints") or []) if m]
        if any(m.startswith("/run/live") for m in mounts):
            continue  # the DanteVera USB stick
        info = {"path": d["path"], "model": (d.get("model") or "Drive").strip(), "size": d["size"], "usb": d.get("tran") == "usb",
                "parts": len(parts), "windows": False, "bitlocker": False, "linux": False, "efi": False,
                "windows_size": 0, "free": 0}
        for p in parts:
            fs, ptype = (p.get("fstype") or "").lower(), (p.get("parttypename") or "").lower()
            if fs == "bitlocker":
                info["windows"] = info["bitlocker"] = True
                info["windows_size"] = max(info["windows_size"], p["size"])
            elif fs == "ntfs" and "recovery" not in ptype and p["size"] > 20 * 10**9:
                info["windows"] = True
                info["windows_size"] = max(info["windows_size"], p["size"])
            elif fs in ("ext4", "btrfs", "xfs") and p["size"] > 4 * 10**9:
                info["linux"] = True
            elif fs == "vfat" and "efi" in ptype:
                info["efi"] = True
        info["free"] = free_space(d["path"], d["size"], parts)
        disks.append(info)
    return disks


def free_space(path, size, parts):
    """Largest unallocated gap, from sfdisk (needs root: the live session has it without a password)."""
    code, out = run(["sfdisk", "--list-free", "--bytes", path], sudo=True)
    if code == 0:
        sizes = [int(m.group(1)) for m in re.finditer(r"^\s*\d+\s+\d+\s+\d+\s+(\d+)\s*$", out, re.M)]
        return max(sizes, default=0)
    if not parts:
        return size
    return 0


def recommend(disks):
    """The simplest safe option first, then the others."""
    opts = []
    internal = [d for d in disks if not d["usb"]] or disks
    for d in internal:
        if d["parts"] == 0 or (not d["windows"] and not d["linux"] and d["free"] >= d["size"] * 0.9):
            if d["size"] >= NEED:
                opts.append({"id": "empty", "disk": d, "choice": "erase", "title": f"Use the empty drive: {d['model']} ({gb(d['size'])})",
                             "why": "Nothing is on this drive, so DanteVera can have all of it." + (" Windows, on your other drive, is left exactly as it is." if any(x["windows"] for x in disks if x is not d) else ""),
                             "steps": [f"On the Partitions page, pick “{d['model']}” in the drive list at the top.",
                                       "“Erase disk” is already selected. Press Next.",
                                       "Fill in your name and password, then Install."]})
    for d in internal:
        if d["windows"] and d["free"] >= NEED:
            opts.append({"id": "free", "disk": d, "choice": "replace", "title": f"Use the free space next to Windows ({gb(d['free'])})",
                         "why": "You already made room. Windows isn't touched, and you'll pick Windows or DanteVera when the computer starts.",
                         "steps": ["On the Partitions page, “Replace a partition” is already selected.",
                                   f"In the drive bar, click the gray block labelled Free Space (about {gb(d['free'])}).",
                                   "Press Next, fill in your name and password, then Install.",
                                   "A warning about the EFI partition being small is fine: Windows' one is big enough."]})
    for d in internal:
        if d["windows"] and not d["bitlocker"] and d["free"] < NEED and d["windows_size"] >= 2 * NEED:
            opts.append({"id": "alongside", "disk": d, "choice": "alongside", "title": "Install next to Windows",
                         "why": "The installer shrinks Windows a little to make room. Your Windows files stay. Back up anything precious first, just in case.",
                         "steps": ["On the Partitions page, “Install alongside” is already selected.",
                                   f"Drag the divider so DanteVera gets at least {gb(GOOD)} (more if Windows has room to spare).",
                                   "Press Next, fill in your name and password, then Install."]})
    for d in internal:
        if d["bitlocker"] and d["free"] < NEED:
            opts.append({"id": "bitlocker", "disk": d, "choice": None, "title": "Make room in Windows first (BitLocker is on)",
                         "why": "Windows encrypts its drive with BitLocker, so only Windows can shrink it. It takes two minutes, and your files stay where they are.",
                         "steps": ["Restart into Windows (button below).",
                                   "Right-click Start → Disk Management.",
                                   "Right-click C: → Shrink Volume. Type 61440 (60 GB) or at least 30720, then Shrink.",
                                   "Leave the new space as Unallocated, don't format it.",
                                   "Restart from the DanteVera USB stick and open Install DanteVera again: it'll find the space."]})
    for d in internal:
        if not d["windows"] and d["parts"] and d["size"] >= NEED and not any(o.get("disk") is d for o in opts):
            opts.append({"id": "erase", "disk": d, "choice": "erase", "danger": True, "title": f"Erase {d['model']} ({gb(d['size'])}) and use all of it",
                         "why": "Everything on this drive is deleted" + (" (it has another Linux on it)." if d["linux"] else "."),
                         "steps": [f"On the Partitions page, pick “{d['model']}” at the top.", "“Erase disk” is already selected. Press Next.",
                                   "Fill in your name and password, then Install."]})
    opts.append({"id": "manual", "disk": None, "choice": "manual", "title": "Manual partitioning (for experts)",
                 "why": "Choose every partition yourself.",
                 "steps": ["Use a Btrfs partition of 30 GB or more, mounted at /.",
                           "Use the existing EFI partition (FAT32) at /boot/efi, without formatting it."]})
    return opts


FAKE = [{"path": "/dev/nvme0n1", "model": "SAMSUNG MZFLV128", "size": 128 * 10**9, "usb": False, "parts": 4, "windows": True,
         "bitlocker": True, "linux": False, "efi": True, "windows_size": 75 * 10**9, "free": 40 * 10**9}]


class InstallBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None

    def rpc_state(self):
        live = os.path.isdir("/run/live") or self.fake
        disks = FAKE if self.fake else scan()
        opts = recommend(disks)
        for o in opts:
            o["disk"] = o["disk"]["path"] if o["disk"] else None
        return {"live": live, "disks": [dict(d, size_text=gb(d["size"]), free_text=gb(d["free"])) for d in disks], "options": opts,
                "has_windows_entry": self.fake or bool(self._windows_entry())}

    def _windows_entry(self):
        code, out = run(["efibootmgr"], sudo=True)
        m = re.search(r"^Boot([0-9A-F]{4})\*?\s+Windows Boot Manager", out, re.M)
        return m.group(1) if code == 0 and m else None

    def rpc_start(self, choice):
        if choice not in ("erase", "replace", "alongside", "manual"):
            raise ValueError("Unknown choice")
        if self.fake:
            return {"ok": True}
        script = (f"import re; p='{PART_CONF}'; s=open(p).read(); "
                  f"s=re.sub(r'(?m)^initialPartitioningChoice:.*\\n?', '', s); "
                  f"open(p,'w').write(s.rstrip()+'\\ninitialPartitioningChoice: {choice}\\n')")
        run(["python3", "-c", script], sudo=True)
        # Hyprland skips drawing when the screen seems unchanged (to save power). The installer then
        # waits for a redraw that doesn't come, so a page (the summary's Install button) only appears
        # after you click something else. Draw every frame while installing: the live session only.
        subprocess.run(["hyprctl", "keyword", "misc:vfr", "false"], capture_output=True)
        env = {k: os.environ.get(k, "") for k in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY")}
        subprocess.Popen(["sudo", "-n", "-E", "env", "QT_QPA_PLATFORM=wayland", f"XDG_RUNTIME_DIR={env['XDG_RUNTIME_DIR']}",
                          f"WAYLAND_DISPLAY={env['WAYLAND_DISPLAY']}", "calamares"], start_new_session=True)
        return {"ok": True}

    def rpc_windows(self):
        """Restart straight into Windows once (to make room there), then back to normal."""
        if self.fake:
            return {"ok": True}
        entry = self._windows_entry()
        if not entry:
            raise RuntimeError("Couldn't find Windows' boot entry. Restart and pick Windows in the boot menu (F12 / Esc / Volume down).")
        run(["efibootmgr", "--bootnext", entry], sudo=True)
        run(["systemctl", "reboot"])
        return {"ok": True}
