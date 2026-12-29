"""Vera, the DanteVera assistant.

Vera chats, runs commands, reads and writes files, and can look at the screen when you ask.
Safety rules (see vera_safety.py):
  * commands that only look at things run on their own
  * anything that changes something asks you first (unless you pick Trusted mode)
  * anything risky (sudo, deleting, disks, system settings) ALWAYS asks, with a red warning
  * Vera has its own workspace (~/Lab/vera) where it may create files freely
  * Vera only sees the screen when you press "Look" or approve its request

DV_FAKE=1 uses a scripted demo model, so the interface can be tested without a real model.
"""
import atexit
import base64
import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

from . import askvera, speech, vera_brains, vera_models
from .vera_safety import command_level, looks_secret, path_level, write_private

MAX_STEPS = 16
OUTPUT_LIMIT = 6000


def data_dir():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "dantevera" / "vera"


def memory_path():
    return data_dir() / "memory.md"


def config_path():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "dantevera" / "vera.json"


def ram_gb():
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    return 0


def vram_gb():
    """Memory on an NVIDIA graphics card (0 when there's none or its driver isn't installed)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout
        return max((int(x) for x in out.split() if x.isdigit()), default=0) / 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


# Best reasonable Gemma 4 size for this computer: vision + tool calling in one model. A model that
# fits in the graphics card's own memory runs many times faster, so the card decides first.
def recommended_model(ram, vram=None):
    vram = vram_gb() if vram is None else vram
    if vram >= 20:
        return "gemma4:26b", "Gemma 4 26B · best quality · runs on your graphics card"
    if vram >= 10:
        return "gemma4:12b", "Gemma 4 12B · great balance · runs on your graphics card"
    if vram >= 5.5:
        return "gemma4:e4b", "Gemma 4 E4B · fits your graphics card, so it's quick"
    if ram >= 28:
        return "gemma4:26b", "Gemma 4 26B · best quality · 16–19 GB download"
    if ram >= 12:
        return "gemma4:12b", "Gemma 4 12B · great balance · about 8 GB download"
    return "gemma4:e2b", "Gemma 4 E2B · lightest · about 5–7 GB download"


MODEL_CHOICES = [
    {"id": "gemma4:e2b", "label": "Gemma 4 E2B", "note": "light · sees images · 8 GB RAM+"},
    {"id": "gemma4:e4b", "label": "Gemma 4 E4B", "note": "small · sees images · 12 GB RAM+"},
    {"id": "gemma4:12b", "label": "Gemma 4 12B", "note": "recommended · sees images · 16 GB RAM+"},
    {"id": "gemma4:26b", "label": "Gemma 4 26B", "note": "best local · sees images · 32 GB RAM+"},
    {"id": "qwen3-vl:8b", "label": "Qwen3-VL 8B", "note": "best at reading screens · 16 GB RAM+"},
]

TOOLS = [
    {"name": "run_command",
     "description": "Run a shell command on this DanteVera (Debian 13) computer and get its output. Read-only commands run immediately; "
                    "anything that changes the system is shown to the user for approval first. Use background=true to start an app.",
     "parameters": {"type": "object", "properties": {
         "command": {"type": "string", "description": "The bash command to run."},
         "why": {"type": "string", "description": "One short sentence telling the user why you want to run it."},
         "background": {"type": "boolean", "description": "Start it and don't wait (for apps)."}},
         "required": ["command"]}},
    {"name": "read_file", "description": "Read a text file.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "write_file",
     "description": "Create or overwrite a text file. Files inside the Vera workspace are written immediately; anywhere else asks the user.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["path", "content"]}},
    {"name": "list_files", "description": "List the files in a folder.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "look_at_screen", "description": "Take a screenshot so you can see what is on the user's screen. Asks the user first.",
     "parameters": {"type": "object", "properties": {"why": {"type": "string"}}}},
    {"name": "change_setting",
     "description": "Change a DanteVera setting for the user. setting is one of: scale (auto|100|125|150|175|200), "
                    "text_scale (100-200 percent), cursor_size (24-64), taskbar (top|bottom), titlebars (on|off), icons (desktop icons on|off), "
                    "natural_scroll (on|off), tap_to_click (on|off), reduce_motion (on|off), auto_rotate (on|off). Asks the user first.",
     "parameters": {"type": "object", "properties": {"setting": {"type": "string"}, "value": {"type": "string"}}, "required": ["setting", "value"]}},
    {"name": "open_app", "description": "Open an app by name (for example Settings, Files, Firefox, Store, Task Manager).",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "install_app",
     "description": "Install an app from the Store by name (Discord, Spotify, LibreOffice, Claude, GIMP, OBS…) or by its Flathub id. Asks first; the Installing window shows progress.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "update_computer", "description": "Install all waiting updates (system, DanteVera and apps). Asks first; the Installing window shows progress.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "problem_report", "description": "Get DanteVera's problem report: versions, desktop settings, config errors, running helpers and open windows.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "remember",
     "description": "Save a lasting fact for future chats: about the user, their computers, setup, preferences, people or "
                    "projects (e.g. 'Main PC: NVIDIA graphics, dual boots Windows'). One short sentence. Never passwords or keys.",
     "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}},
    {"name": "lab_action",
     "description": "Run one of the user's lab actions (lights, printer, Home Assistant…) by its label from ~/.config/dantevera/actions.conf.",
     "parameters": {"type": "object", "properties": {"label": {"type": "string"}}, "required": ["label"]}},
]


DELEGATE_TOOL = {
    "name": "delegate",
    "description": "Hand a self-contained piece of work to your other brain and get its answer back. "
                   "to='local' is the model on this computer: private, unlimited, good for summarizing long output, "
                   "rewording, drafting, simple questions. to='cloud' is the stronger cloud model: use it for hard reasoning, "
                   "tricky code or errors you can't solve. It can't run tools or see the screen; put everything it needs in "
                   "'task' and 'material'. Never send passwords or private files to the cloud.",
    "parameters": {"type": "object", "properties": {
        "to": {"type": "string", "enum": ["local", "cloud"]},
        "task": {"type": "string", "description": "Exactly what it should do and what to return."},
        "material": {"type": "string", "description": "Text it needs (command output, a file, notes). Optional."}},
        "required": ["to", "task"]}}


def auto_note(brain, other, reason):
    """The part of the system prompt for Auto mode: who Vera is right now, and her other brain."""
    where = "the model on this computer (private, no limits, smaller)" if brain == "local" else \
        "the cloud model (stronger, but limited requests per minute and per day)"
    return f"""
Auto mode: you have two brains. Right now you are {where}; you were chosen because {reason}.
Your other brain ({other}) is available through the delegate tool.
- Think about what matters most in this request, then work in as few steps as you can: combine checks into one
  command (with && or ;) instead of many separate ones.
- Hand off self-contained side work with delegate (summarizing long output → local; a hard sub-problem → cloud).
- Keep private things (passwords, personal files) on this computer."""


SPOKEN_NOTE = """

Your answers are also read aloud. Start with the answer itself in one or two short plain sentences; put code, lists and details after that."""
VOICE_BROKEN = "Vera's voice didn't work. In Settings → Voice, press Set up again."


def _guide():
    try:
        return Path("/usr/share/dantevera/vera-guide.md").read_text()
    except OSError:
        return ""


SETTINGS_OK = {"scale", "text_scale", "cursor_size", "taskbar", "titlebars", "icons", "natural_scroll",
               "tap_to_click", "reduce_motion", "auto_rotate"}


def read_memory():
    try:
        return memory_path().read_text()[-4000:].strip()
    except OSError:
        return ""


def system_prompt(workspace, mode, can_see):
    user = os.environ.get("USER") or "the user"
    actions = []
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dantevera" / "actions.conf"
    if conf.exists():
        actions = [l.split("|")[0].strip() for l in conf.read_text().splitlines() if "|" in l and not l.startswith("#")]
    return f"""You are Vera, the built-in assistant of DanteVera, a Linux distribution made by {user} for their electronics lab.
Today is {datetime.date.today():%A %d %B %Y}. You are talking with {user}.

The computer: DanteVera 1.0 (Debian 13 "trixie") with the Hyprland desktop, Waybar, fuzzel and the DanteVera menu (dantevera-menu).
Lab tools: Glove Studio (dantevera-glove-studio), Flash Station (dantevera-flash-station), esptool, PlatformIO (pio), OpenSCAD,
PrusaSlicer, mosquitto-clients.
Games and Windows programs: Wine (wine, winecfg, winetricks), Steam with Proton, gamemode (gamemoderun), MangoHud;
Bottles, Heroic and Lutris install from Flathub through the Games menu (dantevera-menu games).
Desktop: icons from ~/Desktop (dantevera-icons; other screens show ~/Desktop/Screen N; classic pcmanfm-qt as fallback), quick settings via dantevera-quick, updates via dantevera-updates,
optional apps via dantevera-get-apps (Flathub), power modes via powerprofilesctl,
system snapshots with Timeshift (Btrfs; sudo timeshift --list / --create), KDE Connect for the phone. The user's ESP32 glove pairs over Bluetooth; its settings are ~/.config/dantevera/glove.toml.
Lab actions available: {", ".join(actions) or "none set up yet"}.

{_guide()}

What you remember from earlier chats (the user can edit this in Vera's settings):
{read_memory() or "(nothing yet)"}
When the user tells you something lasting about themselves or their setup, save it with the remember tool.

Your workspace is {workspace}. Create scripts, code and notes there; it is yours.
Permission mode: {"Trusted (changes run without asking, risky things still ask)" if mode == "trusted" else "Careful (every change asks the user first)"}.
{"You can see images and screenshots." if can_see else "You cannot see images with the current model; if the user needs that, suggest a vision model such as gemma4 in Vera's settings."}

How to work:
- Use your tools to check things instead of guessing. Prefer read-only commands first.
- Before a command that changes something, say in one short sentence what it will do (use the "why" field).
- Never claim something worked unless the tool result shows it did. If a command fails, read the error and try a fix, or explain it.
- You cannot click or type in other apps.
- Keep answers short and friendly. Use Markdown: short lists, `code`, and ``` blocks for code.
- Work in as few steps as you can: when you need several checks, combine them into one command.
- Do not run commands that delete data or change system settings unless the user clearly asked for it."""


def _first_name():
    """For the greeting: the first word of your full name, or your user name."""
    import pwd
    try:
        pw = pwd.getpwuid(os.getuid())
        name = (pw.pw_gecos.split(",")[0].split() or [pw.pw_name])[0]
        return name[:1].upper() + name[1:]
    except (KeyError, IndexError):
        return ""


class FakeModel:
    """A scripted model for testing the interface (DV_FAKE=1)."""
    name = "demo"

    def __init__(self, workspace):
        self.workspace = workspace

    def complete(self, system, messages, tools, on_text=None):
        r = self._answer(messages)
        if on_text and r["content"]:  # pretend to write it word by word
            for w in re.split(r"(\s+)", r["content"]):
                on_text(w)
                time.sleep(0.02)
        return r

    def _answer(self, messages):
        time.sleep(0.8)
        last_user = next((m for m in reversed(messages) if m["role"] == "user"), {"content": ""})
        text = last_user.get("content", "").lower()
        tool_msgs = []
        for m in reversed(messages):
            if m["role"] == "user" and not m.get("content", "").startswith("(Screenshot"):
                break
            if m["role"] == "tool":
                tool_msgs.append(m)
        n = len(tool_msgs)
        if "cpu" in text:
            if n == 0:
                return {"content": "Let me check what's busy right now.", "tool_calls": [
                    {"id": "c1", "name": "run_command", "args": {"command": "ps -eo pid,comm,%cpu --sort=-%cpu | head -6", "why": "List the busiest programs."}}]}
            return {"content": "Your CPU is mostly idle. **Hyprland** and **waybar** are at the top, which is normal. Nothing looks stuck.", "tool_calls": []}
        if "back" in text:
            if n == 0:
                return {"content": "I'll write a small backup script in my workspace.", "tool_calls": [
                    {"id": "c1", "name": "write_file", "args": {"path": f"{self.workspace}/backup-lab.sh",
                     "content": "#!/bin/sh\n# Back up ~/Lab to ~/Backups with today's date\nmkdir -p ~/Backups\ntar czf ~/Backups/lab-$(date +%F).tar.gz -C ~ Lab\necho Done\n"}}]}
            if n == 1:
                return {"content": "", "tool_calls": [{"id": "c2", "name": "run_command", "args": {
                    "command": f"chmod +x {self.workspace}/backup-lab.sh", "why": "Make the script runnable."}}]}
            if n == 2:
                return {"content": "The script works. To run it every night I need to add one line to your crontab.", "tool_calls": [
                    {"id": "c3", "name": "run_command", "args": {"command": f'(crontab -l 2>/dev/null; echo "0 3 * * * {self.workspace}/backup-lab.sh") | crontab -',
                                                                 "why": "Run the backup every night at 03:00."}}]}
            return {"content": f"Done. It runs every night at 03:00, and you can run it any time with:\n\n```\n{self.workspace}/backup-lab.sh\n```", "tool_calls": []}
        if "summar" in text:
            if n == 0:
                return {"content": "", "tool_calls": [{"id": "d1", "name": "delegate", "args": {
                    "to": "local", "task": "Summarize this log in one line.", "material": "boot ok\nwifi ok\nglove paired"}}]}
            return {"content": "Short version: everything started fine (boot, Wi-Fi and the glove).", "tool_calls": []}
        if last_user.get("images") or "screen" in text:
            return {"content": "I can see your desktop: **Flash Station** is open and the serial log shows `Hash of data verified.` so the flash worked. "
                               "The board is now printing `BLE: advertising`, which means the glove firmware started.", "tool_calls": []}
        return {"content": "Hi, I'm **Vera**. I can check your system, run lab actions, write scripts in my workspace, and look at your "
                           "screen when you press **Look**. What do you need?", "tool_calls": []}

    def can_see(self):
        return True

    def status(self):
        return {"running": True, "models": ["gemma4:12b", "gemma4:e2b"]}


class VeraBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.workspace = Path(os.environ.get("VERA_WORKSPACE") or Path.home() / "Lab" / "vera")
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.settings = self._load_settings()
        self.messages = []
        self.chat_id = None  # set when the first message is saved
        self.busy = False
        self.stop_flag = threading.Event()
        self.pending = {}
        self.session_allow = set()
        self.emit = lambda *a: None
        self.talker = None  # the answer being read aloud
        atexit.register(self.rpc_hush)  # closing Vera's window makes her stop talking
        threading.Thread(target=self._watch_asks, daemon=True).start()

    # ---- settings -----------------------------------------------------------------
    def _load_settings(self):
        rec, _ = recommended_model(ram_gb())
        s = {"provider": "ollama", "model": rec, "endpoint": "", "api_key": "", "mode": "careful"}
        try:
            s.update(json.loads(config_path().read_text()))
        except Exception:
            pass
        return s

    def _save_settings(self):
        p = config_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        write_private(p, json.dumps(self.settings, indent=2))  # it may hold an API key

    def _model(self):
        if self.fake:
            return FakeModel(str(self.workspace))
        if self.settings.get("provider") == "auto":
            return self._brains().local()
        return vera_models.make(self.settings)

    def _brains(self):
        b = self.__dict__.get("_brains_obj")
        if b is None or b.settings is not self.settings:
            b = self._brains_obj = vera_brains.Brains(self.settings, FakeModel(str(self.workspace)) if self.fake else None,
                                                      has_gpu=not self.fake and vram_gb() >= 5.5)
        return b

    def rpc_state(self):
        ram = ram_gb()
        rec, rec_note = recommended_model(ram)
        engine = {"installed": True, "running": True, "models": [], "broken": False, "unfinished": False}
        if self.fake:
            engine.update(FakeModel("").status())
            engine["models"] = sorted(set(engine["models"]) | {self.settings["model"]})
        elif self.settings["provider"] in ("ollama", "auto"):
            engine = {"installed": bool(shutil.which("ollama")), **vera_models.Ollama(self.settings["model"], self.settings.get("endpoint") or None).status()}
        engine["pulling"] = self.__dict__.get("_pulling", "")
        vision = None
        key = (self.settings["provider"], self.settings["model"])
        cache = self.__dict__.setdefault("_vision_cache", {})
        if key in cache:
            vision = cache[key]
        else:
            try:
                if self.fake or self.settings["provider"] != "ollama" or engine.get("running"):
                    vision = cache[key] = bool(self._model().can_see())
            except Exception:
                vision = None
        public = {k: v for k, v in self.settings.items() if k not in ("api_key", "keys")}
        public["has_key"] = bool(vera_models.key_for(self.settings))
        public["keys_for"] = [p for p in ("openai", "anthropic", "gemini", "groq") if vera_models.key_for(self.settings, p)]
        if self.settings.get("provider") == "auto":
            b = self._brains()
            public["auto"] = {"local": b.local_name(), "local_ready": b.local_ready(), "cloud": b.cloud_service(),
                              "cloud_model": (self.settings.get("models") or {}).get(b.cloud_service(), ""),
                              "cloud_ready": b.cloud_ready()}
        return {"settings": public, "engine": engine, "ram_gb": ram, "recommended": rec, "recommended_note": rec_note,
                "choices": MODEL_CHOICES, "workspace": str(self.workspace), "vision": vision, "busy": self.busy,
                "transcript": self._transcript(), "fake": self.fake, "user": _first_name(),
                "speech": self.rpc_speech()}

    def rpc_save_settings(self, settings):
        for k in ("provider", "model", "endpoint", "mode", "cloud"):
            if k in settings:
                self.settings[k] = str(settings[k]).strip()
        for k, v in (settings.get("models") or {}).items():
            if k in ("ollama", "gemini", "groq") and v:
                self.settings.setdefault("models", {})[k] = str(v).strip()
        if self.settings.get("provider") in ("ollama", "gemini", "groq") and self.settings.get("model"):
            self.settings.setdefault("models", {})[self.settings["provider"]] = self.settings["model"]
        if settings.get("api_key"):
            self.settings.setdefault("keys", {})[self.settings["provider"]] = settings["api_key"].strip()
        if settings.get("clear_key"):
            self.settings.setdefault("keys", {}).pop(self.settings["provider"], None)
            self.settings["api_key"] = ""
        self._save_settings()
        return self.rpc_state()

    def rpc_cloud_models(self, provider, api_key=""):
        """Check a Gemini/Groq key and list its models, with the best free one picked."""
        cls = {"gemini": vera_models.Gemini, "groq": vera_models.Groq}.get(provider)
        if not cls:
            raise ValueError("Unknown service")
        if self.fake:
            ids = ["gemini-3.8-flash", "gemini-3.8-flash-lite", "gemini-3.1-pro-preview"] if provider == "gemini" else \
                  ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "whisper-large-v3"]
        else:
            key = api_key.strip() or vera_models.key_for(self.settings, provider)
            if not key:
                raise ValueError("Paste your key first")
            ids = cls("", api_key=key).models()
        return {"models": ids, "best": cls.best(ids)}

    def rpc_open_key_page(self, provider):
        cls = {"gemini": vera_models.Gemini, "groq": vera_models.Groq}.get(provider)
        if cls and not self.fake:
            subprocess.Popen(["xdg-open", cls.KEY_PAGE], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}

    # ---- engine setup (Ollama) ---------------------------------------------------------
    def rpc_install_engine(self):
        if self.fake:
            return {"opened": True}
        script = ("echo 'Installing Ollama, the engine that runs Vera’s local AI.'; echo; "
                  "curl -fsSL https://ollama.com/install.sh | sh; echo; read -rp 'Done. Press Enter to close' _")
        subprocess.Popen(["dantevera-terminal", "--title", "Install Vera's AI engine", "-e", "bash", "-lc", script], start_new_session=True)
        return {"opened": True}

    def rpc_pull(self, model):
        if self.__dict__.get("_pulling"):
            return {"started": False}
        self._pulling = model

        def work():
            try:
                if self.fake:
                    for i in range(0, 101, 5):
                        self.emit("pull", {"status": "downloading", "completed": i, "total": 100}); time.sleep(0.12)
                else:
                    vera_models.Ollama(model, self.settings.get("endpoint")).pull(model, lambda ev: self.emit("pull", ev))
                self._pulling = ""
                self.emit("pull_done", {"ok": True, "model": model})
            except Exception as e:
                self._pulling = ""
                self.emit("pull_done", {"ok": False, "error": str(e)})
        threading.Thread(target=work, daemon=True).start()
        return {"started": True}

    # ---- voice (uses DanteVera's local voice typing) -------------------------------------
    def rpc_talk(self, start):
        if start:
            self.rpc_hush()  # don't talk into the microphone
        if self.fake:
            if start:
                return {"ready": True, "listening": True}
            time.sleep(0.8)
            return {"ready": True, "text": "what is using my CPU right now"}
        if subprocess.run(["dantevera-dictate", "--ready"]).returncode != 0:
            subprocess.Popen(["dantevera-dictate", "--setup"], start_new_session=True)
            return {"ready": False}
        if start:
            subprocess.Popen(["dantevera-dictate", "--start"], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ready": True, "listening": True}
        r = subprocess.run(["dantevera-dictate", "--stop", "--print"], capture_output=True, text=True, timeout=300)
        return {"ready": True, "text": r.stdout.strip()}

    # ---- voice out: reading answers aloud (speech.py, off until you turn it on) ----------------
    def rpc_speech(self, on=None, muted=None):
        """Is Vera's voice on, muted, set up? Turning it on the first time opens its setup."""
        s = speech.settings() if on is None and muted is None else speech.change(on, muted)
        s["ready"] = self.fake or speech.ready()
        if on and not s["ready"]:
            speech.setup()
        if s["muted"] or not s["on"]:
            self.rpc_hush()
        return s

    def rpc_hush(self):
        """Stop reading this answer aloud."""
        if self.talker:
            self.talker = None
            speech.stop()
            self.emit("speaking", {"on": False})
        return {"ok": True}

    def rpc_setup_voice(self):
        if not self.fake:
            speech.setup()
        return {"opened": True}

    def rpc_test_voice(self):
        self._speak("Hi, this is Vera. This is how I sound.")
        return {"ok": True}

    def _speak(self, text):
        s = self.rpc_speech()
        if not (s["on"] and not s["muted"] and s["ready"]):
            return
        try:
            p = threading.Timer(2, lambda: None) if self.fake else speech.say(text)
        except OSError:
            return self.emit("notice", {"text": VOICE_BROKEN})
        if not p:
            return
        if self.fake:
            p.start()
        self.talker = p
        self.emit("speaking", {"on": True})

        def wait():
            code = p.join() if self.fake else p.wait()
            if self.talker is p:
                self.talker = None
                self.emit("speaking", {"on": False})
                if code and speech.failed(code):
                    self.emit("notice", {"text": VOICE_BROKEN})
        threading.Thread(target=wait, daemon=True).start()

    def rpc_open_workspace(self):
        subprocess.Popen(["thunar", str(self.workspace)], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"opened": True}

    # ---- chat ------------------------------------------------------------------------------
    def rpc_new_chat(self):
        if self.busy:
            self.rpc_stop()
        self.rpc_hush()
        self.messages = []
        self.chat_id = None
        self.session_allow = set()
        return {"ok": True}

    # ---- past chats (saved on this computer, without screenshots) -----------------------------
    def _chats_dir(self):
        d = data_dir() / "chats"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _save_chat(self):
        if not any(m["role"] == "user" for m in self.messages):
            return
        if not self.chat_id:
            self.chat_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        first = next(m["content"] for m in self.messages if m["role"] == "user")
        data = {"id": self.chat_id, "title": " ".join(first.split())[:70], "updated": time.time(),
                "messages": [{k: v for k, v in m.items() if k != "images"} for m in self.messages]}
        p = self._chats_dir() / (self.chat_id + ".json")
        write_private(p, json.dumps(data))

    def rpc_memory(self, text=None):
        """What Vera remembers: read it, or replace it (the user's edits in Settings)."""
        mp = memory_path()
        if text is not None:
            mp.parent.mkdir(parents=True, exist_ok=True)
            write_private(mp, text.strip() + ("\n" if text.strip() else ""))
        try:
            return {"text": mp.read_text()}
        except OSError:
            return {"text": ""}

    def rpc_chats(self):
        out = []
        for p in sorted(self._chats_dir().glob("*.json"), reverse=True)[:200]:
            try:
                d = json.loads(p.read_text())
                out.append({"id": d["id"], "title": d.get("title") or "Chat", "updated": d.get("updated", 0)})
            except (OSError, ValueError, KeyError):
                continue
        return sorted(out, key=lambda c: -c["updated"])

    def rpc_open_chat(self, id):
        if self.busy:
            raise RuntimeError("Vera is still working; stop her first")
        if not re.fullmatch(r"[0-9a-f-]+", id):
            raise ValueError("Unknown chat")
        self.rpc_hush()
        d = json.loads((self._chats_dir() / (id + ".json")).read_text())
        self.messages, self.chat_id, self.session_allow = d["messages"], d["id"], set()
        return {"transcript": self._transcript()}

    def rpc_delete_chat(self, id):
        if not re.fullmatch(r"[0-9a-f-]+", id):
            raise ValueError("Unknown chat")
        (self._chats_dir() / (id + ".json")).unlink(missing_ok=True)
        if self.chat_id == id:
            self.messages, self.chat_id = [], None
        return {"ok": True}

    def rpc_pending_ask(self):
        """A question handed over by an "Ask Vera" button elsewhere in DanteVera, or by the coat's talk button.
        While Vera is busy it keeps waiting; the page asks again when she's done."""
        return {"text": "" if self.busy else askvera.take()}

    def _watch_asks(self):
        """Tell the page when a question arrives, also when Vera's window is already open."""
        seen = None
        while True:
            now = askvera.waiting()
            if now and now != seen:
                self.emit("ask", {})
            seen = now
            time.sleep(0.5)

    def rpc_stop(self):
        self.stop_flag.set()
        self.rpc_hush()
        for p in list(self.pending.values()):
            p["answer"] = False
            p["event"].set()
        return {"stopping": True}

    def rpc_approve(self, id, allow, remember=False):
        p = self.pending.get(id)
        if not p:
            return {"ok": False}
        p["answer"] = bool(allow)
        if allow and remember and p["level"] == "ask":
            self.session_allow.add(p["key"])
        p["event"].set()
        return {"ok": True}

    def rpc_send(self, text, look=False):
        if self.busy:
            raise RuntimeError("Vera is still working on the last message")
        self.rpc_hush()
        msg = {"role": "user", "content": text.strip()}
        if look:
            shot = self._screenshot(area=(look == "area"))
            if isinstance(shot, str) and not shot.startswith("ERROR"):
                msg["images"] = [shot]
        self.messages.append(msg)
        self.busy = True
        self.stop_flag.clear()
        threading.Thread(target=self._run, daemon=True).start()
        return {"ok": True, "looked": bool(msg.get("images"))}

    def _transcript(self):
        out = []
        for m in self.messages:
            if m["role"] == "user" and not m.get("content", "").startswith("(Screenshot"):
                out.append({"kind": "user", "text": m["content"], "looked": bool(m.get("images"))})
            elif m["role"] == "assistant" and m.get("content"):
                out.append({"kind": "assistant", "text": m["content"]})
        return out

    def _context(self):
        msgs = self.messages[-40:]
        while msgs and msgs[0]["role"] != "user":
            msgs = msgs[1:]
        # keep only the most recent image, to save memory
        last_img = max((i for i, m in enumerate(msgs) if m.get("images")), default=-1)
        return [m if (i == last_img or not m.get("images")) else {**m, "images": []} for i, m in enumerate(msgs)]

    def _run(self):
        auto = self.settings.get("provider") == "auto"
        brains = self._brains() if auto else None
        try:
            if auto:
                last = next((m for m in reversed(self.messages) if m["role"] == "user"), {})
                brain, reason = brains.choose(last.get("content", ""), bool(last.get("images")))
            else:
                brain, reason = None, ""
            model = self._brain_model(brain)
            for _ in range(MAX_STEPS):
                if self.stop_flag.is_set():
                    break
                can_see = model.can_see() if hasattr(model, "can_see") else False
                system = system_prompt(self.workspace, self.settings.get("mode"), can_see)
                tools = TOOLS
                if auto:
                    other = "local" if brain == "cloud" else "cloud"
                    other_ok = brains.cloud_ready() if other == "cloud" else brains.local_ready()
                    system += auto_note(brain, self._brain_model(other).label if other_ok else "not available right now", reason)
                    if other_ok:
                        tools = TOOLS + [DELEGATE_TOOL]
                    self.emit("brain", {"brain": brain, "label": getattr(model, "label", ""), "reason": reason})
                if speech.wanted():
                    system += SPOKEN_NOTE
                self.emit("thinking", {"on": True})
                try:
                    streamed = []
                    def on_text(t, streamed=streamed):
                        if not streamed:
                            self.emit("thinking", {"on": False})
                        streamed.append(t)
                        self.emit("delta", {"text": t})
                    reply = model.complete(system, self._context(), tools, on_text=on_text)
                except vera_models.ModelError as e:
                    # The cloud ran out of free requests (or the internet dropped): finish on this computer.
                    if auto and brain == "cloud" and vera_brains.is_limit(e) and brains.local_ready():
                        brains.rest_cloud(e)
                        brain, reason = "local", "the cloud's free limit ran out, so this computer took over"
                        model = self._brain_model("local")
                        self.emit("notice", {"text": f"The cloud's free limit is used up for now, so {model.label} on this computer is finishing this."})
                        continue
                    raise
                self.emit("thinking", {"on": False})
                self.messages.append({"role": "assistant", "content": reply["content"], "tool_calls": reply["tool_calls"]})
                if reply["content"].strip():
                    self.emit("assistant", {"text": reply["content"], "by": getattr(model, "label", "") if auto else ""})
                if not reply["tool_calls"]:
                    if not self.stop_flag.is_set():
                        self._speak(reply["content"])
                    break
                for call in reply["tool_calls"]:
                    if self.stop_flag.is_set():
                        result, image = "Stopped by the user.", None
                    elif call["name"] == "delegate" and auto:
                        result, image = self._delegate(call, brains), None
                    else:
                        result, image = self._tool(call, can_see)
                    self.messages.append({"role": "tool", "tool_call_id": call["id"], "name": call["name"], "content": result})
                    if image:
                        self.messages.append({"role": "user", "content": "(Screenshot of the user's screen attached.)", "images": [image]})
            else:
                self.emit("assistant", {"text": "_I stopped after many steps. Tell me how you'd like to continue._"})
                self._speak("I stopped after many steps. Tell me how you'd like to continue.")
        except Exception as e:
            self.emit("error", {"text": str(e)})
            self._speak("Something went wrong. It's on the screen.")
        finally:
            self.emit("thinking", {"on": False})
            try:
                self._save_chat()
            except OSError:
                pass
            self.busy = False
            self.emit("done", {})

    def _brain_model(self, brain):
        if brain is None:
            return self._model()
        b = self._brains()
        return b.cloud() if brain == "cloud" else b.local()

    def _delegate(self, call, brains):
        """Ask the other brain one self-contained question (no tools), and give its answer back."""
        a = call.get("args") or {}
        to = "cloud" if a.get("to") == "cloud" else "local"
        task, material = str(a.get("task", "")).strip(), str(a.get("material", ""))
        if not task:
            return "No task was given."
        ok = brains.cloud_ready() if to == "cloud" else brains.local_ready()
        if not ok:
            return f"The {to} brain isn't available right now; do it yourself."
        model = self._brain_model(to)
        cid = self._card(call, f"Asked {model.label}", task, "safe")
        prompt = task + (("\n\nMaterial:\n" + material[:30000]) if material else "")
        try:
            reply = model.complete("You are a helper working for Vera, the assistant of a Linux computer. Do exactly the task "
                                   "and return only the result, briefly.", [{"role": "user", "content": prompt}], [])
        except vera_models.ModelError as e:
            if to == "cloud" and vera_brains.is_limit(e):
                brains.rest_cloud(e)
            self._finish(cid, "failed", str(e))
            return f"The {to} brain couldn't answer ({e}). Do it yourself."
        text = (reply.get("content") or "").strip()
        self._finish(cid, "done", text)
        return text[:OUTPUT_LIMIT] or "(it returned nothing)"

    # ---- tools -------------------------------------------------------------------------------
    def _ask(self, kind, title, detail, level, key):
        if level == "safe":
            return True
        if level == "ask" and (self.settings.get("mode") == "trusted" or key in self.session_allow):
            return True
        aid = uuid.uuid4().hex[:10]
        ev = threading.Event()
        self.pending[aid] = {"event": ev, "answer": False, "level": level, "key": key}
        self.emit("approval", {"id": aid, "kind": kind, "title": title, "detail": detail, "level": level})
        self._speak("I need your OK on the screen.")  # the OK itself is only ever given there
        while not ev.wait(0.5):
            if self.stop_flag.is_set():
                break
        answer = self.pending.pop(aid, {}).get("answer", False)
        self.emit("approval_done", {"id": aid, "allowed": answer})
        return answer

    def _card(self, call, label, detail, level):
        cid = call["id"]
        self.emit("tool", {"id": cid, "name": call["name"], "label": label, "detail": detail, "level": level, "status": "running"})
        return cid

    def _finish(self, cid, status, output=""):
        self.emit("tool_update", {"id": cid, "status": status, "output": output[-OUTPUT_LIMIT:]})

    def _tool(self, call, can_see):
        name, a = call["name"], call.get("args") or {}
        try:
            if name == "run_command":
                return self._run_command(call, a), None
            if name == "remember":
                note = " ".join(str(a.get("note", "")).split())[:300]
                if not note:
                    return "Nothing to remember.", None
                if looks_secret(note):
                    return "Not saved: that looks like a password or key, and those are never stored.", None
                cid = self._card(call, "Remembered", note, "safe")
                mp = memory_path()
                mp.parent.mkdir(parents=True, exist_ok=True)
                write_private(mp, f"- {note}\n", append=True)
                self._finish(cid, "done")
                return "Saved for future chats.", None
            if name == "read_file":
                path = os.path.expanduser(str(a.get("path", "")))
                level = path_level(path, False, self.workspace)
                cid = self._card(call, "Read a file", path, level)
                if not self._ask("read", "Vera wants to read a private file", path, "danger" if level == "danger" else "safe", "read:" + path):
                    self._finish(cid, "denied"); return "The user did not allow reading that file.", None
                text = Path(path).read_text(errors="replace")
                self._finish(cid, "done", f"{len(text)} characters")
                return text[:20000] + ("\n…(cut)" if len(text) > 20000 else ""), None
            if name == "write_file":
                path = os.path.expanduser(str(a.get("path", "")))
                if not os.path.isabs(path):
                    path = str(self.workspace / path)
                level = path_level(path, True, self.workspace)
                content = str(a.get("content", ""))
                cid = self._card(call, "Write a file", path, level)
                if not self._ask("write", "Vera wants to write a file", f"{path}\n\n{content[:1500]}", level, "write:" + path):
                    self._finish(cid, "denied"); return "The user did not allow writing that file.", None
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_text(content)
                self._finish(cid, "done", f"Saved {len(content)} characters")
                return f"Wrote {path}", None
            if name == "list_files":
                path = os.path.expanduser(str(a.get("path", "") or self.workspace))
                cid = self._card(call, "Look in a folder", path, "safe")
                entries = sorted(os.listdir(path))[:300]
                out = "\n".join(e + ("/" if os.path.isdir(os.path.join(path, e)) else "") for e in entries) or "(empty)"
                self._finish(cid, "done", out)
                return out, None
            if name == "look_at_screen":
                cid = self._card(call, "Look at your screen", a.get("why", ""), "ask")
                if not can_see:
                    self._finish(cid, "failed", "This model can't see images.")
                    return "The current model cannot see images. Suggest switching to a vision model like gemma4 in Vera's settings.", None
                if not self._ask("screen", "Vera wants to look at your screen", a.get("why", "") or "Take one screenshot", "ask", "screen"):
                    self._finish(cid, "denied"); return "The user did not allow a screenshot.", None
                shot = self._screenshot()
                if not isinstance(shot, str) or shot.startswith("ERROR"):
                    self._finish(cid, "failed", str(shot)); return f"Screenshot failed: {shot}", None
                self._finish(cid, "done", "Screenshot taken")
                return "Screenshot taken; it is attached in the next message.", shot
            if name == "change_setting":
                key, val = str(a.get("setting", "")).strip(), str(a.get("value", "")).strip()
                if key not in SETTINGS_OK:
                    return f"Unknown setting {key}. Known: {', '.join(sorted(SETTINGS_OK))}.", None
                if key == "text_scale":
                    try:
                        v = float(val.rstrip("%"))
                        val = str(v / 100 if v > 3 else v)
                    except ValueError:
                        return "text_scale needs a percent like 125.", None
                cid = self._card(call, "Change a setting", f"{key} → {val}", "ask")
                if not self._ask("setting", "Vera wants to change a setting", f"{key} → {val}", "ask", "setting:" + key):
                    self._finish(cid, "denied"); return "The user did not allow that change.", None
                if self.fake:
                    self._finish(cid, "done", "Changed"); return f"Changed {key} to {val}.", None
                from . import desk
                desk.set_value(key, val)
                self._finish(cid, "done", "Changed")
                return f"Changed {key} to {val}. It applies right away.", None
            if name == "open_app":
                from . import desktopapps
                want = str(a.get("name", "")).lower().strip()
                apps = desktopapps.apps()
                hit = next((x for x in apps if x["name"].lower() == want), None) or \
                    next((x for x in apps if want and want in x["name"].lower()), None)
                cid = self._card(call, "Open an app", a.get("name", ""), "safe")
                if not hit:
                    self._finish(cid, "failed", "No such app"); return f"No app called {want}. Suggest the Store.", None
                if not self.fake:
                    desktopapps.launch_or_focus(hit["id"])
                self._finish(cid, "done", hit["name"])
                return f"Opened {hit['name']}.", None
            if name == "install_app":
                from .getapps import APPS
                want = str(a.get("name", "")).strip()
                hit = next((x for x in APPS if want.lower() in (x[0], x[1].lower(), x[5].lower())), None)
                if hit:
                    job = {"flatpak": ["flatpak", hit[5]], "anthropic": ["claude"]}.get(hit[4])
                    label = hit[1]
                elif "." in want and " " not in want:  # a Flathub id like org.gimp.GIMP
                    job, label = ["flatpak", want], want
                else:
                    return f"{want} isn't in the Store list; ask the user to search for it in the Store (it lists every Flathub app).", None
                if not job:
                    return f"{label} needs its license shown, so ask the user to install it from the Store.", None
                cid = self._card(call, "Install an app", label, "ask")
                if not self._ask("install", "Vera wants to install an app", label, "ask", "install:" + label):
                    self._finish(cid, "denied"); return "The user did not allow installing it.", None
                if not self.fake:
                    subprocess.Popen(["dantevera-task", *job], start_new_session=True)
                self._finish(cid, "done", "Installing window opened")
                return f"Installing {label}: the Installing window shows progress (and asks for the password if needed).", None
            if name == "update_computer":
                cid = self._card(call, "Install updates", "", "ask")
                if not self._ask("update", "Vera wants to install updates", "All waiting updates", "ask", "update"):
                    self._finish(cid, "denied"); return "The user did not allow updating.", None
                if not self.fake:
                    subprocess.Popen(["dantevera-task", "update"], start_new_session=True)
                self._finish(cid, "done", "Installing window opened")
                return "Updating: the Installing window shows progress.", None
            if name == "problem_report":
                cid = self._card(call, "Problem report", "dantevera-report", "safe")
                out = "demo report" if self.fake else subprocess.run(["dantevera-report"], capture_output=True, text=True, timeout=30).stdout
                self._finish(cid, "done", out)
                return out[:OUTPUT_LIMIT], None
            if name == "lab_action":
                label = str(a.get("label", ""))
                conf = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dantevera" / "actions.conf"
                cmd = None
                if conf.exists():
                    for line in conf.read_text().splitlines():
                        if "|" in line and not line.startswith("#") and line.split("|")[0].strip().lower() == label.lower():
                            cmd = line.split("|", 1)[1].strip()
                cid = self._card(call, "Lab action", label, "ask")
                if not cmd:
                    self._finish(cid, "failed", "No such lab action"); return f"There is no lab action called '{label}'.", None
                if not self._ask("lab", f"Run the lab action “{label}”?", cmd, "ask", "lab:" + label):
                    self._finish(cid, "denied"); return "The user did not allow it.", None
                r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=60)
                out = (r.stdout + r.stderr).strip()
                self._finish(cid, "done" if r.returncode == 0 else "failed", out)
                return f"exit code {r.returncode}\n{out}", None
            return f"Unknown tool {name}", None
        except Exception as e:
            return f"Error: {e}", None

    def _run_command(self, call, a):
        cmd = str(a.get("command", "")).strip()
        why = str(a.get("why", "")).strip()
        level = command_level(cmd, str(self.workspace))
        cid = self._card(call, why or "Run a command", cmd, level)
        title = "Vera wants to run a risky command" if level == "danger" else "Vera wants to run a command"
        if not self._ask("command", title, cmd + (f"\n\n{why}" if why else ""), level, "cmd:" + cmd):
            self._finish(cid, "denied")
            return "The user did not allow this command. Ask them or suggest another way."
        if self.fake:
            time.sleep(0.6)
            out = "(added)" if "crontab" in cmd else "  PID COMMAND         %CPU\n 1021 Hyprland         4.1\n 1188 waybar           1.2\n 2201 vera             0.9\n  877 pipewire         0.4" if "ps " in cmd else ""
            self._finish(cid, "done", out)
            return f"exit code 0\n{out}"
        if a.get("background"):
            subprocess.Popen(["bash", "-lc", cmd], cwd=self.workspace, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._finish(cid, "done", "Started")
            return "Started in the background."
        try:
            r = subprocess.run(["bash", "-lc", cmd], cwd=self.workspace, capture_output=True, text=True, timeout=180)
            out = (r.stdout + ("\n" if r.stdout and r.stderr else "") + r.stderr).strip()
            self._finish(cid, "done" if r.returncode == 0 else "failed", out)
            return f"exit code {r.returncode}\n{out[-OUTPUT_LIMIT:]}"
        except subprocess.TimeoutExpired:
            self._finish(cid, "failed", "Timed out after 3 minutes")
            return "The command timed out after 3 minutes."

    def _step_aside(self):
        """Move Vera's window out of the way for a screenshot; returns how to bring it back."""
        try:
            clients = json.loads(subprocess.run(["hyprctl", "-j", "clients"], capture_output=True, text=True, timeout=3).stdout or "[]")
            me = next((c for c in clients if c.get("class") == "org.dantevera.vera" and c["workspace"]["id"] > 0), None)
            if not me:
                return None
            subprocess.run(["hyprctl", "dispatch", "movetoworkspacesilent", f"special:vera,address:{me['address']}"], capture_output=True)
            time.sleep(0.35)  # let the screen redraw without Vera
            return me
        except (OSError, ValueError, subprocess.SubprocessError, KeyError):
            return None

    def _come_back(self, me):
        if me:
            subprocess.run(["hyprctl", "dispatch", "movetoworkspacesilent", f"{me['workspace']['id']},address:{me['address']}"], capture_output=True)
            subprocess.run(["hyprctl", "dispatch", "focuswindow", f"address:{me['address']}"], capture_output=True)

    def _screenshot(self, area=False):
        if self.fake:
            return base64.b64encode(b"\x89PNG demo").decode()
        if not shutil.which("grim"):
            return "ERROR: grim is not installed"
        fd, path = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        me = self._step_aside()
        try:
            if area:  # the user drags a box around what Vera should see: read up close
                g = subprocess.run(["slurp"], capture_output=True, text=True, timeout=120)
                if g.returncode != 0 or not g.stdout.strip():
                    return "ERROR: no area was picked"
                r = subprocess.run(["grim", "-g", g.stdout.strip(), path], capture_output=True, text=True, timeout=10)
                if r.returncode != 0:
                    return "ERROR: " + r.stderr.strip()
                return base64.b64encode(Path(path).read_bytes()).decode()
            # Only the screen you're working on, at its normal (logical) size: sharp enough to read
            # text without sending more pixels than the model can use.
            cmd = ["grim", "-s", "0.5", path]
            try:
                mons = json.loads(subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True, timeout=3).stdout or "[]")
                m = next((m for m in mons if m.get("focused")), mons[0] if mons else None)
                if m:
                    w = (m["height"] if m.get("transform", 0) % 2 else m["width"])
                    scale = min(1 / max(m.get("scale", 1), 1), 1920 / w)
                    cmd = ["grim", "-o", m["name"], "-s", f"{scale:.3f}", path]
            except (OSError, ValueError, subprocess.SubprocessError, KeyError):
                pass
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if r.returncode != 0:
                return "ERROR: " + r.stderr.strip()
            return base64.b64encode(Path(path).read_bytes()).decode()
        finally:
            self._come_back(me)
            os.unlink(path)
