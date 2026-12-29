"""Vera's model providers. Each takes the same conversation and returns the same shape,
so the model is interchangeable:

  ollama     - local models through Ollama (default; private, offline)
  openai     - any OpenAI-compatible server (llama.cpp server, LM Studio, vLLM, OpenAI…)
  anthropic  - Claude through an API key (cloud)

Conversation messages (provider-neutral):
  {"role": "user", "content": str, "images": [base64 png, ...]}
  {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "args": dict}]}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}

complete() returns {"content": str, "tool_calls": [{"id", "name", "args"}]}.
"""
import json
import os
import time
import re
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from .desktopapps import write_safely

TIMEOUT = 600  # small local models on a CPU can be slow


class ModelError(RuntimeError):
    pass


def is_busy(err):
    """The service is overloaded right now ("high demand", 503): worth another try in a moment."""
    s = str(err)
    if s.startswith("429"):
        return False
    return bool(re.search(r"(^|\D)(500|502|503|504)(\D|$)", s[:40]) or re.search(r"'code': (500|502|503|504)", s)) \
        or any(w in s.lower() for w in ("overloaded", "high demand", "unavailable", "high traffic"))


BUSY_TEXT = ("The cloud model's servers are busy right now (high traffic on Google's side, not a problem on this "
             "computer). Try again in a minute, or switch Vera to this computer in Settings.")


def _post(url, payload, headers=None, timeout=TIMEOUT):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:400]
        raise ModelError(f"{e.code} from the model server: {body}")
    except urllib.error.URLError as e:
        raise ModelError(f"Couldn't reach the model server at {url}: {e.reason}")


def _stream(url, payload, headers=None):
    """POST and yield the response line by line (for answers that appear as they're written)."""
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        r = urllib.request.urlopen(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:400]
        raise ModelError(f"{e.code} from the model server: {body}")
    except urllib.error.URLError as e:
        raise ModelError(f"Couldn't reach the model server at {url}: {e.reason}")
    with r:
        for raw in r:
            line = raw.decode(errors="replace").strip()
            if line:
                yield line


def _get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def _ram_gb():
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 1048576
    except OSError:
        pass
    return 16


def _new_id():
    return "call_" + uuid.uuid4().hex[:12]


# ----------------------------------------------------------------------------- Ollama
def full_name(model):
    return model if ":" in model else model + ":latest"


def _pulls_file():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dantevera" / "vera-downloads.json"


def _boot():
    """(this start's id, when the computer started)"""
    try:
        up = float(Path("/proc/uptime").read_text().split()[0])
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip(), time.time() - up
    except (OSError, ValueError, IndexError):
        return "", 0.0


def started_pulls():
    """Downloads that were started and not finished: {model: id of the start of the computer it was in}."""
    try:
        d = json.loads(_pulls_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def note_pull(model, on):
    d = started_pulls()
    d.pop(full_name(model), None)
    if on:
        d[full_name(model)] = _boot()[0]
    try:
        _pulls_file().parent.mkdir(parents=True, exist_ok=True)
        write_safely(_pulls_file(), json.dumps(d))
    except OSError:
        pass                              # only a reminder: the download itself matters more


def cut_off(model, modified_at):
    """The computer went off before this model was safely on the disk. It can look fine and still have holes.
    If it was downloaded again since then (in a terminal), it's fine and the note goes away."""
    was = started_pulls().get(model)
    boot, since = _boot()
    if was is None or not boot or was == boot:
        return False
    try:
        if datetime.fromisoformat(modified_at).timestamp() < since:
            return True
    except (ValueError, TypeError):
        return False
    note_pull(model, False)
    return False


class Ollama:
    name = "ollama"

    def __init__(self, model, endpoint="http://127.0.0.1:11434", **_):
        self.model = model
        self.base = (endpoint or "http://127.0.0.1:11434").rstrip("/")

    def complete(self, system, messages, tools, on_text=None):
        msgs = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                x = {"role": "user", "content": m.get("content", "")}
                if m.get("images"):
                    x["images"] = m["images"]
                msgs.append(x)
            elif m["role"] == "assistant":
                x = {"role": "assistant", "content": m.get("content", "")}
                if m.get("tool_calls"):
                    x["tool_calls"] = [{"function": {"name": c["name"], "arguments": c["args"]}} for c in m["tool_calls"]]
                msgs.append(x)
            elif m["role"] == "tool":
                msgs.append({"role": "tool", "content": m["content"], "tool_name": m.get("name", "")})
        payload = {"model": self.model, "messages": msgs, "stream": False, "options": {"num_ctx": 16384},
                   # On smaller machines, give the model's memory back sooner after a chat.
                   "keep_alive": "3m" if _ram_gb() < 16 else "10m"}
        if tools:
            payload["tools"] = [{"type": "function", "function": t} for t in tools]
        if on_text:
            payload["stream"] = True
            text, raw_calls = "", []
            for line in _stream(self.base + "/api/chat", payload):
                try:
                    part = json.loads(line)
                except ValueError:
                    continue
                if part.get("error"):
                    raise ModelError(str(part["error"]))
                m = part.get("message") or {}
                if m.get("content"):
                    text += m["content"]
                    on_text(m["content"])
                raw_calls += m.get("tool_calls") or []
            msg = {"content": text, "tool_calls": raw_calls}
        else:
            msg = _post(self.base + "/api/chat", payload).get("message", {})
        calls = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            calls.append({"id": _new_id(), "name": fn.get("name", ""), "args": args})
        return {"content": msg.get("content", "") or "", "tool_calls": calls}

    # ---- engine helpers (used by Vera's setup panel)
    def status(self):
        try:
            tags = _get(self.base + "/api/tags")
            found = {m["name"]: m.get("modified_at", "") for m in tags.get("models", [])}
        except Exception:
            return {"running": False, "models": [], "broken": False, "unfinished": False}
        me = full_name(self.model)
        broken = me in found and (self.damaged() or cut_off(me, found[me]))
        if broken:
            del found[me]                 # listed, but it can't be used: it has to be downloaded again
        return {"running": True, "models": sorted(found), "broken": broken, "unfinished": me in started_pulls()}

    def damaged(self):
        """Listed but unreadable. Ollama lists a model even when its file is empty or cut short (power cut
        while downloading); then it answers 500 to every question about it."""
        try:
            _post(self.base + "/api/show", {"model": self.model}, timeout=10)
        except ModelError as e:
            return str(e).startswith("500")
        except Exception:
            pass
        return False

    def can_see(self):
        try:
            info = json.loads(urllib.request.urlopen(urllib.request.Request(
                self.base + "/api/show", data=json.dumps({"model": self.model}).encode(),
                headers={"Content-Type": "application/json"}), timeout=10).read())
            caps = info.get("capabilities")
            if caps is not None:
                return "vision" in caps
        except Exception:
            pass
        return any(k in self.model.lower() for k in ("gemma3", "gemma4", "vl", "llava", "vision", "moondream", "minicpm-v"))

    def pull(self, model, on_progress):
        """Download a model. A broken one is deleted first: Ollama otherwise sees its file, says "success"
        and downloads nothing."""
        if Ollama(model, self.base).status()["broken"]:
            on_progress({"status": "removing the broken download"})
            self.delete(model)
        note_pull(model, True)
        last = ""
        for ev in self._pull(model):
            last = ev.get("status", "")
            on_progress(ev)
        if last != "success":
            raise ModelError("The download stopped before it was finished. Download it again: it goes on where it stopped.")
        if hasattr(os, "sync"):
            on_progress({"status": "saving to disk"})
            os.sync()                     # until now a power cut could still have damaged it
        note_pull(model, False)

    def delete(self, model):
        req = urllib.request.Request(self.base + "/api/delete", data=json.dumps({"model": model}).encode(), method="DELETE",
                                     headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=60).close()
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise ModelError(f"Couldn't remove the broken model: {e.read().decode(errors='replace')[:200]}")

    def _pull(self, model):
        req = urllib.request.Request(self.base + "/api/pull", data=json.dumps({"model": model, "stream": True}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=None) as r:
            for line in r:
                if not line.strip():
                    continue
                ev = json.loads(line)
                if ev.get("error"):
                    raise ModelError(ev["error"])
                yield ev


# ----------------------------------------------------------------------------- OpenAI-compatible
class OpenAICompat:
    name = "openai"
    wait_on_limit = True

    def __init__(self, model, endpoint="http://127.0.0.1:8080/v1", api_key="", **_):
        self.model = model
        self.base = (endpoint or "http://127.0.0.1:8080/v1").rstrip("/")
        self.key = api_key

    def complete(self, system, messages, tools, on_text=None):
        msgs = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                if m.get("images"):
                    parts = [{"type": "text", "text": m.get("content", "")}]
                    parts += [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + b}} for b in m["images"]]
                    msgs.append({"role": "user", "content": parts})
                else:
                    msgs.append({"role": "user", "content": m.get("content", "")})
            elif m["role"] == "assistant":
                x = {"role": "assistant", "content": m.get("content", "") or None}
                if m.get("tool_calls"):
                    x["tool_calls"] = []
                    for i, c in enumerate(m["tool_calls"]):
                        tc = {"id": c["id"], "type": "function",
                              "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                        extra = c.get("extra") or (self.missing_signature() if i == 0 else None)
                        if extra:
                            tc["extra_content"] = extra
                        x["tool_calls"].append(tc)
                msgs.append(x)
            elif m["role"] == "tool":
                msgs.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        payload = {"model": self.model, "messages": msgs}
        if tools:
            payload["tools"] = [{"type": "function", "function": t} for t in tools]
        headers = {"Authorization": "Bearer " + self.key} if self.key else {}
        shown = []
        if on_text:
            def on_text(piece, _show=on_text):
                shown.append(piece)
                _show(piece)
        for attempt in range(3):
            try:
                if on_text:
                    return self._streamed(payload, headers, on_text)
                r = _post(self.base + "/chat/completions", payload, headers)
                break
            except ModelError as e:
                # Busy servers ("high demand"): try again after a short wait, if nothing was shown yet.
                if is_busy(e) and not shown:
                    if attempt == 2:
                        raise ModelError(BUSY_TEXT + " [" + str(e)[:300] + "]")
                    time.sleep(3 * (attempt + 1))
                    continue
                # Free tiers allow a few requests a minute: wait a little and try again
                # (unless Auto mode would rather hand over to the local brain right away).
                if not str(e).startswith("429") or attempt == 2 or not self.wait_on_limit:
                    if str(e).startswith("429"):
                        raise ModelError("The free limit for this minute (or day) is used up. Wait a minute and try again, "
                                         "or switch Vera to this computer in Settings. [" + str(e)[:300] + "]")
                    raise
                time.sleep(20 * (attempt + 1))
        msg = (r.get("choices") or [{}])[0].get("message", {})
        calls = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {}
            call = {"id": c.get("id") or _new_id(), "name": fn.get("name", ""), "args": args}
            if c.get("extra_content"):
                call["extra"] = c["extra_content"]
            calls.append(call)
        return {"content": msg.get("content") or "", "tool_calls": calls}

    def missing_signature(self):
        """What to send back for a tool call that came without the service's own extra data."""
        return None

    def _streamed(self, payload, headers, on_text):
        """The same request, streamed (server-sent events): text as it comes, tool calls pieced together."""
        payload = {**payload, "stream": True}
        text, parts = "", {}
        for line in _stream(self.base + "/chat/completions", payload, headers):
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                ev = json.loads(data)
            except ValueError:
                continue
            if ev.get("error"):
                raise ModelError(str(ev["error"]))
            delta = ((ev.get("choices") or [{}])[0]).get("delta") or {}
            if delta.get("content"):
                text += delta["content"]
                on_text(delta["content"])
            for tc in delta.get("tool_calls") or []:
                i = tc.get("index", len(parts))
                p = parts.setdefault(i, {"id": "", "name": "", "arguments": "", "extra": None})
                p["id"] = tc.get("id") or p["id"]
                p["extra"] = tc.get("extra_content") or p["extra"]
                fn = tc.get("function") or {}
                p["name"] = fn.get("name") or p["name"]
                p["arguments"] += fn.get("arguments") or ""
        calls = []
        for _i, p in sorted(parts.items()):
            try:
                args = json.loads(p["arguments"] or "{}")
            except ValueError:
                args = {}
            call = {"id": p["id"] or _new_id(), "name": p["name"], "args": args}
            if p["extra"]:
                call["extra"] = p["extra"]
            calls.append(call)
        return {"content": text, "tool_calls": calls}

    def can_see(self):
        return True

    def models(self):
        """The models this key can use (ids, as chat requests take them)."""
        req = urllib.request.Request(self.base + "/models", headers={"Authorization": "Bearer " + self.key} if self.key else {})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403):
                raise ModelError("That key wasn't accepted. Copy it again from the key page.")
            raise ModelError(f"{e.code} from the model server")
        except urllib.error.URLError as e:
            raise ModelError(f"Couldn't reach {self.base}: {e.reason}")
        return sorted({(m.get("id") or "").removeprefix("models/") for m in data.get("data", [])} - {""})


def _version(mid):
    return [int(x) for x in re.findall(r"\d+", mid)[:3]]


class Gemini(OpenAICompat):
    """Google Gemini through its OpenAI-compatible endpoint. Free tier: a key from Google AI Studio."""
    name = "gemini"
    KEY_PAGE = "https://aistudio.google.com/apikey"

    BASE = "https://generativelanguage.googleapis.com/v1beta/openai"

    def __init__(self, model, api_key="", **_):
        super().__init__(model, self.BASE, api_key)

    _ids = None   # the key's models, fetched once when a fallback is needed
    is_fallback = False

    def complete(self, system, messages, tools, on_text=None):
        shown = []

        def show(piece):
            shown.append(piece)
            on_text(piece)
        try:
            return super().complete(system, messages, tools, show if on_text else None)
        except ModelError as e:
            if not is_busy(e) or shown or self.is_fallback:
                raise
            first = e
        for other in self.fallbacks():
            stand_in = Gemini(other, api_key=self.key)
            stand_in.is_fallback = True
            try:
                return stand_in.complete(system, messages, tools, on_text)
            except ModelError as e:
                if not is_busy(e):
                    break
        raise first

    def fallbacks(self):
        """Other Flash models to try when this one is overloaded: the newest stable ones, then Lite."""
        try:
            if Gemini._ids is None:
                Gemini._ids = self.models()
        except ModelError:
            return []
        skip = ("image", "tts", "audio", "live", "embedding", "exp", "learnlm", "computer", "robotics", "native")
        flash = [m for m in Gemini._ids if m.startswith("gemini") and "flash" in m and m != self.model
                 and not any(w in m for w in skip)]
        flash.sort(key=lambda m: ("preview" in m, "lite" in m, [-x for x in _version(m)]))
        return flash[:2]

    def missing_signature(self):
        # Gemini wants back the "thought signature" it gave each step. A step that has none (one taken
        # by the local brain, or from an older chat) gets Google's documented stand-in instead.
        return {"google": {"thought_signature": "skip_thought_signature_validator"}}

    @staticmethod
    def best(ids):
        skip = ("lite", "image", "tts", "audio", "live", "embedding", "exp", "learnlm", "computer", "robotics", "native")
        flash = [m for m in ids if m.startswith("gemini") and "flash" in m and not any(w in m for w in skip)]
        stable = [m for m in flash if "preview" not in m] or flash
        return max(stable, key=_version) if stable else (ids[0] if ids else "")


class Groq(OpenAICompat):
    """Groq: fast open models through an OpenAI-compatible endpoint. Free tier: a key from the Groq console."""
    name = "groq"
    KEY_PAGE = "https://console.groq.com/keys"

    def __init__(self, model, api_key="", **_):
        super().__init__(model, "https://api.groq.com/openai/v1", api_key)

    def can_see(self):
        return "llama-4" in self.model or "vision" in self.model

    @staticmethod
    def best(ids):
        for want in ("openai/gpt-oss-120b", "llama-3.3-70b-versatile", "qwen/qwen3-32b"):
            if want in ids:
                return want
        chat = [m for m in ids if not any(w in m for w in ("whisper", "tts", "guard", "playai", "orpheus"))]
        return chat[0] if chat else ""


# ----------------------------------------------------------------------------- Anthropic
class Anthropic:  # (answers arrive whole: on_text is accepted and ignored)
    name = "anthropic"

    def __init__(self, model, api_key="", endpoint="https://api.anthropic.com", **_):
        self.model = model or "claude-sonnet-5-5"
        self.key = api_key
        self.base = (endpoint or "https://api.anthropic.com").rstrip("/")

    def complete(self, system, messages, tools, on_text=None):
        if not self.key:
            raise ModelError("Add your Anthropic API key in Vera's settings first.")
        out = []

        def add(role, blocks):
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": role, "content": list(blocks)})

        for m in messages:
            if m["role"] == "user":
                blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b}} for b in m.get("images", [])]
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                add("user", blocks or [{"type": "text", "text": "(empty)"}])
            elif m["role"] == "assistant":
                blocks = [{"type": "text", "text": m["content"]}] if m.get("content") else []
                blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in m.get("tool_calls", [])]
                add("assistant", blocks or [{"type": "text", "text": "…"}])
            elif m["role"] == "tool":
                add("user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}])
        payload = {"model": self.model, "max_tokens": 4096, "system": system, "messages": out}
        if tools:
            payload["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
        r = _post(self.base + "/v1/messages", payload, {"x-api-key": self.key, "anthropic-version": "2023-06-01"})
        text, calls = [], []
        for b in r.get("content", []):
            if b.get("type") == "text":
                text.append(b.get("text", ""))
            elif b.get("type") == "tool_use":
                calls.append({"id": b["id"], "name": b["name"], "args": b.get("input") or {}})
        return {"content": "\n".join(text), "tool_calls": calls}

    def can_see(self):
        return True


PROVIDERS = {"ollama": Ollama, "openai": OpenAICompat, "anthropic": Anthropic, "gemini": Gemini, "groq": Groq}


def make(settings):
    cls = PROVIDERS.get(settings.get("provider"), Ollama)
    return cls(model=settings.get("model", ""), endpoint=settings.get("endpoint", ""), api_key=key_for(settings))


def key_for(settings, provider=None):
    """Each cloud service keeps its own key (older settings had one shared key)."""
    provider = provider or settings.get("provider")
    return (settings.get("keys") or {}).get(provider) or (settings.get("api_key", "") if provider in ("openai", "anthropic") else "")
