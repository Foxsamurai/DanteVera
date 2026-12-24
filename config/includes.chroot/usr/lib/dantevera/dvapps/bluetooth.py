"""Bluetooth for Settings: finding, adding and using devices.

Talks to BlueZ (Linux's Bluetooth service) over D-Bus instead of through bluetoothctl. That gives live changes,
battery and signal strength, and lets the page show pairing codes: we are the "agent" BlueZ asks.
  state()      everything the page draws, also sent as the event "bt" whenever something changes
  self.flow    the device being added: {"mac", "name", "kind", "step", "ask", "error", "incoming"}
               step: pairing, connecting, done, failed.  ask: {"type": show | confirm | allow | pin, "code"}
FakeBluetooth pretends, for testing the page in a browser (DV_FAKE=1)."""
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

MAC = re.compile(r"([0-9A-F]{2}:){5}[0-9A-F]{2}")
SCAN_SECONDS = 90
BLUEZ, ADAPTER, DEVICE, BATTERY = "org.bluez", "org.bluez.Adapter1", "org.bluez.Device1", "org.bluez.Battery1"
AGENT_PATH = "/org/dantevera/bluetooth"
AGENT_XML = """<node><interface name="org.bluez.Agent1">
<method name="Release"/>
<method name="RequestPinCode"><arg direction="in" type="o"/><arg direction="out" type="s"/></method>
<method name="DisplayPinCode"><arg direction="in" type="o"/><arg direction="in" type="s"/></method>
<method name="RequestPasskey"><arg direction="in" type="o"/><arg direction="out" type="u"/></method>
<method name="DisplayPasskey"><arg direction="in" type="o"/><arg direction="in" type="u"/><arg direction="in" type="q"/></method>
<method name="RequestConfirmation"><arg direction="in" type="o"/><arg direction="in" type="u"/></method>
<method name="RequestAuthorization"><arg direction="in" type="o"/></method>
<method name="AuthorizeService"><arg direction="in" type="o"/><arg direction="in" type="s"/></method>
<method name="Cancel"/>
</interface></node>"""
ICONS = {"audio-headphones": "headphones", "audio-headset": "headphones", "audio-card": "speaker", "input-gaming": "controller",
         "input-keyboard": "keyboard", "input-mouse": "mouse", "input-tablet": "pen", "phone": "phone", "computer": "computer",
         "video-display": "tv", "printer": "printer"}
SOUND = ("headphones", "speaker")


# ------------------------------------------------------------------ small pieces
def clean(name):
    """A device chooses its own name: one line, no control characters, not endless."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(name or "")).split())[:60]


def glove_name():
    for f in (Path.home() / ".config/dantevera/glove.toml", Path("/etc/dantevera/glove.toml")):
        try:
            m = re.search(r'^\s*device\s*=\s*"([^"]+)"', f.read_text(encoding="utf-8"), re.M)
        except OSError:
            continue
        if m:
            return m[1].lower()
    return ""


def kind_of(d, glove=""):
    """What to draw for it: BlueZ's own guess first, then what it can do, then its name."""
    name = str(d.get("Alias") or d.get("Name") or "").lower()
    if glove and glove in name:
        return "glove"
    if ICONS.get(d.get("Icon")):
        return ICONS[d["Icon"]]
    if (int(d.get("Appearance") or 0) >> 6) in (3, 81) or (int(d.get("Class") or 0) >> 8) & 31 == 7:
        return "watch"
    if any(str(u).startswith("0000110b") for u in d.get("UUIDs") or []):
        return "speaker"
    for word, kind in (("controller", "controller"), ("keyboard", "keyboard"), ("mouse", "mouse"), ("buds", "headphones"),
                       ("headphone", "headphones"), ("headset", "headphones"), ("watch", "watch"), ("[tv]", "tv")):
        if word in name:
            return kind
    return "pen" if re.search(r"\bpen\b", name) else "other"


def bars(rssi):
    return 4 if rssi >= -55 else 3 if rssi >= -67 else 2 if rssi >= -80 else 1


def explain(error, adding=False, kind=""):
    """BlueZ's error in words that say what to do."""
    e = str(error).lower()
    if "profile-unavailable" in e or "protocol not available" in e:
        return "This PC's sound isn't ready for it yet. Sign out and back in, then try again." if kind in SOUND \
            else "It has nothing this PC can connect to."
    if "authentication" in e or "key-missing" in e or "rejected" in e or "refused" in e:
        return "It said no to pairing. Put it in pairing mode again, then try once more." if adding \
            else "It no longer knows this PC. Forget it here, then add it again."
    if any(w in e for w in ("timeout", "timed out", "noreply", "host is down", "attemptfailed", "abort", "unreachable", "doesnotexist", "unknownobject")):
        return "It didn't answer. Check that it's on, close to this PC" + (" and in pairing mode." if adding else " and not connected to something else.")
    if "notready" in e or "not powered" in e:
        return "Bluetooth is off."
    if "inprogress" in e or "busy" in e:
        return "It's still busy with the last try. Wait a few seconds."
    return "That didn't work. Turn the device off and on, then try again."


def words(e, adding=False, kind=""):
    """Our own messages as they are, everything else explained (GLib's errors are RuntimeErrors too)."""
    return str(e) if type(e) is RuntimeError else explain(e, adding, kind)


def _run(cmd, timeout=5):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def sound_info(dump, mac):
    """From `pw-dump`: this device's speaker (or None), whether sound goes there, and its modes."""
    default = ""
    device, nodes = None, []
    for o in dump:
        if not isinstance(o, dict):
            continue
        for m in o.get("metadata") or []:
            if m.get("key") == "default.audio.sink" and isinstance(m.get("value"), dict):
                default = m["value"].get("name", "")
        inf = o.get("info") or {}
        props = inf.get("props") or {}
        if str(o.get("type", "")).endswith(":Device") and props.get("api.bluez5.address") == mac:
            device = o
        elif props.get("media.class") == "Audio/Sink":
            nodes.append((o.get("id"), props))
    if not device:
        return None
    node = next(((i, p) for i, p in nodes if p.get("device.id") == device["id"]), None)
    par = device["info"].get("params") or {}
    now = next((p.get("index") for p in par.get("Profile") or []), None)
    usable = [p for p in par.get("EnumProfile") or [] if p.get("available") != "no"]
    modes = []
    for start, label in (("a2dp-sink", "Best sound"), ("headset-head-unit", "With its microphone")):
        same = [p for p in usable if str(p.get("name", "")).startswith(start)]
        if same:
            on = next((p for p in same if p.get("index") == now), None)
            best = on or max(same, key=lambda p: p.get("priority") or 0)
            modes.append({"index": best["index"], "label": label, "on": bool(on)})
    return {"device": device["id"], "sink": node[0] if node else None, "default": bool(node and node[1].get("node.name") == default),
            "modes": modes if len(modes) > 1 else []}


# ------------------------------------------------------------------ shared by the real and the pretend one
class Base:
    def __init__(self, emit):
        self.emit = emit
        self.flow = None
        self.busy = {}            # mac -> connecting | disconnecting
        self.failed = {}          # mac -> why connecting didn't work, shown on its card
        self.scan_until = 0
        self.lock = threading.RLock()
        self._dirty = threading.Event()
        threading.Thread(target=self._tell, daemon=True).start()

    def changed(self, *_):
        self._dirty.set()

    def _tell(self):
        while True:
            self._dirty.wait(1 if self.scan_until else None)
            if self.scan_until and time.monotonic() > self.scan_until:
                try:
                    self.scan(False)
                except Exception:
                    self.scan_until = 0
            if not self._dirty.is_set():
                continue
            time.sleep(0.2)       # several changes at once: draw them together
            self._dirty.clear()
            try:
                self._watch()
                self.emit("bt", self.state())
            except Exception:     # Bluetooth went away in the middle: the next change draws it
                pass

    def _watch(self):
        pass

    def _later(self, fn, *a):
        threading.Thread(target=fn, args=a, daemon=True).start()

    def _step(self, mac, **changes):
        """Move the add-a-device screen on, unless it was closed or is about another device by now."""
        with self.lock:
            if not self.flow or self.flow["mac"] != mac:
                return False
            self.flow.update(changes)
        self.changed()
        return True

    def begin(self, mac, incoming=False):
        with self.lock:
            if self.flow and self.flow["step"] in ("pairing", "connecting"):
                raise RuntimeError("Finish adding the other device first")
            self.flow = {"mac": mac, "name": "Unnamed device", "kind": "other", "step": "pairing", "ask": None, "error": "", "incoming": incoming}
        d = next((x for x in self.state()["devices"] if x["mac"] == mac), None)     # (the list has it now, whoever started)
        if d:
            self._step(mac, name=d["name"] or "Unnamed device", kind=d["kind"])
        self.changed()

    def do(self, do, mac="", value=None):
        """One call from the page. Slow things go on in the background; their progress comes as events."""
        if mac and not MAC.fullmatch(mac):
            raise RuntimeError("Bad device address")
        if do in ("pair", "connect", "disconnect", "forget", "rename", "auto", "sound", "play", "mode", "send") and not mac:
            raise RuntimeError("No device chosen")
        if do in ("connect", "disconnect"):
            with self.lock:
                if mac in self.busy:
                    return self.state()
                self.busy[mac] = do + "ing"
                self.failed.pop(mac, None)
            self.changed()
            try:
                getattr(self, do)(mac)
            except RuntimeError as e:
                self.failed[mac] = words(e)
            finally:
                self.busy.pop(mac, None)
                self.changed()
        elif do == "pair":
            self.begin(mac)
            self._later(self.pair, mac)
        elif do == "sound":
            return self.sound(mac)
        elif do in ("power", "scan", "visible"):
            getattr(self, do)(bool(value))
        elif do in ("auto",):
            self.auto(mac, bool(value))
        elif do == "rename":
            self.rename(mac, clean(value))
        elif do == "mode":
            self.mode(mac, int(value))
            return self.sound(mac)
        elif do == "play":
            self.play(mac)
            return self.sound(mac)
        elif do in ("forget", "send"):
            getattr(self, do)(mac)
        elif do == "answer":
            self.answer(value)
        elif do == "close":
            self.close()
        elif do != "state":
            raise RuntimeError("Unknown action")
        return self.state()


# ------------------------------------------------------------------ the real one
class Bluetooth(Base):
    def __init__(self, emit, connect=None):
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self.bus = connect() if connect else Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.owner = ""           # BlueZ's address on the bus: only it may ask us for codes
        self.question = None      # what BlueZ is waiting for: (invocation, kind of answer)
        self.rssi = {}
        self.default = False      # codes come to us even when the other device starts it (while visible)
        self.glove = glove_name()
        super().__init__(emit)
        ready = threading.Event()
        threading.Thread(target=self._loop, args=(ready,), daemon=True).start()
        ready.wait(5)

    def _loop(self, ready):
        Gio, GLib = self.Gio, self.GLib
        ctx = GLib.MainContext.new()
        ctx.push_thread_default()        # our calls and signals come here, not to the window's own loop
        node = Gio.DBusNodeInfo.new_for_xml(AGENT_XML)
        self.bus.register_object(AGENT_PATH, node.interfaces[0], self._asked, None, None)
        for iface, member in (("org.freedesktop.DBus.Properties", "PropertiesChanged"),
                              ("org.freedesktop.DBus.ObjectManager", "InterfacesAdded"), ("org.freedesktop.DBus.ObjectManager", "InterfacesRemoved")):
            self.bus.signal_subscribe(BLUEZ, iface, member, None, None, Gio.DBusSignalFlags.NONE, self.changed)

        def up(_bus, _name, owner):
            self.owner = owner
            self._later(self._register)
            ready.set()

        def down(*_a):
            self.owner, self.scan_until, self.busy = "", 0, {}
            self.changed()
            ready.set()
        Gio.bus_watch_name_on_connection(self.bus, BLUEZ, Gio.BusNameWatcherFlags.AUTO_START, up, down)
        GLib.MainLoop.new(ctx, False).run()

    def _register(self, default=False):
        try:
            self.call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", "(os)", AGENT_PATH, "KeyboardDisplay")
        except Exception:
            pass
        if default:
            self.call("/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent", "(o)", AGENT_PATH)
            self.default = True
        self.changed()

    def do(self, *a, **k):
        try:
            return super().do(*a, **k)
        except self.GLib.Error as e:
            raise RuntimeError(explain(e)) from e

    # --- D-Bus
    def call(self, path, iface, method, sig=None, *args, timeout=10):
        v = self.GLib.Variant(sig, args) if sig else None
        r = self.bus.call_sync(BLUEZ, path, iface, method, v, None, self.Gio.DBusCallFlags.NONE, int(timeout * 1000), None)
        return r.unpack() if r else ()

    def put(self, path, iface, prop, sig, value):
        self.call(path, "org.freedesktop.DBus.Properties", "Set", "(ssv)", iface, prop, self.GLib.Variant(sig, value))

    def objects(self):
        try:
            return self.call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", timeout=5)[0]
        except self.GLib.Error:
            return {}

    def adapter(self, objs=None):
        found = sorted((p, i[ADAPTER]) for p, i in (self.objects() if objs is None else objs).items() if ADAPTER in i)
        if not found:
            raise RuntimeError("No Bluetooth found")
        return next(((p, a) for p, a in found if a.get("Powered")), found[0])

    def device(self, mac):
        objs = self.objects()
        first = self.adapter(objs)[0]
        found = [(p, i[DEVICE]) for p, i in objs.items() if DEVICE in i and i[DEVICE].get("Address") == mac]
        if not found:
            raise RuntimeError("It isn't there any more. Search again.")
        return next(((p, d) for p, d in found if d.get("Adapter") == first), found[0])

    def state(self):
        objs = self.objects()
        try:
            apath, a = self.adapter(objs)
        except RuntimeError:
            return {"available": False, "service": bool(self.owner), "powered": False, "devices": [], "flow": None}
        seen = set()
        devices = []
        for path, ifs in objs.items():
            d = ifs.get(DEVICE)
            if not d or d.get("Adapter") != apath:
                continue
            mac = d.get("Address", "")
            seen.add(mac)
            rssi = d.get("RSSI")
            if rssi is None and mac in self.rssi and not d.get("Paired"):
                rssi = self.rssi[mac]   # BlueZ forgets the signal when the search stops; the list stays until the next one
            elif rssi is not None:      # smoothed, so dots on the radar don't jump about
                rssi = self.rssi[mac] = round(self.rssi.get(mac, rssi) * .6 + rssi * .4, 1)
            else:
                self.rssi.pop(mac, None)
            known = bool(d.get("Paired") or d.get("Connected") and d.get("Trusted"))
            if not known and rssi is None and not (self.flow and self.flow["mac"] == mac):
                continue                # seen some time ago, not here now
            name = clean(d.get("Alias") or d.get("Name"))
            if re.fullmatch(r"([0-9A-F]{2}[-:]){5}[0-9A-F]{2}", name):
                name = ""
            devices.append({"mac": mac, "name": name, "kind": kind_of(d, self.glove), "paired": known, "connected": bool(d.get("Connected")),
                            "auto": bool(d.get("Trusted")), "battery": (ifs.get(BATTERY) or {}).get("Percentage"), "rssi": rssi,
                            "bars": bars(rssi) if rssi is not None else 0, "busy": self.busy.get(mac, ""),
                            "failed": "" if d.get("Connected") else self.failed.get(mac, ""),
                            "files": any(str(u).startswith("00001105") for u in d.get("UUIDs") or [])})
        for mac in set(self.rssi) - seen:
            del self.rssi[mac]
        devices.sort(key=lambda x: (not x["connected"], x["name"].lower(), x["mac"]))
        return {"available": True, "service": True, "powered": bool(a.get("Powered")), "scanning": bool(self.scan_until), "me": clean(a.get("Alias")),
                "visible": bool(a.get("Discoverable")), "devices": devices, "flow": dict(self.flow) if self.flow else None}

    # --- this PC
    def power(self, on):
        path = self.adapter()[0]
        if on:
            _run(["rfkill", "unblock", "bluetooth"])
        for wait in (.3, .6, 1, 0):          # after unblocking it takes a moment
            try:
                self.put(path, ADAPTER, "Powered", "b", on)
                break
            except self.GLib.Error as e:
                if not on or not wait:
                    raise RuntimeError("Bluetooth didn't turn " + ("on" if on else "off") + ". Try again in a few seconds.") from e
                time.sleep(wait)
        if not on:
            self.scan_until = 0

    def scan(self, on):
        path = self.adapter()[0]
        try:
            if on:
                if not self.scan_until:
                    self.rssi.clear()
                self.call(path, ADAPTER, "SetDiscoveryFilter", "(a{sv})", {"Transport": self.GLib.Variant("s", "auto")})
                self.call(path, ADAPTER, "StartDiscovery")
            elif self.scan_until:
                self.call(path, ADAPTER, "StopDiscovery")
        except self.GLib.Error as e:
            if on and "InProgress" not in str(e):
                self.scan_until = 0
                raise RuntimeError(explain(e)) from e
        self.scan_until = time.monotonic() + SCAN_SECONDS if on else 0
        self.changed()

    def visible(self, on):
        """Let a phone find this PC. While that's on, questions about codes come here and not to the tray icon."""
        path = self.adapter()[0]
        if on:
            self._register(default=True)
            self.put(path, ADAPTER, "DiscoverableTimeout", "u", 180)
            self.put(path, ADAPTER, "Pairable", "b", True)
        self.put(path, ADAPTER, "Discoverable", "b", on)
        if not on:
            self._undefault()

    def _undefault(self):
        self.default = False
        try:                                 # BlueZ then goes back to the agent before us
            self.call("/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", "(o)", AGENT_PATH)
        except self.GLib.Error:
            pass
        self._register()

    # --- devices
    def connect(self, mac):
        path, d = self.device(mac)
        if self.scan_until:
            self.scan(False)                 # searching gets in the way of connecting
        kind = kind_of(d, self.glove)
        try:
            self.call(path, DEVICE, "Connect", timeout=30)
        except self.GLib.Error as e:
            if not self.device(mac)[1].get("Connected"):
                raise RuntimeError(explain(e, kind=kind)) from e
        if kind in SOUND:
            self._later(self._play_when_ready, mac)

    def disconnect(self, mac):
        try:
            self.call(self.device(mac)[0], DEVICE, "Disconnect", timeout=15)
        except self.GLib.Error as e:
            raise RuntimeError(explain(e)) from e

    def forget(self, mac):
        path, d = self.device(mac)
        self.call(d["Adapter"], ADAPTER, "RemoveDevice", "(o)", path)

    def rename(self, mac, name):
        self.put(self.device(mac)[0], DEVICE, "Alias", "s", name)     # empty: its own name again

    def auto(self, mac, on):
        self.put(self.device(mac)[0], DEVICE, "Trusted", "b", on)

    def send(self, mac):
        subprocess.Popen(["blueman-sendto", "--device=" + mac], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def pair(self, mac):
        kind = self.flow["kind"] if self.flow else ""
        try:
            if self.scan_until:
                self.scan(False)
            path, d = self.device(mac)
            if not d.get("Paired"):
                self.call(path, DEVICE, "Pair", timeout=90)
        except Exception as e:
            if "AlreadyExists" not in str(e):
                self.question = None
                self._step(mac, step="failed", ask=None, error=words(e, True, kind))
                return
        self._finish(mac, kind)

    def _finish(self, mac, kind):
        if not self._step(mac, step="connecting", ask=None):
            return
        note = ""
        try:
            self.auto(mac, True)
            self.call(self.device(mac)[0], DEVICE, "Connect", timeout=30)
        except Exception as e:
            try:
                ok = self.device(mac)[1].get("Connected")
            except RuntimeError:
                ok = False
            if not ok and kind not in ("phone", "computer"):       # those are added, and connect when they need to
                note = "It's added, but it isn't connected yet. " + words(e, kind=kind)
        self._step(mac, step="done", error=note)
        if kind in SOUND and not note:
            self._play_when_ready(mac)

    def _watch(self):
        """Being visible ends by itself after 3 minutes. And when a phone asked to pair with us, BlueZ doesn't tell
        us how it ended; its "Paired" does."""
        f = self.flow
        if self.default and not f and not self.adapter()[1].get("Discoverable"):
            self._undefault()
        if f and f["incoming"] and f["step"] == "pairing" and not f["ask"]:
            try:
                paired = self.device(f["mac"])[1].get("Paired")
            except RuntimeError:
                paired = False
            if paired:
                try:
                    self.auto(f["mac"], True)
                except self.GLib.Error:
                    pass
                self._step(f["mac"], step="done")

    def close(self):
        """Closes the add-a-device screen; stops the pairing if it's still going."""
        with self.lock:
            f, self.flow = self.flow, None
        if f and f["step"] in ("pairing", "connecting"):
            self._reply(None)
            try:
                self.call(self.device(f["mac"])[0], DEVICE, "CancelPairing")
            except Exception:
                pass
        self.changed()

    # --- BlueZ's questions
    def _asked(self, _bus, sender, _path, _iface, method, params, invocation):
        if sender != self.owner:
            invocation.return_dbus_error("org.bluez.Error.Rejected", "Not BlueZ")
            return
        args = params.unpack()
        if method in ("Release", "Cancel"):
            invocation.return_value(None)
            self.question = None
            with self.lock:
                f = self.flow
                if method == "Cancel" and f and f["ask"]:
                    f.update(ask=None, **({"step": "failed", "error": "The other device stopped."} if f["incoming"] else {}))
            self.changed()
            return
        self._later(self._ask, method, args, invocation)       # looks things up: not in this loop

    def _ask(self, method, args, invocation):
        try:
            d = self.objects().get(args[0], {}).get(DEVICE, {})
            mac = d.get("Address", "")
            ours = bool(self.flow and self.flow["mac"] == mac and self.flow["step"] in ("pairing", "connecting"))
            if method == "AuthorizeService":
                if ours or d.get("Paired") and d.get("Trusted"):
                    return invocation.return_value(None)
                raise RuntimeError("not wanted")
            if not ours:
                self.begin(mac, incoming=True)
            if method in ("DisplayPinCode", "DisplayPasskey"):
                code = args[1] if method == "DisplayPinCode" else f"{args[1]:06d}"
                typed = args[2] if method == "DisplayPasskey" else 0
                self._step(mac, ask={"type": "show", "code": clean(code), "typed": typed})
                return invocation.return_value(None)
            if method == "RequestAuthorization" and not self.flow["incoming"]:
                return invocation.return_value(None)            # no code to compare, and you clicked Add
            kind = {"RequestConfirmation": "confirm", "RequestAuthorization": "allow"}.get(method, "pin")
            self.question = (invocation, method)
            self._step(mac, ask={"type": kind, "code": f"{args[1]:06d}" if kind == "confirm" else ""})
        except Exception:
            invocation.return_dbus_error("org.bluez.Error.Rejected", "No")

    def _reply(self, value):
        """value: True, False/None (no), or the typed code."""
        with self.lock:
            q, self.question = self.question, None
        if not q:
            return False
        inv, method = q
        if value is None or value is False or value == "":
            inv.return_dbus_error("org.bluez.Error.Rejected", "No")
        elif method == "RequestPinCode":
            inv.return_value(self.GLib.Variant("(s)", (str(value)[:16],)))
        elif method == "RequestPasskey":
            inv.return_value(self.GLib.Variant("(u)", (int(value),)))
        else:
            inv.return_value(None)
        return True

    def answer(self, value):
        q, f = self.question, self.flow
        if not q or not f:
            return
        if q[1] == "RequestPasskey" and value and not re.fullmatch(r"\d{1,6}", str(value)):
            raise RuntimeError("The code is up to 6 digits")
        if not value and f["incoming"]:
            self._reply(None)
            self.flow = None
            return self.changed()
        self._step(f["mac"], ask=None)
        self._reply(value)

    # --- sound
    def sound(self, mac):
        try:
            return sound_info(json.loads(_run(["pw-dump"]) or "[]"), mac)
        except ValueError:
            return None

    def play(self, mac):
        s = self.sound(mac)
        if not s or not s["sink"]:
            raise RuntimeError("Its sound isn't ready yet. Wait a few seconds.")
        _run(["wpctl", "set-default", str(s["sink"])])

    def _play_when_ready(self, mac):
        for _ in range(8):
            time.sleep(1)
            s = self.sound(mac)
            if s and s["sink"]:
                _run(["wpctl", "set-default", str(s["sink"])])
                return

    def mode(self, mac, index):
        s = self.sound(mac)
        if not s or index not in [m["index"] for m in s["modes"]]:
            raise RuntimeError("That mode isn't there any more")
        _run(["wpctl", "set-profile", str(s["device"]), str(index)])
        time.sleep(1)                        # the speaker is made again
        self.play(mac)


# ------------------------------------------------------------------ the pretend one
class FakeBluetooth(Base):
    NEAR = [("AA:00:00:00:00:21", "Travel Keyboard", "keyboard", -48), ("AA:00:00:00:00:22", "Game Controller", "controller", -58),
            ("AA:00:00:00:00:23", "My phone", "phone", -63), ("AA:00:00:00:00:24", "Kitchen speaker", "speaker", -78),
            ("AA:00:00:00:00:25", "Old headset", "headphones", -70), ("AA:00:00:00:00:26", "", "other", -88), ("AA:00:00:00:00:27", "Living room TV", "tv", -84)]

    def __init__(self, emit):
        self.on, self.vis, self.started, self.modes, self.default = True, False, 0, {}, ""
        self.reply = threading.Event()
        self.value = None
        self.have = {m: {"mac": m, "name": n, "own": n, "kind": k, "paired": True, "connected": c, "auto": True, "battery": b, "rssi": None, "bars": 0, "files": k == "phone"}
                     for m, n, k, c, b in [("AA:00:00:00:00:11", "Over-ear headphones", "headphones", True, 80), ("AA:00:00:00:00:12", "Pen", "pen", True, 15),
                                           ("AA:00:00:00:00:13", "Glove", "glove", False, None), ("AA:00:00:00:00:14", "Desk mouse", "mouse", False, None)]}
        super().__init__(emit)

    def state(self):
        devs = [dict(d, busy=self.busy.get(m, ""), failed=self.failed.get(m, "")) for m, d in self.have.items()] if self.on else []
        if self.on:
            gone = time.monotonic() - self.started
            for i, (m, n, k, r) in enumerate(self.NEAR):
                if m not in self.have and (self.started and gone > .6 * (i + 1) or self.flow and self.flow["mac"] == m):
                    devs.append({"mac": m, "name": n, "kind": k, "paired": False, "connected": False, "auto": False, "battery": None, "rssi": r, "bars": bars(r),
                                 "busy": "", "failed": "", "files": False})
        devs.sort(key=lambda x: (not x["connected"], x["name"].lower(), x["mac"]))
        return {"available": True, "service": True, "powered": self.on, "scanning": bool(self.scan_until), "me": "dantevera", "visible": self.vis,
                "devices": devs, "flow": dict(self.flow) if self.flow else None}

    def power(self, on): self.on, self.scan_until = on, 0

    def scan(self, on):
        if on:
            self.started = time.monotonic()
        self.scan_until = self.started + SCAN_SECONDS if on else 0
        self.changed()
        if on:
            self._later(lambda: [(time.sleep(.62), self.changed()) for _ in range(9)])

    def visible(self, on): self.vis = on

    def connect(self, mac):
        time.sleep(1.2)
        if self.have[mac]["kind"] == "mouse":
            raise RuntimeError(explain("br-connection-page-timeout"))
        self.have[mac]["connected"] = True

    def disconnect(self, mac):
        time.sleep(.5)
        self.have[mac]["connected"] = False

    def forget(self, mac): self.have.pop(mac)
    def rename(self, mac, name): self.have[mac]["name"] = name or self.have[mac]["own"]
    def auto(self, mac, on): self.have[mac]["auto"] = on
    def send(self, mac): pass

    def pair(self, mac):
        _m, n, k, r = next(x for x in self.NEAR if x[0] == mac)
        self.scan_until = 0
        time.sleep(1)
        ask = {"keyboard": {"type": "show", "code": "482915", "typed": 0}, "phone": {"type": "confirm", "code": "730164"},
               "headphones": {"type": "pin", "code": ""}}.get(k)
        if ask:
            self.reply.clear()
            if not self._step(mac, ask=ask):
                return
            if ask["type"] == "show":
                for i in range(7):
                    time.sleep(.6)
                    self._step(mac, ask=dict(ask, typed=i))
            elif not self.reply.wait(60) or not self.value:
                self._step(mac, step="failed", ask=None, error=explain("AuthenticationRejected", True))
                return
        if k == "tv":
            self._step(mac, step="failed", ask=None, error=explain("ConnectionAttemptFailed", True))
            return
        if not self._step(mac, step="connecting", ask=None):
            return
        time.sleep(1)
        if self.flow:
            self.have[mac] = {"mac": mac, "name": n, "own": n, "kind": k, "paired": True, "connected": k != "phone", "auto": True,
                              "battery": 64 if k == "controller" else None, "rssi": None, "bars": 0, "files": k == "phone"}
            self._step(mac, step="done")

    def answer(self, value):
        self.value = value
        if self.flow:
            self._step(self.flow["mac"], ask=None)
        self.reply.set()

    def close(self):
        self.flow, self.value = None, None
        self.reply.set()
        self.changed()

    def sound(self, mac):
        if self.have.get(mac, {}).get("kind") not in SOUND or not self.have[mac]["connected"]:
            return None
        m = self.modes.get(mac, 1)
        return {"device": 1, "sink": 2, "default": self.default == mac,
                "modes": [{"index": 1, "label": "Best sound", "on": m == 1}, {"index": 2, "label": "With its microphone", "on": m == 2}]}

    def play(self, mac): self.default = mac
    def mode(self, mac, index): self.modes[mac] = index


class NoBluetooth:
    """This PC can't talk to Bluetooth at all (no D-Bus): the page says so."""
    def do(self, *_a, **_k):
        return {"available": False, "service": False, "powered": False, "devices": [], "flow": None}


def make(emit):
    if os.environ.get("DV_FAKE"):
        return FakeBluetooth(emit)
    try:
        return Bluetooth(emit)
    except Exception as e:
        print("bluetooth:", e)
        return NoBluetooth()
