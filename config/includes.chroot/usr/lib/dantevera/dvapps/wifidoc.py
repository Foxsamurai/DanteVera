"""Wi-Fi doctor: finds Wi-Fi adapters (USB and built-in) and says, in plain words, why one isn't
working and the one-click fix. Used by Settings → Wi-Fi, the welcome and a login check.

Common reasons, most likely first:
  - a USB adapter still in "driver CD" mode (usb-modeswitch normally flips it; unplug and replug)
  - a chip whose driver arrived in a newer Linux kernel than Debian's default (fix: newer kernel)
  - missing firmware (DanteVera carries the usual ones; a newer kernel brings more)
  - the radio is switched off (rfkill / airplane mode)
"""
import os
import re
import subprocess
from pathlib import Path

# USB Wi-Fi chips without a driver in Linux 6.12 (Debian 13's kernel) that newer kernels support.
NEEDS_NEWER_KERNEL = {
    # Realtek RTL8812AU / RTL8811AU / RTL8821AU (rtw88, Linux 6.14+)
    "0bda:8812", "0bda:881a", "0bda:881b", "0bda:881c", "0bda:8811", "0bda:0811", "0bda:0821", "0bda:0820",
    "0bda:a811", "0bda:8822", "2357:0101", "2357:0103", "2357:010d", "2357:010e", "2357:010f", "2357:0122",
    "2357:011e", "2357:0120", "7392:a812", "7392:a811", "7392:a813", "2604:0012", "0846:9052", "0e66:0022",
    "13b1:003f", "2001:3313", "2001:3314", "2001:3318", "2019:ab32", "20f4:805b", "056e:4007", "0411:025d",
    "0789:016e", "0b05:17d2", "0b05:184c", "148f:9097", "1740:0100", "20f4:809a", "20f4:809b",
    # Realtek RTL8852BU / RTL8832BU and RTL8852AU / RTL8832AU (rtw89 USB, Linux 6.17+)
    "0bda:b832", "0bda:b83a", "0bda:b852", "0bda:b85a", "0bda:a85b", "0bda:8832", "0bda:885a", "0bda:885c",
    "2357:0141", "2357:013f", "3574:6121", "35bc:0100", "35bc:0108",
}
# Adapters that first show up as a "driver CD" until switched (usb-modeswitch does it on plug-in).
CD_MODE = {"0bda:1a2b", "0bda:a192", "0bda:c811", "0e8d:2870", "0bda:1a2c"}
WIRELESS_WORDS = re.compile(r"802\.11|wlan|wi-?fi|wireless|ac600|ac1200|ac1300|ax1800|ax3000|nano|dual band", re.I)


def _read(p):
    try:
        return Path(p).read_text(errors="ignore").strip()
    except OSError:
        return ""


def _usb_devices():
    """USB devices with their id, name and whether any interface has a driver."""
    out = []
    for d in Path("/sys/bus/usb/devices").glob("*"):
        vid, pid = _read(d / "idVendor"), _read(d / "idProduct")
        if not vid or ":" in d.name:
            continue
        name = " ".join(x for x in (_read(d / "manufacturer"), _read(d / "product")) if x) or "USB device"
        drivers = set()
        for intf in Path("/sys/bus/usb/devices").glob(d.name + ":*"):
            drv = intf / "driver"
            if drv.exists():
                drivers.add(os.path.basename(os.readlink(drv)))
        out.append({"id": f"{vid}:{pid}", "name": name, "drivers": sorted(drivers - {"usb", "usbhid", "hub"})})
    return out


def _wifi_interfaces():
    out = []
    for n in Path("/sys/class/net").glob("*"):
        if (n / "wireless").exists() or (n / "phy80211").exists():
            drv = n / "device" / "driver"
            out.append({"name": n.name, "driver": os.path.basename(os.readlink(drv)) if drv.exists() else "",
                        "bus": "usb" if "/usb" in os.path.realpath(n / "device") else "built-in"})
    return out


def _radio_blocked():
    try:
        r = subprocess.run(["rfkill", "list", "wifi"], capture_output=True, text=True, timeout=5)
        return "Soft blocked: yes" in r.stdout, "Hard blocked: yes" in r.stdout
    except Exception:
        return False, False


def diagnose(fake=False):
    """Returns {"ok": bool, "problems": [{title, text, fix, fix_label}], "adapters": [...]}"""
    if fake:
        return {"ok": False, "adapters": [{"name": "wlan0", "driver": "iwlwifi", "bus": "built-in"}],
                "problems": [{"title": "Realtek 802.11ac NIC (0bda:8812)",
                              "text": "This USB Wi-Fi adapter's driver arrived in a newer Linux kernel than the one DanteVera starts with.",
                              "fix": "kernel", "fix_label": "Get the newer kernel"}]}
    ifaces = _wifi_interfaces()
    usb = _usb_devices()
    problems = []
    soft, hard = _radio_blocked()
    if hard:
        problems.append({"title": "Wi-Fi is switched off by a hardware switch or key",
                         "text": "Press your laptop's Wi-Fi or airplane key (often Fn + a key with an antenna), or flip the switch on its side.",
                         "fix": None, "fix_label": None})
    elif soft:
        problems.append({"title": "Wi-Fi is turned off", "text": "Airplane mode or a Wi-Fi switch is on.",
                         "fix": "unblock", "fix_label": "Turn Wi-Fi on"})
    usb_wifi_drivers = {i["driver"] for i in ifaces if i["bus"] == "usb"}
    for d in usb:
        if d["id"] in CD_MODE:
            problems.append({"title": f"{d['name']} ({d['id']})",
                             "text": "This Wi-Fi adapter is still pretending to be a driver CD. Unplug it, wait 3 seconds and plug it back in; DanteVera switches it to Wi-Fi mode.",
                             "fix": "modeswitch", "fix_label": "Switch it now"})
        elif d["id"] in NEEDS_NEWER_KERNEL and not (set(d["drivers"]) & usb_wifi_drivers):
            problems.append({"title": f"{d['name']} ({d['id']})",
                             "text": "This USB Wi-Fi adapter's driver arrived in a newer Linux kernel than the one DanteVera starts with. One click installs the newer kernel (your current one stays as a backup); restart and it works.",
                             "fix": "kernel", "fix_label": "Get the newer kernel"})
        elif not d["drivers"] and WIRELESS_WORDS.search(d["name"]):
            problems.append({"title": f"{d['name']} ({d['id']})",
                             "text": "This looks like a Wi-Fi adapter, but nothing is driving it. A newer kernel often brings its driver. If that doesn't help, tell DanteVera's maker the ID in brackets.",
                             "fix": "kernel", "fix_label": "Get the newer kernel"})
    return {"ok": bool(ifaces) and not problems, "adapters": ifaces, "problems": problems}


def fix(kind):
    """Fixes that don't need a terminal. Returns True if done here, False if Setup should run it."""
    if kind == "unblock":
        subprocess.run(["rfkill", "unblock", "wifi"], capture_output=True)
        subprocess.run(["nmcli", "radio", "wifi", "on"], capture_output=True)
        return True
    if kind == "modeswitch":
        subprocess.run(["pkexec", "udevadm", "trigger", "--subsystem-match=usb", "--action=add"], capture_output=True, timeout=120)
        return True
    return False
