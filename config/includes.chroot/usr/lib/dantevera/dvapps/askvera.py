"""Hand a question to Vera from anywhere in DanteVera ("Ask Vera" buttons, the coat's talk button). The question
waits in a small file that Vera picks up when her window opens, or right away if it's open already."""
import os
import subprocess
from pathlib import Path

from .vera_safety import write_private


def ask_file():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "dantevera" / "vera-ask.txt"


def put(text):
    """Leave a question for Vera. One that's still waiting (she was busy) is kept: the new one goes under it."""
    f = ask_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    write_private(f, text.strip() + "\n", append=True)


def ask(text):
    put(text)
    if not os.environ.get("DV_FAKE"):
        subprocess.Popen(["dantevera-vera"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def waiting():
    """When the waiting question was written, or None."""
    try:
        return ask_file().stat().st_mtime_ns
    except OSError:
        return None


def take():
    f = ask_file()
    taken = f.with_suffix(".taken")
    try:
        f.replace(taken)     # first out of the way, so a question arriving now isn't lost
        text = taken.read_text().strip()
        taken.unlink()
        return text
    except OSError:
        return ""
