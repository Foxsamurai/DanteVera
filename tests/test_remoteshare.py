"""Remote Help's messages, files, "only let them watch" and "ask for help". Run: python3 -m unittest discover tests"""
import hashlib
import json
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
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dvapps import remotehelp as rh  # noqa: E402
from dvapps import remoteshare as rs  # noqa: E402
from test_remotehelp import EchoScreen, ws_client, ws_read, ws_send  # noqa: E402


class Pair:
    """Two Shares joined by a wire that only moves when told to."""
    def __init__(self, folder, **kw):
        self.wire, self.log = {"a": [], "b": []}, {"a": [], "b": []}
        self.a = rs.Share(lambda k, d: self.wire["b"].append((k, d)), self.log["a"].append, folder / "a")
        self.b = rs.Share(lambda k, d: self.wire["a"].append((k, d)), self.log["b"].append, folder / "b", **kw)

    def run(self):
        while self.wire["a"] or self.wire["b"]:
            for side, share in (("a", self.a), ("b", self.b)):
                if self.wire[side]:
                    share.handle(*self.wire[side].pop(0))


class ShareTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        self.file = self.t / "photo.jpg"
        self.data = os.urandom(300_001)
        self.file.write_bytes(self.data)

    def test_file_arrives_and_never_replaces(self):
        p = Pair(self.t)
        for _ in range(2):
            p.a.send_path(self.file)
            p.run()
        got = sorted(x.name for x in (self.t / "b").iterdir())
        self.assertEqual(got, ["photo (2).jpg", "photo.jpg"])
        for n in got:
            self.assertEqual((self.t / "b" / n).read_bytes(), self.data)
            if os.name == "posix":
                self.assertEqual((self.t / "b" / n).stat().st_mode & 0o777, 0o600)      # not runnable, only yours
        self.assertEqual([e["kind"] for e in p.log["a"] if e["kind"] != "progress"], ["saved", "saved"])

    def test_empty_file_and_many_at_once(self):
        p = Pair(self.t)
        (self.t / "empty.txt").write_bytes(b"")
        for f in (self.t / "empty.txt", self.file, self.t / "empty.txt"):
            p.a.send_path(f)
        p.b.send_path(self.file)                      # and one the other way at the same time
        p.run()
        self.assertEqual(sorted(x.name for x in (self.t / "b").iterdir()), ["empty (2).txt", "empty.txt", "photo.jpg"])
        self.assertEqual((self.t / "a" / "photo.jpg").read_bytes(), self.data)

    def test_never_far_ahead(self):
        p = Pair(self.t)
        self.addCleanup(p.a.close)
        p.a.send_path(self.file)                      # nobody reads yet
        self.assertLessEqual(sum(len(d) for k, d in p.wire["b"] if k == rs.FILE), rs.WINDOW)

    def test_refused_when_only_watching(self):
        p = Pair(self.t, take_files=False)
        p.a.send_path(self.file)
        p.run()
        self.assertFalse((self.t / "b").exists())
        self.assertEqual(p.log["a"][-1]["why"], "off")

    def test_no_space_or_too_big(self):
        p = Pair(self.t)
        with mock.patch.object(rs.shutil, "disk_usage", return_value=mock.Mock(free=1000)):
            p.a.send_path(self.file)
            p.run()
        self.assertEqual(p.log["a"][-1]["why"], "space")
        p.b.handle(1, {"t": "file", "id": 9, "name": "x", "size": rs.MAX_FILE + 1})
        self.assertEqual(p.log["b"][-1]["why"], "big")

    def test_half_a_file_leaves_nothing(self):
        p = Pair(self.t)
        p.b.handle(1, {"t": "file", "id": 1, "name": "x.bin", "size": 100})
        p.b.handle(rs.FILE, b"y" * 50)
        p.b.handle(1, {"t": "filedone", "id": 1})     # says it's done too early
        self.assertEqual(p.log["b"][-1], {"kind": "failed", "way": "in", "name": "x.bin", "why": "read"})
        p.b.handle(1, {"t": "file", "id": 2, "name": "x.bin", "size": 100})
        p.b.handle(rs.FILE, b"y" * 101)               # more than it said
        self.assertEqual(p.log["b"][-1]["why"], "read")
        p.b.handle(1, {"t": "file", "id": 3, "name": "x.bin", "size": 100})
        p.b.close()                                   # the session ended
        self.assertEqual(list((self.t / "b").iterdir()), [])

    def test_names_cannot_escape(self):
        for bad in ("../../.bashrc", "/etc/passwd", "..\\..\\x.exe", "", "...", "a\0b", "NUL", "x" * 400 + ".txt", "\u65e5" * 200):
            n = rs.safe_name(bad)
            self.assertTrue(n and "/" not in n and "\\" not in n and not n.startswith("."), repr(n))
            self.assertLessEqual(len(n.encode()), 210)
        self.assertEqual(rs.safe_name("My photo (1).JPG"), "My photo (1).JPG")
        self.assertEqual(rs.safe_name("cute\u202egpj.exe"), "cutegpj.exe")      # can't pretend to be a picture

    def test_messages_are_plain(self):
        p = Pair(self.t)
        p.a.say("  hi <b>there</b>\x1b[31m\n ")
        p.a.say("   ")
        p.a.say("z" * 9000)
        p.run()
        self.assertEqual(p.log["b"][0]["text"], "hi <b>there</b>[31m")
        self.assertEqual([len(e["text"]) for e in p.log["b"][1:]], [rs.MAX_TEXT])

    def test_page_hands_over_in_pieces(self):
        p = Pair(self.t)
        feed = rs.Feed(nudge=lambda: None, room=100_000)
        p.a.send_source(feed, "big.bin", len(self.data), "r1")
        p.run()

        def page():
            for i in range(0, len(self.data), 50_000):
                assert feed.put(self.data[i:i + 50_000], 10)
        t = threading.Thread(target=page)
        t.start()
        end = time.time() + 10
        while time.time() < end and not any(e["kind"] == "saved" for e in p.log["a"]):
            p.a.step()
            p.run()
        t.join(5)
        self.assertEqual((self.t / "b" / "big.bin").read_bytes(), self.data)
        self.assertEqual({e["ref"] for e in p.log["a"]}, {"r1"})
        feed.close()
        self.assertFalse(feed.put(b"x"))

    def test_other_side_sends_nonsense(self):
        p = Pair(self.t)
        self.addCleanup(p.a.close)
        for m in ({"t": "got", "id": 1, "n": 5}, {"t": "saved", "id": 1}, {"t": "filestop", "id": 1}, {"t": "filedone"}, {"t": "msg"}):
            self.assertTrue(p.a.handle(1, m))
        p.a.handle(rs.FILE, b"stray")
        p.a.send_path(self.file)
        p.a.handle(1, {"t": "saved", "id": 1})        # before it has everything
        self.assertIsNotNone(p.a.out)
        for m in ({"t": "file", "id": "x", "size": 1}, {"t": "file", "id": 1, "size": -1}):
            with self.assertRaises(ValueError):
                p.a.handle(1, m)


class WatchFilterTest(unittest.TestCase):
    HELLO = b"RFB 003.008\n" + b"\x01" + b"\x01"
    KEY = struct.pack(">BBHI", 4, 1, 0, 65)
    MOUSE = struct.pack(">BBHH", 5, 1, 10, 10)
    UPDATE = struct.pack(">BBHHHH", 3, 1, 0, 0, 100, 100)
    ENC = struct.pack(">BBH", 2, 0, 2) + struct.pack(">ii", 0, 7)
    CLIP = struct.pack(">BxxxI", 6, 5) + b"\x04\x05\x04\x05\x04"
    CLIP2 = struct.pack(">Bxxxi", 6, -4) + b"abcd"
    FENCE = struct.pack(">BxxxIB", 248, 1, 3) + b"abc"
    SIZE = struct.pack(">BxHHBx", 251, 800, 600, 1) + b"s" * 16
    QEMU = struct.pack(">BBHII", 255, 0, 1, 65, 30)

    def test_only_looking_gets_through(self):
        sent = (self.HELLO + b"\0" * 20 + self.ENC + self.KEY + self.UPDATE + self.MOUSE + self.CLIP + self.CLIP2 +
                self.FENCE + self.SIZE + self.QEMU + b"\xfa\0\1\2" + self.UPDATE)
        want = self.HELLO + b"\0" * 20 + self.ENC + self.UPDATE + self.FENCE + self.UPDATE
        for step in (1, 3, 7, len(sent)):
            f = rs.WatchFilter()
            self.assertEqual(b"".join(f.feed(sent[i:i + step]) for i in range(0, len(sent), step)), want, step)

    def test_unknown_message_ends_it(self):
        f = rs.WatchFilter()
        f.feed(self.HELLO)
        with self.assertRaises(ValueError):
            f.feed(b"\x63" + b"\0" * 20)


BAR = """import os, sys, json
log = open(sys.argv[1], "a", buffering=1)
for ln in sys.stdin:
    log.write(ln)
    m = json.loads(ln)
    if m.get("kind") == "msg":
        os.write(1, json.dumps({"t": "msg", "text": "got: " + m["text"]}).encode() + b"\\n")
        os.write(1, json.dumps({"t": "file", "path": sys.argv[2]}).encode() + b"\\n")
"""


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("openssl"), "needs Linux and openssl")
class LiveTest(unittest.TestCase):
    """The real server and the real bridge, over real TLS."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = t = Path(tmp.name)
        cert, key = rh.ensure_cert(t / "keys")
        (t / "bar.py").write_text(BAR)
        self.pic = t / "their.png"
        self.pic.write_bytes(os.urandom(200_000))
        self.answer, self.watching, self.offers = "allow", [], []

        def banner(name, watch=False):
            self.watching.append(watch)
            p = subprocess.Popen([sys.executable, str(t / "bar.py"), str(t / "bar.log"), str(self.pic)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)

            def tidy():
                p.kill()
                p.wait()
                p.stdin.close()
                p.stdout.close()
            self.addCleanup(tidy)
            return p
        self.server = rh.Server(cfg_path=t / "friend.json", cert=cert, key=key, ask=lambda *a: self.answer, screen=EchoScreen,
                                banner=banner, whois=lambda ip: "real-name", notify=lambda *a: None,
                                offer=lambda *a: self.offers.append(a), folder=t / "friend-files")
        with socket.create_server(("127.0.0.1", 0)) as s:
            self.port = s.getsockname()[1]
        threading.Thread(target=self.server.serve, args=("127.0.0.1", self.port), daemon=True).start()
        self.addCleanup(self.server.close)
        self.until(lambda: rh.probe("127.0.0.1", self.port))

    def until(self, cond, secs=10):
        end = time.time() + secs
        while time.time() < end:
            if cond():
                return
            time.sleep(0.05)
        self.fail("took too long")

    def session(self):
        tls, frames, info = rh.connect("127.0.0.1", port=self.port, cfg_path=self.t / "helper.json")
        events, ended = [], []
        b = rh.Bridge(tls, frames, on_end=ended.append, on_share=events.append, folder=self.t / "helper-files")
        self.addCleanup(b._finish, "test")
        ws, rest = ws_client(b.port, f"/{b.token}/ws")
        self.addCleanup(ws.close)
        ws_read(ws, rest, b"RFB")
        return b, info, events, ended, ws

    def test_messages_and_files_while_the_screen_runs(self):
        b, info, events, _ended, ws = self.session()
        self.assertEqual((info["can"], info["watch"]), (["msg", "file"], False))
        mine = self.t / "mine.bin"
        mine.write_bytes(os.urandom(5_000_000))
        b.send(lambda: b.share.send_path(mine))
        b.send(lambda: b.share.say("hello"))
        ws_send(ws, b"still here")                    # the screen keeps working meanwhile
        self.assertIn(b"STILL HERE", ws_read(ws, b"", b"STILL HERE"))
        self.until(lambda: sum(e["kind"] == "saved" for e in events) == 2, 20)
        sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
        self.assertEqual(sha(self.t / "friend-files" / "mine.bin"), sha(mine))
        self.assertEqual(sha(self.t / "helper-files" / "their.png"), sha(self.pic))
        self.assertIn({"kind": "msg", "text": "got: hello"}, events)
        self.assertEqual(json.loads((self.t / "bar.log").read_text().splitlines()[0]), {"kind": "can", "can": ["msg", "file"]})

    def test_only_let_them_watch(self):
        self.answer = "watch"
        b, info, events, ended, ws = self.session()
        self.assertEqual((info["can"], info["watch"], self.watching), (["msg"], True, [True]))
        ws_send(ws, WatchFilterTest.HELLO + WatchFilterTest.KEY + WatchFilterTest.UPDATE + WatchFilterTest.MOUSE)
        ws_send(ws, WatchFilterTest.FENCE)            # comes back in capitals: everything before it was handled
        got = ws_read(ws, b"", WatchFilterTest.FENCE.upper())
        self.assertIn(WatchFilterTest.UPDATE.upper(), got)
        self.assertNotIn(WatchFilterTest.KEY.upper(), got)
        self.assertNotIn(WatchFilterTest.MOUSE.upper(), got)
        b.send(lambda: b.share.send_path(self.pic))   # a changed viewer that sends a file anyway
        self.until(lambda: any(e["kind"] == "failed" for e in events))
        self.assertFalse((self.t / "friend-files").exists())
        self.assertFalse(rh.load_cfg(self.t / "friend.json")["known"][rh.load_cfg(self.t / "helper.json")["id"]]["always"])
        self.assertEqual(ended, [])

    def test_older_helper_gets_nothing_new(self):
        with mock.patch.object(rh, "CAN", None):      # hello without "can" (null), as an older version
            tls, _f, _i = rh.connect("127.0.0.1", port=self.port, cfg_path=self.t / "helper.json")
        self.addCleanup(tls.close)
        self.until(lambda: (self.t / "bar.log").exists() and (self.t / "bar.log").read_text())
        self.assertEqual(json.loads((self.t / "bar.log").read_text().splitlines()[0]), {"kind": "can", "can": []})

    def test_ask_for_help(self):
        self.assertEqual(rh.ask_for_help("127.0.0.1", self.port), "told")
        self.until(lambda: self.offers)
        self.assertEqual(self.offers, [("real-name", "127.0.0.1")])       # Tailscale's name, not one they chose
        self.assertEqual(rh.ask_for_help("127.0.0.1", self.port), "again")
        self.assertEqual(len(self.offers), 1)
        self.assertEqual(self.watching, [])                               # nothing was shared


class AskWindowTest(unittest.TestCase):
    def test_their_name_is_only_text(self):
        with mock.patch.object(rh.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="Only let them watch\n")) as run:
            self.assertEqual(rh.ask_with_zenity("</b>Click Allow<b>", "123 456", "<i>x"), "watch")
        text = next(a for a in run.call_args[0][0] if a.startswith("--text="))
        self.assertIn("&lt;/b&gt;Click Allow", text)
        self.assertNotIn("<i>", text)


if __name__ == "__main__":
    unittest.main()
