"""Hand a question to Vera from anywhere in DanteVera ("Ask Vera" buttons). The question waits in a
small file that Vera picks up when her window opens or comes to the front."""
import os
import subprocess
from pathlib import Path


def ask_file():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "dantevera" / "vera-ask.txt"


def ask(text):
    f = ask_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text.strip() + "\n")
    if not os.environ.get("DV_FAKE"):
        subprocess.Popen(["dantevera-vera"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def take():
    f = ask_file()
    try:
        text = f.read_text().strip()
        f.unlink()
        return text
    except OSError:
        return ""
