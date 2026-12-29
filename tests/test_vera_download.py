"""A model download that was cut off (Dec 2026: the computer was turned off, and Vera thought the model was there).

PretendOllama does what Ollama 0.40 was seen doing: it lists a model whose file is empty or cut short, answers 500
about it, and "downloads" it again without downloading anything until it has been deleted."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import vera_brains, vera_models as vm  # noqa: E402

NAME = "gemma4:e4b"


class PretendOllama(BaseHTTPRequestHandler):
    files, stops, log = {}, False, []       # files: name -> [is it whole?, when]

    def log_message(self, *a):
        pass

    def answer(self, code, *lines):
        data = "".join(json.dumps(x) + "\n" for x in lines).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.answer(200, {"models": [{"name": n, "modified_at": when} for n, (_, when) in self.files.items()]})

    def body(self):
        name = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        self.log.append((self.command, self.path, name))
        return name

    def do_DELETE(self):
        self.answer(200 if self.files.pop(self.body(), None) else 404, {})

    def do_POST(self):
        name = self.body()
        if self.path == "/api/show":
            if name not in self.files:
                return self.answer(404, {"error": "not found"})
            if not self.files[name][0]:
                return self.answer(500, {"error": 'read GGUF metadata "/x": EOF'})
            return self.answer(200, {"capabilities": ["vision"]})
        if PretendOllama.stops:
            return self.answer(200, {"status": "pulling", "total": 100, "completed": 40})
        self.files.setdefault(name, [True, now()])
        self.answer(200, {"status": "pulling", "total": 100, "completed": 100}, {"status": "success"})


def now(ago=0):
    return datetime.fromtimestamp(time.time() - ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), PretendOllama)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        PretendOllama.files, PretendOllama.stops, PretendOllama.log = {}, False, []
        self.tmp = tempfile.TemporaryDirectory()
        self.boot = ("boot-1", time.time() - 3600)
        for p in (mock.patch.dict(os.environ, XDG_CONFIG_HOME=self.tmp.name), mock.patch.object(vm, "_boot", lambda: self.boot)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.o = vm.Ollama(NAME, self.base)

    def local_ready(self):
        return vera_brains.Brains({"models": {"ollama": NAME}, "endpoint": self.base}).local_ready()

    def pull(self):
        self.o.pull(NAME, lambda ev: None)

    def test_whole_model(self):
        self.pull()
        self.assertEqual(self.o.status(), {"running": True, "models": [NAME], "broken": False, "unfinished": False})
        self.assertTrue(self.local_ready())

    def test_listed_but_broken_is_not_ready_and_downloads_again(self):
        PretendOllama.files[NAME] = [False, now()]
        st = self.o.status()
        self.assertEqual((st["models"], st["broken"]), ([], True))
        self.assertFalse(self.local_ready())
        self.pull()
        self.assertIn(("DELETE", "/api/delete", NAME), PretendOllama.log)
        self.assertTrue(self.local_ready())

    def test_a_whole_model_is_never_deleted(self):
        PretendOllama.files[NAME] = [True, now()]
        self.pull()
        self.assertNotIn("DELETE", [x[0] for x in PretendOllama.log])

    def test_engine_stops_halfway(self):
        PretendOllama.stops = True
        with self.assertRaises(vm.ModelError):       # it used to say "Vera is ready"
            self.pull()
        self.assertTrue(self.o.status()["unfinished"])
        PretendOllama.stops = False
        self.pull()
        self.assertFalse(self.o.status()["unfinished"])

    def test_power_cut_before_it_was_on_the_disk(self):
        """The engine can read it, but the end of the file may be missing."""
        vm.note_pull(NAME, True)
        PretendOllama.files[NAME] = [True, now(ago=600)]
        self.assertFalse(self.o.status()["broken"])  # still the same start of the computer
        self.boot = ("boot-2", time.time() - 60)
        self.assertTrue(self.o.status()["broken"])
        self.pull()
        self.assertEqual(self.o.status()["models"], [NAME])

    def test_downloaded_in_a_terminal_since(self):
        vm.note_pull(NAME, True)
        self.boot = ("boot-2", time.time() - 60)
        PretendOllama.files[NAME] = [True, now()]
        self.assertFalse(self.o.status()["broken"])
        self.assertEqual(vm.started_pulls(), {})

    def test_engine_off(self):
        o = vm.Ollama(NAME, "http://127.0.0.1:9")
        self.assertEqual((o.status()["running"], o.status()["broken"]), (False, False))


if __name__ == "__main__":
    unittest.main()
