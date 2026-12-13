"""Windows programs (Wine): tell them apart from other apps, and uninstall them from Settings → Apps.

Two kinds show up in the app list:
  * programs a Windows setup installed: Wine adds their shortcuts under applications/wine/…
    Uninstalling runs the program's own uninstaller through Wine's list of installed programs
    (`wine uninstaller --list` / `--remove`), like Windows' "Add or remove programs".
  * a single .exe added to Start from the "Run Windows program" menu (windows-XXXXXXXX.desktop):
    uninstalling removes that shortcut; the .exe file itself stays where it is.
"""
import os
import re
import shlex
import subprocess
import threading
from pathlib import Path

HOME = Path.home()
DEFAULT_PREFIX = Path(os.environ.get("WINEPREFIX") or HOME / ".wine")


def _entry(path):
    e = {}
    try:
        for line in Path(path).read_text(errors="replace").splitlines():
            if "=" in line and not line.startswith(("#", "[")):
                k, v = line.split("=", 1)
                e.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return e


def kind(app):
    """'installed' (a Windows setup put it there), 'exe' (one .exe added to Start) or None."""
    p = app.get("path", "")
    if "/applications/wine/" in p or "/applications/wine-" in p:
        return "installed"
    if re.fullmatch(r"windows-[0-9a-f]{8}\.desktop", app.get("id", "")):
        return "exe"
    ex = _entry(p).get("Exec", "")
    if re.search(r"(^|\s|/)wine(64)?(\s|$)", ex) and "WINEPREFIX" in ex:
        return "installed"
    return None


def _prefix(entry):
    m = re.search(r'WINEPREFIX=("([^"]+)"|(\S+))', entry.get("Exec", ""))
    return Path(m.group(2) or m.group(3)) if m else DEFAULT_PREFIX


def _norm(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _listed(prefix):
    """Wine's 'Add or remove programs' list: [(id, name)]."""
    env = dict(os.environ, WINEPREFIX=str(prefix), WINEDEBUG="-all")
    try:
        r = subprocess.run(["wine", "uninstaller", "--list"], capture_output=True, text=True, timeout=90, env=env)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for line in r.stdout.splitlines():
        if "|||" in line:
            gid, name = line.split("|||", 1)
            out.append((gid.strip(), name.strip()))
    return out


def _match(name, listed):
    n = _norm(name)
    hits = [x for x in listed if _norm(x[1]) == n]
    if not hits:
        hits = [x for x in listed if n and (n in _norm(x[1]) or _norm(x[1]) in n)]
    return hits[0] if len(hits) == 1 else None


def _notify(title, body):
    subprocess.run(["notify-send", "-i", "dantevera", title, body], capture_output=True)


def uninstall(app):
    """Start uninstalling a Windows program. Returns at once; messages come as notifications."""
    k = kind(app)
    entry = _entry(app["path"])
    if k == "exe":
        exe = ""
        try:
            exe = shlex.split(entry.get("Exec", ""))[-1]
        except (ValueError, IndexError):
            pass
        Path(app["path"]).unlink(missing_ok=True)
        where = f" ({exe.replace(str(HOME), '~')})" if exe else ""
        _notify("Removed " + app["name"], f"It's gone from Start and Games. The program file is still there{where}; delete it in Files if you don't want it.")
        return
    threading.Thread(target=_uninstall_installed, args=(app, entry), daemon=True).start()


def _uninstall_installed(app, entry):
    prefix = _prefix(entry)
    env = dict(os.environ, WINEPREFIX=str(prefix), WINEDEBUG="-all")
    _notify("Uninstalling " + app["name"], "Its own uninstaller opens in a moment; follow its steps.")
    hit = _match(app["name"], _listed(prefix))
    if hit is None:
        # Not sure which one it is: show Wine's list (like Windows' "Add or remove programs").
        _notify("Pick " + app["name"], "Choose it in the list, then click Modify/Remove.")
        subprocess.run(["wine", "uninstaller"], env=env)
    else:
        subprocess.run(["wine", "uninstaller", "--remove", hit[0]], env=env)
    # Uninstallers usually take their shortcuts with them; tidy up any that point to a deleted folder.
    folder = entry.get("Path", "")
    gone = hit is not None and hit not in _listed(prefix)
    if (folder and not Path(folder).exists()) or gone:
        Path(app["path"]).unlink(missing_ok=True)
        _notify("Uninstalled " + app["name"], "")
    elif Path(app["path"]).exists():
        _notify(app["name"] + " is still installed", "The uninstaller was closed or cancelled.")
