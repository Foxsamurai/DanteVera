"""Tests for Remote Help (dvapps/remotehelp.py): a real encrypted session between a pretend helper
and a pretend friend's PC, with a fake screen (an echo server instead of wayvnc), a fake Allow/Deny
answer and a fake red bar. Linux only (unix sockets, openssl). Run: python3 -m unittest discover tests"""
import base64
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import remotehelp as rh  # noqa: E402


class LogicTest(unittest.TestCase):
    def test_viewer_files_stay_in_novnc(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "core").mkdir()
            (Path(d) / "core" / "rfb.js").write_text("x")
            old = os.environ.get("DV_NOVNC")
            os.environ["DV_NOVNC"] = d
            try:
                self.assertEqual(rh.Bridge._file(None, "novnc/core/rfb.js"), Path(d) / "core" / "rfb.js")
                for bad in ("novnc//etc/passwd", "novnc/../../etc/passwd", "novnc/core/../../x", "novnc/C:\\x"):
                    self.assertIsNone(rh.Bridge._file(None, bad), bad)
            finally:
                if old is None:
                    os.environ.pop("DV_NOVNC", None)
                else:
                    os.environ["DV_NOVNC"] = old

    def test_frames_split_and_joined(self):
        data = rh.pack(rh.CTRL, {"t": "hi"}) + rh.pack(rh.DATA, b"abc") + rh.pack(rh.DATA, b"x" * 70000)
        f, got = rh.Frames(), []
        for i in range(0, len(data), 7):
            got += f.feed(data[i:i + 7])
        self.assertEqual(got, [(rh.CTRL, {"t": "hi"}), (rh.DATA, b"abc"), (rh.DATA, b"x" * 70000)])

    def test_bad_frames(self):
        with self.assertRaises(ValueError):
            rh.Frames().feed(struct.pack(">BI", 7, 1) + b"x")
        with self.assertRaises(ValueError):
            rh.Frames().feed(struct.pack(">BI", 0, rh.MAX_FRAME + 1))

    def test_websocket_frames(self):
        mask = b"\x01\x02\x03\x04"
        for payload in (b"hi", b"y" * 300, b"z" * 70000):
            n = len(payload)
            head = bytes([0x82]) + (bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + struct.pack(">H", n) if n < 65536
                                     else bytes([0xFF]) + struct.pack(">Q", n))
            body = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
            self.assertEqual(rh.WSReader().feed(head + mask + body), [(2, payload)])
        self.assertEqual(rh.ws_accept_key("dGhlIHNhbXBsZSBub25jZQ=="), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def test_pair_code_and_proof(self):
        self.assertRegex(rh.pair_code("ab" * 32, "id1"), r"^\d{3} \d{3}$")
        self.assertEqual(rh.pair_code("ab" * 32, "id1"), rh.pair_code("ab" * 32, "id1"))
        self.assertNotEqual(rh.proof("00" * 32, "11" * 16), rh.proof("01" + "00" * 31, "11" * 16))

    def test_settings_private(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "rh.json"
            c = rh.load_cfg(p)
            self.assertTrue(c["accept"])
            self.assertEqual(len(c["id"]), 32)
            if os.name == "posix":
                self.assertEqual(p.stat().st_mode & 0o777, 0o600)


class EchoScreen:
    """Pretend wayvnc: says RFB hello, then echoes what it gets in capitals."""
    started = 0

    def __init__(self):
        self.a, b = socket.socketpair()
        self.b = b
        self.next = 0

    def start(self):
        EchoScreen.started += 1

        def run():
            self.b.sendall(b"RFB 003.008\n")
            while True:
                try:
                    d = self.b.recv(4096)
                except OSError:
                    return
                if not d:
                    return
                self.b.sendall(d.upper())
        threading.Thread(target=run, daemon=True).start()
        return self.a

    def next_output(self):
        self.next += 1

    def stop(self):
        try:
            self.b.close()
        except OSError:
            pass


def ws_client(port, path):
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: binary\r\n\r\n").encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += s.recv(4096)
    head, _, rest = resp.partition(b"\r\n\r\n")
    assert b"101" in head.split(b"\r\n")[0], head
    assert rh.ws_accept_key(key).encode() in head
    return s, rest


def ws_send(s, data):
    mask = os.urandom(4)
    s.sendall(bytes([0x82, 0x80 | len(data)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))


def ws_read(s, buf, want, secs=5):
    """Read server frames until their payloads contain `want`."""
    end, got = time.time() + secs, b""
    while time.time() < end:
        while len(buf) >= 2:
            n, i = buf[1] & 0x7F, 2
            if n == 126:
                n, i = struct.unpack(">H", buf[2:4])[0], 4
            elif n == 127:
                n, i = struct.unpack(">Q", buf[2:10])[0], 10
            if len(buf) < i + n:
                break
            got += buf[i:i + n]
            buf = buf[i + n:]
        if want in got:
            return got
        s.settimeout(max(0.1, end - time.time()))
        try:
            d = s.recv(65536)
        except socket.timeout:
            break
        if not d:
            break
        buf += d
    return got


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("openssl"), "needs Linux and openssl")
class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.friend_cfg, self.helper_cfg = t / "friend.json", t / "helper.json"
        cert, key = rh.ensure_cert(t / "keys")
        self.answers, self.asked = [], []
        self.bars = []

        def ask(name, code, ts):
            self.asked.append((name, code))
            return self.answers.pop(0) if self.answers else "deny"

        def banner(name):
            p = subprocess.Popen(["sleep", "60"])
            self.bars.append(p)
            return p
        self.server = rh.Server(cfg_path=self.friend_cfg, cert=cert, key=key, ask=ask, screen=EchoScreen,
                                banner=banner, whois=lambda ip: "helper-pc", notify=lambda *a: None)
        s = socket.create_server(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        threading.Thread(target=self.server.serve, args=("127.0.0.1", self.port), daemon=True).start()
        time.sleep(0.3)
        os.environ["DV_APPS_DIR"] = str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera/apps")

    def tearDown(self):
        self.server.close()
        for b in self.bars:
            b.kill()
        self.tmp.cleanup()

    def connect(self, **kw):
        statuses = []
        tls, frames, info = rh.connect("127.0.0.1", lambda st, i: statuses.append((st, i)), port=self.port,
                                       cfg_path=self.helper_cfg, **kw)
        return tls, frames, info, statuses

    def test_allow_then_screen_flows_both_ways(self):
        self.answers = ["allow"]
        tls, frames, info, statuses = self.connect()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(statuses[-1][0], "asking")
        self.assertEqual(statuses[-1][1]["code"], self.asked[0][1])   # both screens show the same code
        ended = []
        b = rh.Bridge(tls, frames, on_end=ended.append)
        # the viewer page and nothing without the token
        page = socket.create_connection(("127.0.0.1", b.port))
        page.sendall(f"GET /{b.token}/viewer.html HTTP/1.1\r\n\r\n".encode())
        self.assertIn(b"200 OK", page.recv(65536))
        page.close()
        bad = socket.create_connection(("127.0.0.1", b.port))
        bad.sendall(b"GET /wrong/viewer.html HTTP/1.1\r\n\r\n")
        self.assertIn(b"404", bad.recv(1024))
        bad.close()
        ws, rest = ws_client(b.port, f"/{b.token}/ws")
        self.assertIn(b"RFB 003.008", ws_read(ws, rest, b"RFB"))
        ws_send(ws, b"click")
        self.assertIn(b"CLICK", ws_read(ws, b"", b"CLICK"))
        self.assertEqual(len(self.bars), 1)
        self.assertIsNone(self.bars[0].poll())           # the red bar is up while connected
        b.end()
        self.assertTrue(b.ended.wait(5))
        time.sleep(0.5)
        self.assertIsNotNone(self.bars[0].poll())        # and gone after

    def test_always_allow_needs_the_real_secret(self):
        self.answers = ["always"]
        tls, *_ = self.connect()
        tls.close()
        time.sleep(0.5)
        tls, _f, info, _s = self.connect()               # second time: in without asking
        self.assertEqual(len(self.asked), 1)
        self.assertTrue(info["always"])
        tls.close()
        time.sleep(0.5)
        # a PC that copies the id but not the secret is asked again (and denied here)
        rh.update_cfg(lambda c: c["secrets"].clear(), self.helper_cfg)
        with self.assertRaises(rh.Refused) as e:
            self.connect()
        self.assertEqual(e.exception.why, "denied")
        self.assertEqual(len(self.asked), 2)

    def test_deny_and_pause(self):
        self.answers = ["deny"]
        with self.assertRaises(rh.Refused) as e:
            self.connect()
        self.assertEqual(e.exception.why, "denied")
        self.answers = ["allow"]
        with self.assertRaises(rh.Refused):              # asking again at once is refused without a question
            self.connect()
        self.assertEqual(len(self.asked), 1)

    def test_off(self):
        rh.update_cfg(lambda c: c.__setitem__("accept", False), self.friend_cfg)
        with self.assertRaises(rh.Refused) as e:
            self.connect()
        self.assertEqual(e.exception.why, "off")
        self.assertEqual(self.asked, [])

    def test_changed_key_is_refused(self):
        rh.update_cfg(lambda c: c["servers"].__setitem__("127.0.0.1", "00" * 32), self.helper_cfg)
        with self.assertRaises(rh.Refused) as e:
            self.connect()
        self.assertEqual(e.exception.why, "key")
        self.assertEqual(self.asked, [])

    def test_stop_on_the_red_bar(self):
        self.answers = ["allow"]
        tls, frames, *_ = self.connect()
        ended = []
        b = rh.Bridge(tls, frames, on_end=ended.append)
        ws, rest = ws_client(b.port, f"/{b.token}/ws")
        ws_read(ws, rest, b"RFB")
        self.bars[0].terminate()                         # the friend clicked Stop
        self.assertTrue(b.ended.wait(5))
        self.assertEqual(ended, ["stopped"])

    def test_probe_asks_nothing(self):
        self.assertTrue(rh.probe("127.0.0.1", self.port))
        self.assertEqual(self.asked, [])

    def test_cancel_while_friend_decides(self):
        before = EchoScreen.started
        release = threading.Event()

        def slow_ask(name, code, ts):
            self.asked.append(name)
            release.wait(5)
            return "allow"
        self.server.ask = slow_ask
        held = []
        t = threading.Thread(target=lambda: self.assertRaises(Exception, rh.connect, "127.0.0.1", port=self.port,
                                                              cfg_path=self.helper_cfg, hold=held.append))
        t.start()
        time.sleep(0.8)
        held[0].shutdown(socket.SHUT_RDWR)               # Cancel (as RemoteHelpBackend.rpc_end does)
        held[0].close()
        release.set()                                    # ...then the friend clicks Allow
        t.join(5)
        time.sleep(0.5)
        self.assertEqual(EchoScreen.started, before)     # their screen was never shared
        self.assertEqual(self.bars, [])


class FakeAppTest(unittest.TestCase):
    def test_fake_backend(self):
        os.environ["DV_FAKE"] = "1"
        try:
            b = rh.RemoteHelpBackend()
            events = []
            b.emit = lambda n, d=None: events.append((n, d))
            st = b.rpc_state()
            self.assertEqual(st["tailscale"], "on")
            self.assertTrue(any(p["ready"] for p in b.rpc_peers()))
            b.rpc_connect("friend-pc")
            end = time.time() + 6
            while time.time() < end and not any(d and d.get("state") == "connected" for _n, d in events):
                time.sleep(0.1)
            self.assertTrue(any(d and d.get("state") == "connected" for _n, d in events))
            b.rpc_set_always("b2", True)
            self.assertTrue(next(h for h in b.rpc_state()["helpers"] if h["id"] == "b2")["always"])
        finally:
            del os.environ["DV_FAKE"]



class SmallPartsTest(unittest.TestCase):
    def test_tailscale_sign_in_days_left(self):
        now = 1_800_000_000      # 2027-01-15 08:00 UTC
        self.assertEqual(rh.days_left("2027-01-25T09:00:00Z", now), 10)
        self.assertEqual(rh.days_left("2027-01-15T09:00:00.123Z", now), 0)
        self.assertLess(rh.days_left("2027-01-01T00:00:00Z", now), 0)
        for never in (None, "", "0001-01-01T00:00:00Z", "soon"):
            self.assertIsNone(rh.days_left(never, now))

    def test_one_slow_answer_is_not_off(self):
        good = '{"BackendState": "Running", "Self": {"TailscaleIPs": ["100.1.1.9", "fd7a::1"], "KeyExpiry": "2099-01-01T00:00:00Z"}}'
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": d, "APPDATA": d}), \
                mock.patch.object(rh, "tailscale_bin", return_value="tailscale"), \
                mock.patch.object(rh, "_run", side_effect=[(1, ""), (0, good), (1, ""), (1, ""), (1, ""), (1, "")]):
            st = rh.RemoteHelpBackend().rpc_state()
            self.assertEqual((st["tailscale"], st["ip"]), ("on", "100.1.1.9"))
            self.assertGreater(st["days"], 1000)
        with mock.patch.object(rh, "tailscale_bin", return_value="tailscale"), mock.patch.object(rh, "_run", return_value=(1, "")):
            self.assertEqual((rh.tailscale_state(), rh.tailscale_peers()), ("off", []))

    @unittest.skipUnless(sys.platform.startswith("linux"), "the daemon is for Linux")
    def test_daemon_keeps_going_through_a_slow_answer(self):
        class Done(Exception):
            pass
        made = []

        class FakeServer:
            def __init__(self):
                made.append(self)
                self.closed = False

            def serve(self, ip):
                pass

            def close(self):
                self.closed = True
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": d}), \
                mock.patch.object(rh, "Server", FakeServer), mock.patch.object(rh.time, "sleep"):
            for answers, closed in ((["100.1.1.1", None, None, "100.1.1.1", Done], False), (["100.1.1.1", None, None, None, Done], True)):
                made.clear()
                with mock.patch.object(rh, "tailscale_ip", side_effect=answers), self.assertRaises(Done):
                    rh.daemon()
                self.assertEqual([s.closed for s in made], [closed], answers)

    def test_clipboard_only_during_a_session(self):
        b = rh.RemoteHelpBackend()
        with mock.patch.object(rh, "_run", side_effect=AssertionError("must not look")):
            self.assertEqual(b.rpc_clipboard_get(), {"ok": False})
            self.assertEqual(b.rpc_clipboard_set("x"), {"ok": False})

    def test_reinstalled_friend_can_be_accepted(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": d, "APPDATA": d}):
            rh.update_cfg(lambda c: c["servers"].update({"100.1.1.1": "old", "100.1.1.2": "other"}))
            rh.RemoteHelpBackend().rpc_forget_server("100.1.1.1")
            self.assertEqual(rh.load_cfg()["servers"], {"100.1.1.2": "other"})


class WindowsPartsTest(unittest.TestCase):
    """Bits RemoteHelp.exe (Windows) relies on, checked here too."""

    def test_key_without_openssl(self):
        import importlib.util
        if not importlib.util.find_spec("cryptography"):
            self.skipTest("cryptography not installed")
        import ssl
        d = Path(tempfile.mkdtemp())
        rh._make_cert(d / "cert.pem", d / "key.pem")
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(d / "cert.pem", d / "key.pem")

    def test_browser_page_gets_no_old_events(self):
        import json as _json
        import urllib.request
        from dvapps import webapp

        b = webapp.Bridge.__new__(webapp.Bridge)
        b.listeners = []
        with socket.create_server(("127.0.0.1", 0)) as free:   # any free port
            port = free.getsockname()[1]
        threading.Thread(target=webapp.run_serve, args=("x", b, port, "k1"), daemon=True).start()
        for _ in range(50):
            if b.listeners:
                break
            time.sleep(0.05)
        b.listeners[0]("status", {"state": "connected", "url": "old"})
        get = lambda since: _json.load(urllib.request.urlopen(urllib.request.Request(  # noqa: E731
            f"http://127.0.0.1:{port}/events?since={since}", headers={"X-DV-Key": "k1"}), timeout=5))
        for _ in range(50):
            try:
                fresh = get(-1)
                break
            except OSError:
                time.sleep(0.1)
        self.assertEqual(fresh["events"], [])          # a page that just loaded doesn't replay "connected"
        b.listeners[0]("status", {"state": "ended"})
        self.assertEqual([e["data"]["state"] for e in get(fresh["next"])["events"]], ["ended"])


if __name__ == "__main__":
    unittest.main()
