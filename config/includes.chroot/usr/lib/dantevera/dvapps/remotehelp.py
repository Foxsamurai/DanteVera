"""Remote Help: see and use a friend's DanteVera PC to help them, like getscreen.me.

How it fits together (both PCs are on the same Tailscale network):

  helper's PC (the app)                         friend's PC (dantevera-remote-help --daemon)
  -------------------------                     ---------------------------------------------
  "Help" -> TLS to friend:24870  ----------->   listens only on its Tailscale address
            pins the friend's key (first use)   asks "X wants to help you: Allow / Deny"
            proves who it is (pairing secret)   (or lets a trusted PC in without asking)
  noVNC in the app or a browser  <==========>   wayvnc on a private socket: the screen, and
  (127.0.0.1 only, with a token)   frames       mouse/keyboard via Hyprland's virtual input
                                                a red bar with Stop while connected

- Encryption: TLS 1.3 inside Tailscale's WireGuard. The friend's key is pinned the first time;
  if it changes, the app refuses and says so. The helper proves itself with a secret the friend's
  PC gave it after the first Allow (HMAC over a fresh nonce), so "Always allow" can't be faked.
- Nothing is shared until the friend clicks Allow (or has marked the PC "Always allow"). wayvnc
  runs only during a session, on a socket only this user can open, and stops with it.
- No passwords anywhere. Keys and secrets live in files only you can read (mode 600).
- DV_FAKE=1: the app pretends (two friends' PCs, a pretend session).

Wire format, both ways: frames of [type 1 byte][length 4 bytes][data]; type 0 = screen data
(VNC), type 1 = a JSON control message, type 2 = a piece of a file (remoteshare.py: messages, files and
"only let them watch"). Each side says what it can do in "can", so older versions keep working.
"""
import base64
import calendar
import hashlib
import hmac
import html
import json
import os
import platform
import queue
import re
import secrets
import select
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from .remoteshare import FILE, Feed, Share, WatchFilter

PORT = 24870
VERSION = 1
DATA, CTRL = 0, 1
MAX_FRAME = 1 << 20
ASK_TIMEOUT = 60
MAX_CLIP = 200_000    # copied text between the PCs
PLEASE_PAUSE = 60          # someone can ask you to help them once a minute
CAN = ["msg", "file"]       # what this version understands during a session
DENY_PAUSE = 30            # after a Deny, the same address can't ask again for this long
WINDOWS = os.name == "nt"     # the helper's side also runs on Windows (RemoteHelp.exe, see remotehelp-windows/)
NOVNC_DIRS = ("/usr/share/novnc",)


def _bundle():
    """Where the Windows build keeps its pages and noVNC (PyInstaller unpacks them there)."""
    return Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else None


def apps_dir():
    b = _bundle()
    return os.environ.get("DV_APPS_DIR") or (str(b / "apps") if b else "/usr/lib/dantevera/apps")


def novnc_dirs():
    extra = [os.environ["DV_NOVNC"]] if os.environ.get("DV_NOVNC") else []
    b = _bundle()
    return extra + ([str(b / "novnc")] if b else []) + list(NOVNC_DIRS)


def _home():
    return Path(os.environ.get("HOME") or Path.home())


def config_path():
    if WINDOWS and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "DanteVera" / "remote-help.json"
    return Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "dantevera" / "remote-help.json"


def key_dir():
    if WINDOWS and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "DanteVera" / "remote-help"
    return Path(os.environ.get("XDG_DATA_HOME") or _home() / ".local/share") / "dantevera" / "remote-help"


def runtime_dir():
    d = os.environ.get("XDG_RUNTIME_DIR")
    if d:
        return Path(d)
    return Path(os.environ.get("TEMP", "/tmp"))


def my_name():
    return os.environ.get("DV_RH_NAME") or platform.node() or "a DanteVera PC"


# ------------------------------------------------------------------ settings (mode 600)
DEFAULTS = {"accept": True,      # people on my Tailscale may ask to help me (I always choose)
            "known": {},         # helpers my PC has let in: id -> {name, secret, always}
            "id": "",            # who I am when I help someone
            "secrets": {},       # friend's key fingerprint -> the secret it gave me
            "servers": {}}       # friend's address -> key fingerprint (pinned the first time)

_cfg_lock = threading.Lock()


def load_cfg(path=None):
    path = path or config_path()
    try:
        c = json.loads(Path(path).read_text())
        if not isinstance(c, dict):
            c = {}
    except (OSError, ValueError):
        c = {}
    out = {k: (c.get(k) if isinstance(c.get(k), type(v)) else (dict(v) if isinstance(v, dict) else v))
           for k, v in DEFAULTS.items()}
    if not out["id"]:
        out["id"] = secrets.token_hex(16)
        save_cfg(out, path)
    return out


def save_cfg(c, path=None):
    path = Path(path or config_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(c, f, indent=2)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def update_cfg(fn, path=None):
    with _cfg_lock:
        c = load_cfg(path)
        fn(c)
        save_cfg(c, path)
        return c


# ------------------------------------------------------------------ keys
def ensure_cert(d=None):
    """This PC's own key and certificate (made once with openssl, kept in a mode-700 folder)."""
    d = Path(d or key_dir())
    cert, key = d / "cert.pem", d / "key.pem"
    if cert.exists() and key.exists():
        return cert, key
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    if not shutil.which("openssl"):    # Windows: RemoteHelp.exe brings the cryptography module instead
        _make_cert(cert, key)
        return cert, key
    old = os.umask(0o077)
    try:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-keyout", str(key), "-out", str(cert), "-days", "7300",
                        "-subj", "/CN=DanteVera Remote Help"], check=True, capture_output=True, timeout=30)
    finally:
        os.umask(old)
    return cert, key


def _make_cert(cert, key):
    """The same kind of key and certificate as the openssl command makes, without openssl."""
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DanteVera Remote Help")])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
         .not_valid_after(now + datetime.timedelta(days=7300)).sign(k, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
    cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))


def fingerprint(der):
    return hashlib.sha256(der).hexdigest()


def pair_code(server_fp, client_id):
    """Six digits both screens show, so you can check you reached the right PC."""
    n = int(hashlib.sha256(f"{server_fp}:{client_id}".encode()).hexdigest()[:10], 16) % 1_000_000
    return f"{n // 1000:03d} {n % 1000:03d}"


def proof(secret, nonce):
    return hmac.new(bytes.fromhex(secret), bytes.fromhex(nonce), hashlib.sha256).hexdigest()


def server_context(cert, key):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(str(cert), str(key))
    return ctx


def client_context():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE   # self-made keys: we pin the fingerprint ourselves
    return ctx


# ------------------------------------------------------------------ frames
def pack(kind, data):
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    return struct.pack(">BI", kind, len(data)) + data


class Frames:
    """Collects bytes and hands back whole frames. .pending holds frames that arrived during the
    handshake behind a control message (the screen's first bytes can come right after "ok")."""
    def __init__(self):
        self.buf = b""
        self.pending = []

    def feed(self, data):
        self.buf += data
        out = []
        while len(self.buf) >= 5:
            kind, n = struct.unpack(">BI", self.buf[:5])
            if n > MAX_FRAME or kind not in (DATA, CTRL, FILE):
                raise ValueError("bad frame")
            if len(self.buf) < 5 + n:
                break
            body, self.buf = self.buf[5:5 + n], self.buf[5 + n:]
            if kind == CTRL:
                try:
                    body = json.loads(body)
                except ValueError:
                    raise ValueError("bad control message")
            out.append((kind, body))
        return out


def _recv_ctrl(sock, frames, timeout):
    """Wait for the next control message (handshake only: no screen data flows yet)."""
    end = time.monotonic() + timeout
    while True:
        while frames.pending:
            kind, body = frames.pending.pop(0)
            if kind == CTRL and isinstance(body, dict):
                return body
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError("no answer")
        sock.settimeout(left)
        data = sock.recv(65536)
        if not data:
            raise ConnectionError("closed")
        frames.pending += frames.feed(data)


def _hung_up(sock, frames):
    """The other side closed the connection (checked without waiting)."""
    try:
        if not _readable([sock], 0):
            return False
        sock.settimeout(1)
        data = sock.recv(65536)
    except (OSError, ssl.SSLError):
        return True
    if not data:
        return True
    frames.pending += frames.feed(data)
    return any(k == CTRL and b.get("t") == "bye" for k, b in frames.pending)


def _readable(socks, timeout):
    """select() that knows TLS sockets can hold already-decrypted bytes."""
    ready = [s for s in socks if isinstance(s, ssl.SSLSocket) and s.pending()]
    if ready:
        return ready
    r, _w, _x = select.select(socks, [], [], timeout)
    return r


# ------------------------------------------------------------------ Tailscale
def _run(cmd, timeout=5):
    if cmd[0] == "tailscale":
        cmd = [tailscale_bin() or "tailscale"] + cmd[1:]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def tailscale_bin():
    found = shutil.which("tailscale")
    if not found and WINDOWS:
        p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
        found = str(p) if p.exists() else None
    return found


def tailscale_ip():
    if not tailscale_bin():
        return None
    code, out = _run(["tailscale", "ip", "-4"])
    ip = out.strip().splitlines()[0] if code == 0 and out.strip() else None
    return ip


def tailscale_status():
    """What Tailscale says about itself; {} if it doesn't answer. One slow answer isn't "off": ask twice."""
    for _ in range(2):
        code, out = _run(["tailscale", "status", "--json"])
        try:
            st = json.loads(out) if out else None
        except ValueError:
            st = None
        if isinstance(st, dict):
            return st
    return {}


def tailscale_state(st=None):
    if not tailscale_bin():
        return "missing"
    return "on" if (tailscale_status() if st is None else st).get("BackendState") == "Running" else "off"


def days_left(when, now=None):
    """Days until a Tailscale sign-in runs out ("2027-06-10T12:00:00Z"); None if it never does."""
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)", when or "")
    if not m or m.group(1) == "0001":      # 0001-01-01 is Tailscale's "no date"
        return None
    end = calendar.timegm((*map(int, m.groups()), 0))
    return int((end - (time.time() if now is None else now)) // 86400)


def tailscale_peers():
    """The other computers on your Tailscale: name, address, online, system."""
    peers = (tailscale_status().get("Peer") or {}).values()
    res = []
    for p in peers:
        ips = [ip for ip in p.get("TailscaleIPs") or [] if "." in ip]
        if not ips:
            continue
        name = (p.get("DNSName") or "").split(".")[0] or p.get("HostName") or ips[0]
        res.append({"name": name, "host": ips[0], "online": bool(p.get("Online")), "os": p.get("OS", ""),
                    "days": days_left(p.get("KeyExpiry")), "expired": bool(p.get("Expired"))})
    return sorted(res, key=lambda x: (not x["online"], x["name"].lower()))


def tailscale_whois(ip):
    """The name Tailscale knows the asking PC by (it can't be faked by the asker)."""
    code, out = _run(["tailscale", "whois", "--json", ip])
    try:
        node = json.loads(out).get("Node") or {} if code == 0 else {}
    except ValueError:
        node = {}
    return (node.get("ComputedName") or node.get("Name") or "").split(".")[0] or None


# ------------------------------------------------------------------ friend's side: the screen
class Screen:
    """wayvnc for one session, on a private socket (only this user can open the folder)."""
    def __init__(self):
        self.dir = runtime_dir() / "dantevera-remote-help"
        self.sock = self.dir / "vnc.sock"
        self.ctl = self.dir / "ctl.sock"
        self.proc = None

    def start(self):
        self.dir.mkdir(mode=0o700, exist_ok=True)
        os.chmod(self.dir, 0o700)
        for p in (self.sock, self.ctl):
            try:
                p.unlink()
            except OSError:
                pass
        cmd = ["wayvnc", "--unix-socket", "--render-cursor", "-S", str(self.ctl)]
        out = focused_output()
        if out:
            cmd += ["-o", out]
        self.proc = subprocess.Popen(cmd + [str(self.sock)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if self.sock.exists():
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    s.connect(str(self.sock))
                    return s
                except OSError:
                    s.close()
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        self.stop()
        raise RuntimeError("wayvnc didn't start")

    def next_output(self):
        _run(["wayvncctl", "-S", str(self.ctl), "output-cycle"])

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


def focused_output():
    code, out = _run(["hyprctl", "-j", "monitors"])
    try:
        for m in json.loads(out) if code == 0 else []:
            if m.get("focused"):
                return m.get("name")
    except (ValueError, AttributeError):
        pass
    return None


def downloads_dir():
    """Where received files go."""
    d = ""
    if not WINDOWS:
        d = _run(["xdg-user-dir", "DOWNLOAD"])[1].strip()
    d = Path(d) if d and Path(d) != _home() else _home() / "Downloads"
    return d / "Remote Help"


def ask_with_zenity(name, code, ts_name):
    """The friend's choice: 'allow', 'always', 'watch' or 'deny' (no answer in a minute = deny)."""
    name, ts_name = html.escape(name), html.escape(ts_name or "")     # they chose these: no formatting tricks
    who = name if not ts_name or ts_name.lower() == name.lower() else f"{name} ({ts_name} on your Tailscale)"
    text = (f"<b>{who}</b> wants to help you.\n\n"
            "They will see your screen and can use your mouse and keyboard, or only watch: you choose.\n"
            "Either way they can also see text you copy while they're connected.\n"
            f"Check with them: their screen shows the code <b>{code}</b>.\n\n"
            "A red bar stays at the top while they're connected. Click Stop there any time.")
    try:
        r = subprocess.run(["zenity", "--question", "--title=Remote Help", "--icon=dantevera", "--width=440",
                            f"--text={text}", "--ok-label=Allow", "--cancel-label=Deny",
                            "--extra-button=Only let them watch", "--extra-button=Always allow this PC", f"--timeout={ASK_TIMEOUT}"],
                           capture_output=True, text=True, timeout=ASK_TIMEOUT + 10)
    except (OSError, subprocess.TimeoutExpired):
        return "deny"
    if r.returncode == 0:
        return "allow"
    if "Always allow" in r.stdout:
        return "always"
    if "watch" in r.stdout:
        return "watch"
    return "deny"


def show_banner(name, watch=False):
    """The red bar with Stop. Returns the process; it ends when Stop is clicked. It gets messages and news about
    files as JSON lines, and gives back what the friend types and picks the same way."""
    return subprocess.Popen(["dantevera-remote-help", "--banner", name] + (["--watch"] if watch else []),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def notify(title, body):
    _run(["notify-send", "-a", "Remote Help", "-i", "dantevera", title, html.escape(body)])


def offer_help(name, addr):
    """Someone asks for your help: a message with a button that opens Remote Help and connects to them."""
    from urllib.parse import urlencode
    code, out = _run(["notify-send", "-a", "Remote Help", "-i", "dantevera", "-u", "critical", "-A", "help=Help them",
                      f"{name} asks for your help", "Click Help them to connect. They still have to click Allow on their PC."],
                     timeout=600)
    if code == 0 and out.strip() == "help":
        subprocess.Popen(["dantevera-remote-help"], env=dict(os.environ, DV_APP_QUERY=urlencode({"help": addr, "name": name})),
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class BarLink:
    """Talks to the red bar without ever waiting for it (a bar without pipes just gets nothing)."""
    def __init__(self, bar):
        self.out, self.to, self.buf = getattr(bar, "stdout", None), getattr(bar, "stdin", None), b""
        if self.to is not None:
            os.set_blocking(self.to.fileno(), False)

    def tell(self, msg):
        if self.to is not None:
            try:
                os.write(self.to.fileno(), json.dumps(msg).encode() + b"\n")
            except (OSError, ValueError):
                pass

    def read(self):
        data = os.read(self.out.fileno(), 65536)
        if not data:
            self.out = None        # it ended; the session loop sees that by itself
            return []
        self.buf += data
        *lines, self.buf = self.buf.split(b"\n")
        msgs = []
        for ln in lines:
            try:
                m = json.loads(ln)
            except ValueError:
                continue
            if isinstance(m, dict):
                msgs.append(m)
        return msgs


class Server:
    """The friend's side. One session at a time."""
    def __init__(self, cfg_path=None, cert=None, key=None, ask=ask_with_zenity, screen=Screen,
                 banner=show_banner, whois=tailscale_whois, notify=notify, offer=offer_help, folder=None):
        self.cfg_path = cfg_path
        cert, key = (cert, key) if cert else ensure_cert()
        self.ctx = server_context(cert, key)
        self.fp = fingerprint(ssl.PEM_cert_to_DER_cert(Path(cert).read_text()))
        self.ask, self.screen_cls, self.banner, self.whois, self.notify = ask, screen, banner, whois, notify
        self.busy = threading.Lock()
        self.offer, self.folder = offer, folder
        self.pleased = {}          # address -> time it last asked for our help
        self.denied = {}           # address -> time of the last Deny
        self.stop_now = threading.Event()
        self.srv = None

    def serve(self, bind, port=PORT):
        self.srv = socket.create_server((bind, port), reuse_port=False)
        self.srv.settimeout(1)
        while not self.stop_now.is_set():
            try:
                conn, addr = self.srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self.handle, args=(conn, addr[0]), daemon=True).start()
        self.srv.close()

    def close(self):
        self.stop_now.set()

    def handle(self, raw, addr):
        try:
            raw.settimeout(10)
            tls = self.ctx.wrap_socket(raw, server_side=True)
        except (OSError, ssl.SSLError):
            raw.close()
            return
        try:
            self._session(tls, addr)
        except (OSError, ValueError, ssl.SSLError, TimeoutError, ConnectionError):
            pass
        finally:
            try:
                tls.close()
            except OSError:
                pass

    def _session(self, tls, addr):
        frames = Frames()
        nonce = secrets.token_hex(16)
        tls.sendall(pack(CTRL, {"t": "hi", "v": VERSION, "name": my_name(), "nonce": nonce,
                                "can": ["please"]}))
        hello = _recv_ctrl(tls, frames, 15)
        if hello.get("t") == "please":
            return self._please(tls, addr, str(hello.get("name", "Someone"))[:60])
        if hello.get("t") != "hello":
            return
        cid, name = str(hello.get("id", ""))[:64], str(hello.get("name", "someone"))[:60]
        cfg = load_cfg(self.cfg_path)
        known = cfg["known"].get(cid)
        valid = bool(known and isinstance(hello.get("proof"), str) and
                     hmac.compare_digest(proof(known["secret"], nonce), hello["proof"]))
        if not cfg["accept"]:
            return tls.sendall(pack(CTRL, {"t": "no", "why": "off"}))
        if time.monotonic() - self.denied.get(addr, -1e9) < DENY_PAUSE:
            return tls.sendall(pack(CTRL, {"t": "no", "why": "denied"}))
        if not self.busy.acquire(blocking=False):
            return tls.sendall(pack(CTRL, {"t": "no", "why": "busy"}))
        try:
            if valid and known.get("always"):
                choice = "trusted"
            else:
                code = pair_code(self.fp, cid)
                tls.sendall(pack(CTRL, {"t": "asking", "code": code}))
                choice = self.ask(name, code, self.whois(addr))
            if choice not in ("allow", "always", "trusted", "watch"):
                self.denied[addr] = time.monotonic()
                return tls.sendall(pack(CTRL, {"t": "no", "why": "denied"}))
            if _hung_up(tls, frames):
                return                      # they gave up (Cancel) while the friend was deciding
            new_secret = None
            if not valid:
                new_secret = secrets.token_hex(32)

            def remember(c):
                k = c["known"].get(cid) if valid else None
                if k is None:
                    k = c["known"][cid] = {"name": name, "secret": new_secret, "always": False}
                k["name"] = name
                if choice == "always":
                    k["always"] = True
                k["last"] = int(time.time())
            update_cfg(remember, self.cfg_path)
            watch = choice == "watch"
            theirs = hello.get("can") if isinstance(hello.get("can"), list) else []
            try:
                screen = self.screen_cls()
                vnc = screen.start()
            except (OSError, RuntimeError):
                return tls.sendall(pack(CTRL, {"t": "no", "why": "screen"}))
            tls.sendall(pack(CTRL, {"t": "ok", "secret": new_secret, "always": choice in ("always", "trusted"),
                                    "watch": watch, "can": ["msg"] if watch else CAN}))
            bar = self.banner(name, watch=True) if watch else self.banner(name)
            self.notify("Remote Help", f"{name} {'can see this screen' if watch else 'is connected to this PC'}. Click Stop on the red bar to end it.")
            why = "ended"
            try:
                why = self._pump(tls, frames, vnc, screen, bar, watch, theirs)
            finally:
                vnc.close()
                screen.stop()
                if bar and bar.poll() is None:
                    bar.terminate()
                try:
                    tls.sendall(pack(CTRL, {"t": "end", "why": why}))
                except OSError:
                    pass
                self.notify("Remote Help", f"{name} is no longer connected.")
        finally:
            self.busy.release()

    def _please(self, tls, addr, name):
        """Someone on your Tailscale asks you to help them. Only shows a message; nothing is shared or opened."""
        now = time.monotonic()
        if now - self.pleased.get(addr, -1e9) < PLEASE_PAUSE:
            return tls.sendall(pack(CTRL, {"t": "no", "why": "again"}))
        self.pleased[addr] = now
        threading.Thread(target=self.offer, args=(self.whois(addr) or name, addr), daemon=True).start()
        tls.sendall(pack(CTRL, {"t": "told"}))

    def _pump(self, tls, frames, vnc, screen, bar, watch=False, theirs=()):
        link = BarLink(bar)
        link.tell({"kind": "can", "can": [c for c in theirs if c in CAN]})
        share = Share(lambda kind, data: tls.sendall(pack(kind, data)), link.tell,
                      self.folder or downloads_dir(), take_files=not watch)
        try:
            return self._loop(tls, frames, vnc, screen, bar, link, share, WatchFilter() if watch else None, theirs)
        finally:
            share.close()

    def _loop(self, tls, frames, vnc, screen, bar, link, share, only_watch, theirs):
        def to_screen(data):
            if only_watch:
                data = only_watch.feed(data)
            if data:
                vnc.sendall(data)
        tls.settimeout(None)
        vnc.settimeout(None)
        early, frames.pending = frames.pending, []
        for kind, body in early:
            if kind == DATA:
                to_screen(body)
            else:
                share.handle(kind, body)
        while True:
            if bar is not None and bar.poll() is not None:
                return "stopped"            # the friend clicked Stop (or the bar couldn't show: then too)
            if self.stop_now.is_set():
                return "stopped"
            for s in _readable([tls, vnc] + ([link.out] if link.out else []), 0.5):
                if s is link.out:
                    for m in link.read():
                        if m.get("t") == "msg" and "msg" in theirs:
                            share.say(m.get("text", ""))
                        elif m.get("t") == "file" and "file" in theirs:
                            share.send_path(str(m.get("path", "")))
                elif s is vnc:
                    data = vnc.recv(65536)
                    if not data:
                        return "screen"
                    tls.sendall(pack(DATA, data))
                else:
                    data = tls.recv(65536)
                    if not data:
                        return "left"
                    for kind, body in frames.feed(data):
                        if kind == DATA:
                            to_screen(body)
                        elif share.handle(kind, body):
                            pass
                        elif body.get("t") == "next":
                            screen.next_output()
                        elif body.get("t") == "bye":
                            return "left"


# ------------------------------------------------------------------ helper's side
class Refused(Exception):
    def __init__(self, why, text):
        super().__init__(text)
        self.why = why


WHY = {"off": "That PC isn't taking help requests (Remote Help → Get help is off there).",
       "busy": "Someone else is helping on that PC right now.",
       "denied": "Your friend clicked Deny (or didn't answer in time). Wait half a minute before asking again.",
       "screen": "That PC couldn't share its screen (is wayvnc installed? Is the desktop running?).",
       "key": "That PC's key is different from last time. That's normal if your friend reinstalled their PC. "
              "Ask them first. If they didn't reinstall, don't connect.",
       "lost": "The connection to your friend's PC was lost.",
       "unreachable": "Couldn't reach that PC. Is it on, on Tailscale, and has DanteVera's latest update?"}


def probe(host, port=PORT, timeout=3):
    """Does that PC run Remote Help? (Doesn't ask anything on its screen.)"""
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with client_context().wrap_socket(raw) as tls:
                msg = _recv_ctrl(tls, Frames(), timeout)
                return msg.get("t") == "hi" and {"name": msg.get("name"), "can": msg.get("can") or []}
    except (OSError, ssl.SSLError, ValueError, TimeoutError, ConnectionError):
        return False


def ask_for_help(host, port=PORT, timeout=8):
    """Ask the person at that PC to help you: 'told' (they see a message), 'again' (you just asked), 'old' (their
    DanteVera can't show it yet) or 'unreachable'."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with client_context().wrap_socket(raw) as tls:
                frames = Frames()
                if "please" not in (_recv_ctrl(tls, frames, timeout).get("can") or []):
                    return "old"
                tls.sendall(pack(CTRL, {"t": "please", "name": my_name()}))
                msg = _recv_ctrl(tls, frames, timeout)
                return "told" if msg.get("t") == "told" else "again"
    except (OSError, ssl.SSLError, ValueError, TimeoutError, ConnectionError):
        return "unreachable"


def connect(host, on_status=lambda st, info: None, port=PORT, cfg_path=None, timeout=ASK_TIMEOUT + 15, hold=None):
    """Ask to help the PC at host. Returns (tls socket, Frames, info) once the friend allows.
    hold(tls) is told the connection early, so Cancel can close it while the friend decides."""
    cfg = load_cfg(cfg_path)
    try:
        raw = socket.create_connection((host, port), timeout=8)
    except OSError:
        raise Refused("unreachable", WHY["unreachable"])
    try:
        tls = client_context().wrap_socket(raw)
    except (OSError, ssl.SSLError):
        raw.close()
        raise Refused("unreachable", WHY["unreachable"])
    if hold:
        hold(tls)
    try:
        fp = fingerprint(tls.getpeercert(binary_form=True))
        pinned = cfg["servers"].get(host)
        if pinned and pinned != fp:
            raise Refused("key", WHY["key"])
        frames = Frames()
        hi = _recv_ctrl(tls, frames, 10)
        if hi.get("t") != "hi":
            raise Refused("unreachable", WHY["unreachable"])
        secret = cfg["secrets"].get(fp)
        tls.sendall(pack(CTRL, {"t": "hello", "v": VERSION, "id": cfg["id"], "name": my_name(), "can": CAN,
                                "proof": proof(secret, hi["nonce"]) if secret else None}))
        friend = hi.get("name") or host
        on_status("waiting", {"friend": friend, "code": pair_code(fp, cfg["id"])})
        while True:
            msg = _recv_ctrl(tls, frames, timeout)
            if msg.get("t") == "asking":
                on_status("asking", {"friend": friend, "code": msg.get("code")})
            elif msg.get("t") == "ok":
                break
            elif msg.get("t") == "no":
                why = msg.get("why", "denied")
                raise Refused(why, WHY.get(why, WHY["denied"]))
        new = msg.get("secret")

        def remember(c):
            c["servers"][host] = fp
            if new:
                c["secrets"][fp] = new
        update_cfg(remember, cfg_path)
        tls.settimeout(None)
        return tls, frames, {"friend": friend, "always": bool(msg.get("always")), "watch": bool(msg.get("watch")),
                             "can": msg["can"] if isinstance(msg.get("can"), list) else []}
    except BaseException:
        tls.close()
        raise


# ------------------------------------------------------------------ the viewer bridge (127.0.0.1)
def ws_accept_key(key):
    return base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()


def ws_frame(data, op=2):
    n = len(data)
    if n < 126:
        head = struct.pack(">BB", 0x80 | op, n)
    elif n < 65536:
        head = struct.pack(">BBH", 0x80 | op, 126, n)
    else:
        head = struct.pack(">BBQ", 0x80 | op, 127, n)
    return head + data


class WSReader:
    """Frames from the browser (always masked)."""
    def __init__(self):
        self.buf = b""

    def feed(self, data):
        self.buf += data
        out = []
        while len(self.buf) >= 2:
            b0, b1 = self.buf[0], self.buf[1]
            n, i = b1 & 0x7F, 2
            if n == 126:
                if len(self.buf) < 4:
                    break
                n, i = struct.unpack(">H", self.buf[2:4])[0], 4
            elif n == 127:
                if len(self.buf) < 10:
                    break
                n, i = struct.unpack(">Q", self.buf[2:10])[0], 10
            if n > MAX_FRAME:
                raise ValueError("frame too big")
            masked = b1 & 0x80
            need = i + (4 if masked else 0) + n
            if len(self.buf) < need:
                break
            mask = self.buf[i:i + 4] if masked else b"\0\0\0\0"
            body = bytes(c ^ mask[k % 4] for k, c in enumerate(self.buf[need - n:need])) if masked else self.buf[need - n:need]
            self.buf = self.buf[need:]
            out.append((b0 & 0x0F, body))
        return out


def _later(secs, fn):
    t = threading.Timer(secs, fn)
    t.daemon = True      # a waiting timer must not keep the closed app running
    t.start()


class Bridge:
    """Shows the friend's screen: a tiny web server on 127.0.0.1 with the viewer page, noVNC and one
    WebSocket that carries the session. Only someone with the token can open it."""
    def __init__(self, tls, frames, on_end=lambda why: None, on_share=lambda ev: None, folder=None):
        self.tls, self.frames, self.on_end = tls, frames, on_end
        self.share = Share(lambda kind, data: self.tls.sendall(pack(kind, data)), on_share, folder or downloads_dir())
        self.token = secrets.token_urlsafe(18)
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        self.cmds = queue.Queue()
        self.wake_r, self.wake_w = socket.socketpair()
        self.used = False
        self.ended = threading.Event()
        self._fin = threading.Lock()
        self._done = False
        threading.Thread(target=self._accept, daemon=True).start()
        _later(90, self._unused)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/{self.token}/viewer.html"

    def send(self, msg):
        """A control message, or a function to run inside the session's loop."""
        self.cmds.put(msg)
        try:
            self.wake_w.send(b"x")
        except OSError:
            pass

    def end(self):
        self.send({"t": "bye"})
        _later(2, lambda: self._finish("left"))

    def _unused(self):
        if not self.used:
            self._finish("unused")

    def _finish(self, why):
        with self._fin:
            if self._done:
                return
            self._done = True
        for s in (self.tls, self.srv, self.wake_r, self.wake_w):
            try:
                s.close()
            except OSError:
                pass
        try:
            self.share.close()
            self.on_end(why)
        finally:
            self.ended.set()

    friend, can, watch = "", (), False

    def _accept(self):
        while not self.ended.is_set():
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._http, args=(c,), daemon=True).start()

    def _file(self, path):
        """viewer.html from the app; /novnc/… from Debian's novnc package."""
        if path == "viewer.html":
            p = Path(apps_dir()) / "remote-help" / "viewer.html"
            return p if p.is_file() else None
        if path.startswith("novnc/"):
            rel = path[len("novnc/"):]
            if ".." in rel.split("/") or rel.startswith("/") or "\\" in rel or ":" in rel:
                return None   # "novnc//etc/passwd" would have meant /etc/passwd
            for d in novnc_dirs():   # (no resolve(): Debian's novnc links some files elsewhere)
                p = Path(d) / rel
                if p.is_file():
                    return p
        return None

    def _http(self, c):
        try:
            c.settimeout(10)
            req = b""
            while b"\r\n\r\n" not in req and len(req) < 16384:
                chunk = c.recv(4096)
                if not chunk:
                    return c.close()
                req += chunk
            head, _, rest = req.partition(b"\r\n\r\n")
            lines = head.decode(errors="replace").split("\r\n")
            parts = lines[0].split(" ")
            hdr = {k.strip().lower(): v.strip() for k, _s, v in (ln.partition(":") for ln in lines[1:])}
            path = parts[1].split("?")[0] if len(parts) > 1 else "/"
            prefix = f"/{self.token}/"
            if not path.startswith(prefix):
                c.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                return c.close()
            path = path[len(prefix):]
            if path == "ws" and hdr.get("upgrade", "").lower() == "websocket" and not self.used:
                self.used = True
                proto = hdr.get("sec-websocket-protocol", "").split(",")[0].strip()
                c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Accept: {ws_accept_key(hdr.get('sec-websocket-key', ''))}\r\n"
                           + (f"Sec-WebSocket-Protocol: {proto}\r\n" if proto else "") + "\r\n").encode())
                c.settimeout(None)
                return self._pump(c, rest)
            f = self._file(path)
            if not f:
                c.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                return c.close()
            body = f.read_bytes()
            ctype = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                     ".png": "image/png", ".json": "application/json"}.get(f.suffix, "application/octet-stream")
            c.sendall(f"HTTP/1.1 200 OK\r\nContent-Type: {ctype}; charset=utf-8\r\nContent-Length: {len(body)}\r\n"
                      "Cache-Control: no-store\r\nConnection: close\r\n\r\n".encode() + body)
            c.close()
        except OSError:
            c.close()

    def _pump(self, ws, early):
        reader, why = WSReader(), "left"
        try:
            pending = reader.feed(early) if early else []
            backlog, self.frames.pending = self.frames.pending, []
            for kind, body in backlog:
                if kind == DATA:
                    ws.sendall(ws_frame(body))
                elif not self.share.handle(kind, body) and body.get("t") == "end":
                    why = body.get("why", "ended")
                    raise ConnectionError(why)
            while True:
                for op, body in pending:
                    if op == 8:
                        raise ConnectionError("viewer closed")
                    if op == 9:
                        ws.sendall(ws_frame(body, 10))
                    elif op in (0, 2):
                        self.tls.sendall(pack(DATA, body))
                pending = []
                while not self.cmds.empty():
                    cmd = self.cmds.get()
                    if callable(cmd):
                        cmd()
                    else:
                        self.tls.sendall(pack(CTRL, cmd))
                for s in _readable([self.tls, ws, self.wake_r], 5):
                    if s is self.wake_r:
                        self.wake_r.recv(64)
                    elif s is ws:
                        data = ws.recv(65536)
                        if not data:
                            raise ConnectionError("viewer closed")
                        pending += reader.feed(data)
                    else:
                        data = self.tls.recv(65536)
                        if not data:
                            why = "lost"
                            raise ConnectionError("friend closed")
                        for kind, body in self.frames.feed(data):
                            if kind == DATA:
                                ws.sendall(ws_frame(body))
                            elif self.share.handle(kind, body):
                                pass
                            elif body.get("t") == "end":
                                why = body.get("why", "ended")
                                raise ConnectionError(why)
        except (OSError, ValueError, ConnectionError, ssl.SSLError):
            pass
        try:
            ws.sendall(ws_frame(b"", 8))
            ws.close()
        except OSError:
            pass
        self._finish(why)


# ------------------------------------------------------------------ the app (both sides)
class RemoteHelpBackend:
    def __init__(self):
        self.fake = bool(os.environ.get("DV_FAKE"))
        self.emit = lambda *a: None
        self.bridge = None
        self.connecting = None
        self.pending_tls = None
        self.feeds = {}            # files the page is handing over: ref -> Feed
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self._fake_cfg = {"accept": True, "known": {"a1": {"name": "dante-surface", "always": True},
                                                    "b2": {"name": "dante-main", "always": False}}}

    # --- state
    def rpc_state(self):
        if self.fake:
            c = self._fake_cfg
            ts, ip, days = "on", "100.101.7.12", None
        else:
            c = load_cfg()
            st = tailscale_status() if tailscale_bin() else {}
            ts, me = tailscale_state(st), st.get("Self") or {}
            ip = next((a for a in me.get("TailscaleIPs") or [] if "." in a), None) if ts == "on" else None
            days = days_left(me.get("KeyExpiry")) if ts == "on" else None      # this PC's own sign-in
        helpers = [{"id": k, "name": v.get("name", "?"), "always": bool(v.get("always")), "last": v.get("last")}
                   for k, v in c["known"].items()]
        return {"tailscale": ts, "days": days, "ip": ip,
                "accept": c["accept"], "helpers": sorted(helpers, key=lambda h: h["name"].lower()),
                "daemon": self.fake or WINDOWS or _daemon_running(),
                "novnc": self.fake or any(Path(d).is_dir() for d in novnc_dirs()),
                "session": self._session_info(), "me": my_name(), "windows": WINDOWS}

    def _session_info(self):
        b = self.bridge
        if b and not b.ended.is_set():
            return {"url": b.url, "friend": getattr(b, "friend", ""), "can": b.can, "watch": b.watch}
        return None

    def rpc_peers(self):
        if self.fake:
            return [{"name": "friend-pc", "host": "100.88.1.4", "online": True, "os": "linux", "ready": True, "please": True},
                    {"name": "dante-surface", "host": "100.88.1.9", "online": True, "os": "linux", "ready": True},
                    {"name": "dante-windows", "host": "100.88.1.5", "online": True, "os": "windows", "ready": False},
                    {"name": "old-laptop", "host": "100.88.1.7", "online": False, "os": "linux", "ready": False}]
        peers = tailscale_peers()
        threads = []

        def check(p):
            hi = p["online"] and probe(p["host"])
            p["ready"], p["please"] = bool(hi), bool(hi and "please" in hi["can"])
        for p in peers:
            t = threading.Thread(target=check, args=(p,))
            t.start()
            threads.append(t)
        for t in threads:
            t.join(6)
        for p in peers:
            p.setdefault("ready", False)
            p.setdefault("please", False)
        return peers

    # --- helping someone
    def rpc_connect(self, host):
        host = str(host).strip()
        if not host:
            return {"ok": False}
        with self.lock:
            if self.connecting or self._session_info():
                return {"ok": False, "error": "Already connecting or connected."}
            self.connecting = host
            self.cancelled.clear()
        threading.Thread(target=self._connect, args=(host,), daemon=True).start()
        return {"ok": True}

    def _connect(self, host):
        try:
            if self.fake:
                self.emit("status", {"state": "waiting", "friend": host, "code": "482 913"})
                if self.cancelled.wait(1.2):
                    return
                self.emit("status", {"state": "asking", "friend": host, "code": "482 913"})
                if self.cancelled.wait(2.5):
                    return
                self.emit("status", {"state": "connected", "friend": host, "url": "viewer.html?fake=1", "can": CAN, "watch": False})
                return
            tls, frames, info = connect(host, lambda st, i: self.emit("status", dict(i, state=st)),
                                        hold=lambda t: setattr(self, "pending_tls", t))
            if self.cancelled.is_set():   # Cancel was clicked just as they allowed
                tls.close()
                return
            b = Bridge(tls, frames, on_end=lambda why: self.emit("status", {"state": "ended", "why": why}),
                       on_share=lambda ev: self.emit("share", ev))
            b.friend, b.can, b.watch = info["friend"], info["can"], info["watch"]
            self.bridge = b
            self.emit("status", {"state": "connected", "friend": info["friend"], "url": b.url, "can": b.can, "watch": b.watch})
        except Refused as e:
            self.emit("status", {"state": "refused", "why": e.why, "text": str(e), "host": host})
        except (OSError, TimeoutError, ConnectionError, ssl.SSLError, ValueError):
            if not self.cancelled.is_set():
                self.emit("status", {"state": "refused", "why": "unreachable", "text": WHY["unreachable"]})
        finally:
            self.connecting = None
            self.pending_tls = None

    def rpc_next_screen(self):
        if self.bridge:
            self.bridge.send({"t": "next"})
        return {"ok": True}

    def rpc_end(self):
        """End the session, or stop asking (Cancel) while the friend hasn't answered yet."""
        if self.connecting:
            self.cancelled.set()
            t = self.pending_tls
            if t:
                try:
                    t.shutdown(socket.SHUT_RDWR)   # wakes the waiting thread and tells their PC
                    t.close()
                except OSError:
                    pass
            return {"ok": True}
        if self.fake:
            self.emit("status", {"state": "ended", "why": "left"})
        elif self.bridge and not self.bridge.ended.is_set():
            self.bridge.end()
        return {"ok": True}

    def rpc_open_browser(self):
        info = self._session_info()
        if info and not self.fake:
            if WINDOWS:
                import webbrowser
                webbrowser.open(info["url"])
            else:
                subprocess.Popen(["xdg-open", info["url"]], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": bool(info)}

    # Messages and files. The page hands a file over in pieces, so it works the same in the app and a browser.
    def _live(self, what):
        return self.bridge if self._session_info() and what in self.bridge.can else None

    def rpc_say(self, text):
        if self.fake:
            _later(1.5, lambda: self.emit("share", {"kind": "msg", "text": "Thanks! (pretend friend)"}))
            return {"ok": True}
        b = self._live("msg")
        if b:
            b.send(lambda: b.share.say(text))
        return {"ok": bool(b)}

    def rpc_file_begin(self, name, size):
        ref = secrets.token_hex(8)
        size = int(size)
        if self.fake:
            for i in range(1, 6):
                _later(i * .4, lambda n=size * i // 5: self.emit("share", {"kind": "progress", "way": "out", "ref": ref, "n": n, "size": size}))
            _later(2.4, lambda: self.emit("share", {"kind": "saved", "way": "out", "ref": ref, "name": name}))
            return {"ok": True, "ref": ref}
        b = self._live("file")
        if not b or size < 0:
            return {"ok": False}
        feed = self.feeds[ref] = Feed(nudge=lambda: b.send(b.share.step))
        b.send(lambda: b.share.send_source(feed, str(name), size, ref))
        return {"ok": True, "ref": ref}

    def rpc_file_piece(self, ref, data):
        """One piece (base64). Waits while plenty is on its way; ok is False once this file has been given up."""
        if self.fake:
            return {"ok": True}
        feed = self.feeds.get(ref)
        ok = bool(feed) and feed.put(base64.b64decode(data))
        if not ok:
            self.rpc_file_stop(ref)
        return {"ok": ok}

    def rpc_file_stop(self, ref):
        """The page is done with it: all handed over, or cancelled."""
        feed, b = self.feeds.pop(ref, None), self.bridge
        if feed and b and not b.ended.is_set():
            def stop():
                o = b.share.out
                if o and o["ref"] == ref and o["sent"] < o["size"] and not feed.have:
                    b.share.stop_sending()
            b.send(stop)
        return {"ok": True}

    def rpc_open_downloads(self):
        d = downloads_dir()
        if self.fake or not d.is_dir():
            return {"ok": False}
        if WINDOWS:
            os.startfile(d)
        else:
            subprocess.Popen(["xdg-open", str(d)], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True}

    def rpc_ask_for_help(self, host):
        return {"result": "told" if self.fake else ask_for_help(str(host).strip())}

    # Copy and paste between the PCs, only when you press the button (their clipboard may hold private
    # things). On Windows the page uses the browser's own clipboard instead.
    def rpc_clipboard_get(self):
        if WINDOWS or not self._session_info():
            return {"ok": False}
        code, out = _run(["wl-paste", "--no-newline", "--type", "text"])
        return {"ok": code == 0 and bool(out), "text": out[:MAX_CLIP]}

    def rpc_clipboard_set(self, text):
        if WINDOWS or not self._session_info():
            return {"ok": False}
        try:    # (not through _run: wl-copy stays behind to serve the text and would hold its pipes open)
            r = subprocess.run(["wl-copy"], input=str(text)[:MAX_CLIP], text=True, timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": r.returncode == 0}
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False}

    def rpc_forget_server(self, host):
        """Your friend reinstalled (you asked them): forget the old key, so the next connect learns the new one."""
        if not self.fake:
            update_cfg(lambda c: c["servers"].pop(str(host), None))
        return {"ok": True}

    # --- getting help
    def _change(self, fn):
        if self.fake:
            fn(self._fake_cfg)
        else:
            update_cfg(fn)
        self.emit("changed", {})
        return {"ok": True}

    def rpc_set_accept(self, on):
        return self._change(lambda c: c.__setitem__("accept", bool(on)))

    def rpc_set_always(self, id, on):
        def f(c):
            if id in c["known"]:
                c["known"][id]["always"] = bool(on)
        return self._change(f)

    def rpc_forget_helper(self, id):
        return self._change(lambda c: c["known"].pop(id, None))

    def rpc_setup_tailscale(self):
        if WINDOWS:   # Tailscale's own Windows installer; sign in with the same account as your other PCs
            import webbrowser
            webbrowser.open("https://tailscale.com/download/windows")
            return {"ok": True}
        from .setup import SetupBackend
        b = SetupBackend()
        b.emit = self.emit
        return b.rpc_action("tailscale")


def _daemon_running():
    code, _ = _run(["pgrep", "-u", str(os.getuid()), "-f", "dantevera-remote-help --daemon"])
    return code == 0


# ------------------------------------------------------------------ the daemon
def daemon():
    """Runs at sign-in on every DanteVera PC. Listens only on the Tailscale address; follows it when
    Tailscale goes on, off or changes address."""
    import fcntl
    lock = open(runtime_dir() / "dantevera-remote-help.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0
    server = None
    current = None
    missed = 0
    while True:
        ip = tailscale_ip()
        missed = 0 if ip else missed + 1
        if ip is None and missed < 3 and current:
            time.sleep(3)       # Tailscale was slow to answer: don't end a running session for that
            continue
        if ip != current:
            if server:
                server.close()
                server = None
            current = ip
            if ip:
                try:
                    server = Server()
                    threading.Thread(target=server.serve, args=(ip,), daemon=True).start()
                except (OSError, subprocess.CalledProcessError, ssl.SSLError) as e:
                    print(f"remote help: can't listen on {ip}: {e}", flush=True)
                    server, current = None, None
        time.sleep(15)
