"""Snap layouts (Super + Z), like Windows 11: pick a layout and a spot, and the window you were
using goes there. The window is chosen before this opens (DV_APP_QUERY addr=…)."""
import os
import subprocess

LAYOUTS = [
    ("Halves", [(0, 0, .5, 1), (.5, 0, 1, 1)]),
    ("Two thirds", [(0, 0, .667, 1), (.667, 0, 1, 1)]),
    ("One third", [(0, 0, .333, 1), (.333, 0, 1, 1)]),
    ("Thirds", [(0, 0, .333, 1), (.333, 0, .667, 1), (.667, 0, 1, 1)]),
    ("Big and two", [(0, 0, .5, 1), (.5, 0, 1, .5), (.5, .5, 1, 1)]),
    ("Quarters", [(0, 0, .5, .5), (.5, 0, 1, .5), (0, .5, .5, 1), (.5, .5, 1, 1)]),
]


class SnapBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None

    def rpc_layouts(self):
        return [{"name": n, "zones": z} for n, z in LAYOUTS]

    def rpc_place(self, addr, rect):
        if not str(addr).startswith("0x"):
            raise RuntimeError("No window to snap")
        if not self.fake:
            subprocess.Popen(["dantevera-wm", "zone", str(addr), *[str(float(v)) for v in rect]], start_new_session=True)
        return {"ok": True}
