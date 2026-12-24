"""Vera's voice: reads her answers aloud on this computer (Piper; nothing leaves the PC, no internet after setup).

Off until you turn it on in Vera's settings. The sound goes to the current sound output (speakers, headset,
Bluetooth). Settings: ~/.config/dantevera/vera-speech.json. Used by Vera and by the dantevera-say command,
so muting or stopping works from either one, straight away. The speaking itself is ../speak.py.
"""
import json
import os
import re
import shlex
import signal
import subprocess
import threading
import unicodedata
from pathlib import Path

from .vera_safety import looks_secret, write_private

VOICE = "en_US-ljspeech-medium"   # trained on public-domain recordings
LONGEST = 600                     # characters read aloud; the rest stays on the screen
SPEAKER = Path(__file__).resolve().parent.parent / "speak.py"
_lock = threading.Lock()


def config_path():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dantevera" / "vera-speech.json"


def _data():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "dantevera"


def _run(name):
    return Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / name


def python_path():
    return _data() / "piper" / "bin" / "python"


def voice_path():
    return _data() / "piper-voices" / (VOICE + ".onnx")


def settings():
    s = {"on": False, "muted": False}
    try:
        saved = json.loads(config_path().read_text())
        s.update({k: bool(saved[k]) for k in s if k in saved})
    except (OSError, ValueError, TypeError):
        pass
    return s


def change(on=None, muted=None):
    s = settings()
    if on is not None:
        s["on"] = bool(on)
    if muted is not None:
        s["muted"] = bool(muted)
    config_path().parent.mkdir(parents=True, exist_ok=True)
    write_private(config_path(), json.dumps(s))
    if s["muted"] or on is False:
        stop()
    return s


def ready():
    """Set up? (Setup moves the voice into place last, so a half-finished download doesn't count.)"""
    return python_path().exists() and voice_path().exists() and Path(str(voice_path()) + ".json").exists()


def wanted():
    s = settings()
    return s["on"] and not s["muted"] and ready()


# ---- what to say ----------------------------------------------------------------------------------
def spoken(text):
    """Vera's Markdown answer as a list of plain sentences to read aloud."""
    text = re.sub(r"```.*?(```|\Z)", "\nThere's code on the screen.\n", text, flags=re.S)
    text = re.sub(r"(?m)(^[ \t]*\|.*(\n|\Z))+", "There's a table on the screen.\n", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"`([^`\n]*)`", lambda m: m[1] if len(m[1]) <= 40 else "the text on the screen", text)
    text = re.sub(r"\*\*|__|~~", "", text)
    text = re.sub(r"(?<!\w)([*_])(\S(?:[^\n]*?\S)?)\1(?!\w)", r"\2", text)
    text = "".join(c for c in text if c in "\n°" or unicodedata.category(c) not in ("So", "Cs", "Cf", "Cc", "Co", "Mn"))
    out, length = [], 0
    for line in text.splitlines():
        line = re.sub(r"^\s*(#+\s+|>\s*|[-*+]\s+|[-*_]{3,}\s*$)+", "", line)
        line = " ".join(line.split())
        for s in re.split(r"(?<=[.!?…])\s+", line):
            if not re.search(r"\w", s):
                continue
            if looks_secret(s):    # never say a password or key out loud
                s = "That part is on the screen."
            if s[-1] not in ".!?…:":
                s += "."
            if out and out[-1] == s:
                continue
            if length + len(s) > LONGEST:
                if not out:        # one endless sentence: read its start
                    out.append(s[:LONGEST].rsplit(" ", 1)[0] + ".")
                return out + ["The rest is on the screen."]
            out.append(s)
            length += len(s)
    return out


# ---- saying it -------------------------------------------------------------------------------------
def _pid_file():
    return _run("dantevera-say.pid")


def _speaking_pid():
    try:
        pid = int(_pid_file().read_text())
        args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        return pid if str(SPEAKER).encode() in args else None   # not some other program that got the same number
    except (OSError, ValueError):
        return None


def speaking():
    return _speaking_pid() is not None


def stop():
    """Be quiet now. True if something was being said."""
    pid = _speaking_pid()
    if pid is None:
        return False
    try:
        os.killpg(pid, signal.SIGTERM)   # the speaker and the player it started
    except OSError:
        return False
    return True


def say(text):
    """Start reading text aloud (replacing what's being said). Returns the process, or None if there's nothing to do."""
    lines = spoken(text)
    if not lines or settings()["muted"] or not ready():
        return None
    with _lock:
        stop()
        # The text goes in through a pipe: command lines can be read by every program on the computer.
        p = subprocess.Popen([str(python_path()), str(SPEAKER), str(voice_path()), str(_run("dantevera-dictate.pid"))],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        _pid_file().write_text(str(p.pid))
    try:
        p.stdin.write("\n".join(lines).encode())
        p.stdin.close()
    except OSError:
        pass   # stopped already
    return p


def failed(code):
    """Did the speaker break (rather than finish, or get stopped)?"""
    return code not in (0, -signal.SIGTERM, 128 + signal.SIGTERM)


# ---- setup -------------------------------------------------------------------------------------------
def setup_script():
    venv, voices = shlex.quote(str(_data() / "piper")), shlex.quote(str(voice_path().parent))
    return f"""echo "Setting up Vera's voice (Piper, runs on this computer)."
echo 'This downloads about 150 MB, one time. After that it works without internet.'
echo
new={voices}.new
rm -rf "$new"; mkdir -p "$new" {voices} &&
python3 -m venv --clear {venv} && {venv}/bin/pip install --upgrade 'piper-tts>=1.9,<2' &&
{venv}/bin/python -m piper.download_voices --download-dir "$new" {VOICE} &&
mv -f "$new"/{VOICE}.onnx.json "$new"/{VOICE}.onnx {voices}/ && rm -rf "$new" &&
echo && echo 'Done. You should hear Vera now.' && dantevera-say 'Hi, this is Vera. My voice works.' ||
{{ echo; echo "That didn't work. Check your internet and the message above, then try again."; }}
"""


def setup():
    script = setup_script() + "echo; read -rp 'Press Enter to close' _"
    subprocess.Popen(["dantevera-terminal", "--title", "Set up Vera's voice", "-e", "bash", "-lc", script],
                     start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
