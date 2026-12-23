"""What's new: the update notes (/usr/share/dantevera/CHANGES.md) as a window, newest first. After an update brings
new notes, one message offers to show them (dantevera-reminders runs `dantevera-whatsnew --check`)."""
import os
import re
import subprocess
from pathlib import Path

KINDS = {"new": "New", "fixed": "Fixed", "safer": "Safer", "faster": "Faster"}


def notes_file():
    return Path(os.environ.get("DV_CHANGES", "/usr/share/dantevera/CHANGES.md"))


def seen_file():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "dantevera" / "whatsnew-seen"


def parse(text):
    """[{"n": 28, "title": "…", "items": [{"kind": "New", "text": "…"}]}] in the file's order."""
    updates = []
    for ln in text.replace("\r", "").split("\n"):
        m = re.match(r"## Update (\d+)\s*(?:·\s*(.*))?$", ln)
        if m:
            updates.append({"n": int(m.group(1)), "title": (m.group(2) or "").strip(), "items": []})
        elif ln.startswith("#"):
            continue
        elif not updates:
            continue
        elif ln.startswith("- "):
            updates[-1]["items"].append(ln[2:].strip())
        elif ln.strip() and updates[-1]["items"]:
            updates[-1]["items"][-1] += " " + ln.strip()
    for u in updates:
        u["items"] = [_item(t) for t in u["items"]]
    return updates


def _item(text):
    m = re.match(r"([A-Z][a-z]+)( Vera)?: +(.+)$", text, re.S)
    kind = KINDS.get(m.group(1).lower()) if m else None
    if not kind:
        return {"kind": "", "text": text}
    rest = m.group(3)
    if m.group(2):
        rest = "Vera: " + rest
    return {"kind": kind, "text": rest[0].upper() + rest[1:]}


def load():
    try:
        return parse(notes_file().read_text(encoding="utf-8"))
    except OSError:
        return []


def newest(updates):
    return max((u["n"] for u in updates), default=0)


def seen():
    try:
        return int(seen_file().read_text())
    except (OSError, ValueError):
        return None


def mark(n):
    f = seen_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"{n}\n")


def check():
    """Say once that there's something new. The first time ever (a new PC) everything is new: say nothing."""
    top, before = newest(load()), seen()
    if not top or (before is not None and top <= before):
        return 0
    mark(top)
    if before is None:
        return 0
    titles = [u["title"] for u in load() if u["n"] > before and u["title"]]
    try:
        r = subprocess.run(["notify-send", "-a", "DanteVera", "-i", "dantevera", "-A", "show=Show me", "What's new in DanteVera",
                            ", ".join(t[0].upper() + t[1:] for t in titles[:3]).replace("&", "&amp;").replace("<", "&lt;")],
                           capture_output=True, text=True, timeout=3600)
    except (OSError, subprocess.TimeoutExpired):
        return 0
    if r.stdout.strip() == "show":
        os.environ["DV_APP_QUERY"] = f"since={before}"
        os.execvp("dantevera-whatsnew", ["dantevera-whatsnew"])
    return 0


class WhatsNewBackend:
    def __init__(self):
        self.emit = lambda *a: None

    def rpc_state(self):
        try:
            version = Path("/usr/share/dantevera/VERSION").read_text().strip()
        except OSError:
            version = ""
        return {"version": version, "updates": load()}
