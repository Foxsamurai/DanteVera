"""Vera and a busy cloud model (Dec 2026: Gemini "always says high traffic"). Run: python3 -m unittest discover tests"""
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import vera_brains, vera_models as vm  # noqa: E402

BUSY = {"error": {"code": 503, "message": "This model is currently experiencing high demand. Please try again later.",
                  "status": "UNAVAILABLE"}}


class FakeGoogle(BaseHTTPRequestHandler):
    busy_models = set()
    asked = []

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        ids = ["gemini-9-flash", "gemini-8-flash", "gemini-9-flash-lite", "gemini-9-pro", "text-embedding-4"]
        self._send(200, {"data": [{"id": "models/" + i} for i in ids]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeGoogle.asked.append(body["model"])
        if body["model"] in FakeGoogle.busy_models:
            return self._send(503, BUSY)
        self._send(200, {"choices": [{"message": {"content": "hi from " + body["model"]}}]})


class BusyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeGoogle)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        FakeGoogle.asked = []
        vm.Gemini._ids = None
        self.p = [mock.patch.object(vm.Gemini, "BASE", self.base), mock.patch.object(vm.time, "sleep", lambda s: None)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_busy_model_hands_over_to_another_flash(self):
        FakeGoogle.busy_models = {"gemini-9-flash"}
        r = vm.Gemini("gemini-9-flash", api_key="k").complete("sys", [{"role": "user", "content": "hello"}], [])
        self.assertEqual(r["content"], "hi from gemini-8-flash")
        self.assertEqual(FakeGoogle.asked, ["gemini-9-flash"] * 3 + ["gemini-8-flash"])

    def test_all_busy_gives_plain_message(self):
        FakeGoogle.busy_models = {"gemini-9-flash", "gemini-8-flash", "gemini-9-flash-lite"}
        with self.assertRaises(vm.ModelError) as cm:
            vm.Gemini("gemini-9-flash", api_key="k").complete("sys", [{"role": "user", "content": "hello"}], [])
        self.assertIn("servers are busy", str(cm.exception))
        self.assertNotIn("gemini-9-pro", FakeGoogle.asked)
        self.assertTrue(vera_brains.is_limit(cm.exception))   # Auto mode lets this computer finish

    def test_busy_detection(self):
        self.assertTrue(vm.is_busy("503 from the model server: ..."))
        self.assertTrue(vm.is_busy(str(BUSY["error"])))
        self.assertFalse(vm.is_busy("429 from the model server: quota"))
        self.assertFalse(vm.is_busy("400 from the model server: bad request"))
