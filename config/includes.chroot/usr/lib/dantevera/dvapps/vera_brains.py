"""Vera's Auto mode: two brains, and choosing between them.

  local  the model on this computer (Ollama): private, offline, no limits, but smaller.
  cloud  a free cloud model (Gemini or Groq): smarter and quicker on weak PCs, but limited per minute/day.

For each message Vera decides which brain should lead (no extra request: judged from the message
itself). Private things stay local. On a computer without a graphics card for AI everything else goes to
the cloud (the local model would take minutes); with one, quick or simple things stay local and
hard jobs (scripts, errors, setup, screenshots) go to the cloud. If the cloud's free limit runs out mid-task, the local brain finishes the task, and
the cloud rests for a while. Either brain can hand a self-contained piece of work to the other with
the `delegate` tool.
"""
import json
import re
import time
import urllib.request

from . import vera_models

CLOUD_SERVICES = {"gemini": vera_models.Gemini, "groq": vera_models.Groq}

PRIVATE = re.compile(r"\b(password|passcode|pin\b|secret|private|bank|credit card|ssn|social security|medical|diary)", re.I)
HARD = re.compile(
    r"\b(script|code|program|function|bug|debug|error|fail|broken|crash|doesn'?t work|won'?t|fix|why|install|set ?up|"
    r"configure|compile|build|plan|compare|explain|analy[sz]e|optimi[sz]e|migrate|automate|every (night|day|hour)|"
    r"game|wine|proton|driver|partition|disk|network|wi-?fi)\b", re.I)


def describe(model):
    return getattr(model, "label", None) or getattr(model, "model", "") or getattr(model, "name", "")


class Brains:
    def __init__(self, settings, fake_model=None, has_gpu=False):
        self.settings = settings
        self.fake = fake_model
        self.has_gpu = has_gpu  # a quick look by the local model costs ~1 s on a graphics card, too long on a CPU
        self.cloud_rest_until = 0.0  # after a limit, let the cloud rest

    # ---- the two models -----------------------------------------------------------------------
    def local(self):
        if self.fake:
            return _Labelled(self.fake, "this computer (demo)")
        m = vera_models.Ollama(self.local_name(), self.settings.get("endpoint") or None)
        return _Labelled(m, self.local_name())

    def local_name(self):
        return (self.settings.get("models") or {}).get("ollama") or self.settings.get("local_model") or "gemma4:e4b"

    def cloud_service(self):
        return self.settings.get("cloud") if self.settings.get("cloud") in CLOUD_SERVICES else "gemini"

    def cloud(self):
        svc = self.cloud_service()
        name = (self.settings.get("models") or {}).get(svc, "")
        if self.fake:
            return _Labelled(self.fake, f"{svc.title()} (demo)")
        m = CLOUD_SERVICES[svc](name, api_key=vera_models.key_for(self.settings, svc))
        m.wait_on_limit = False  # in Auto, hand over to the local brain instead of waiting
        return _Labelled(m, {"gemini": "Gemini", "groq": "Groq"}[svc])

    def local_ready(self):
        if self.fake:
            return True
        try:
            st = vera_models.Ollama(self.local_name(), self.settings.get("endpoint") or None).status()
        except Exception:
            return False
        want = self.local_name() if ":" in self.local_name() else self.local_name() + ":latest"
        return bool(st.get("running")) and want in st.get("models", [])

    def cloud_ready(self):
        if time.time() < self.cloud_rest_until:
            return False
        svc = self.cloud_service()
        return bool(self.fake or (vera_models.key_for(self.settings, svc) and (self.settings.get("models") or {}).get(svc)))

    # ---- choosing -----------------------------------------------------------------------------
    def choose(self, text, has_image):
        """('local'|'cloud', reason) for a new message."""
        local_ok, cloud_ok = self.local_ready(), self.cloud_ready()
        if not cloud_ok and not local_ok:
            raise vera_models.ModelError("Neither brain is ready: the local engine isn't running and the cloud has no key "
                                         "(or its limit is used up). Open Settings at the top of Vera's window.")
        if not cloud_ok:
            return "local", "the cloud isn't available right now" if self.cloud_rest_until else "no cloud key"
        if not local_ok:
            return "cloud", "the local model isn't ready"
        if PRIVATE.search(text):
            return "local", "it sounds private, so it stays on this computer"
        if has_image:
            return "cloud", "reading a screenshot is more accurate in the cloud"
        if not self.has_gpu:  # without a graphics card the local model can take minutes; the cloud takes seconds
            return "cloud", "this computer has no graphics card for AI, so the cloud answers much faster"
        if len(text) > 220 or HARD.search(text) or text.count("?") > 1:
            return "cloud", "it looks like a bigger job"
        if self.has_gpu and len(text.split()) > 3:
            verdict = self._judge(text)
            if verdict == "HARD":
                return "cloud", "the local model judged it a harder job"
            if verdict == "EASY":
                return "local", "the local model judged it quick"
        return "local", "it's quick, so this computer handles it"

    def _judge(self, text):
        """Ask the local model, in one word, whether a request is EASY or HARD (None if it can't say quickly)."""
        if self.fake:
            return None
        base = (self.settings.get("endpoint") or "http://127.0.0.1:11434").rstrip("/")
        payload = {"model": self.local_name(), "stream": False, "think": False, "keep_alive": "10m",
                   "options": {"num_predict": 4, "temperature": 0},
                   "prompt": "You sort requests for a computer assistant. HARD means it needs several steps, careful "
                             "reasoning, code, or troubleshooting. EASY means a quick answer or one simple action.\n"
                             f"Request: {text[:500]}\nAnswer with one word, EASY or HARD:"}
        try:
            req = urllib.request.Request(base + "/api/generate", data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                out = json.loads(r.read()).get("response", "").upper()
        except Exception:
            return None
        return "HARD" if "HARD" in out else "EASY" if "EASY" in out else None

    def rest_cloud(self, err):
        """The cloud hit a limit: rest a minute (or an hour when the daily limit is gone)."""
        daily = re.search(r"per ?day|daily|quota", str(err), re.I)
        self.cloud_rest_until = time.time() + (3600 if daily else 60)


class _Labelled:
    """A model with a human name for the brain label under answers."""

    def __init__(self, model, label):
        self.m, self.label = model, label

    def complete(self, *a, **k):
        return self.m.complete(*a, **k)

    def can_see(self):
        return self.m.can_see() if hasattr(self.m, "can_see") else False


def is_limit(err):
    s = str(err)
    return s.startswith("429") or "free limit" in s or "Couldn't reach" in s or "timed out" in s \
        or vera_models.is_busy(s) or "servers are busy" in s
