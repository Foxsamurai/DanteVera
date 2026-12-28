"""The browser version of an app (RemoteHelp.exe on Windows): only its own page may use it, not another website
open in the same browser. Run: python3 -m unittest discover tests"""
import http.client
import json
import socket
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import webapp  # noqa: E402

KEY = "the-right-key"


class Backend:
    def __init__(self):
        self.calls = []

    def rpc_press(self):
        self.calls.append("press")
        return "pressed"


class OnlyOurPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with socket.create_server(("127.0.0.1", 0)) as free:
            cls.port = free.getsockname()[1]
        cls.backend = Backend()
        threading.Thread(target=webapp.run_serve, args=("remote-help", webapp.Bridge(cls.backend), cls.port, KEY),
                         daemon=True).start()
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

    def setUp(self):
        self.backend.calls.clear()

    def ask(self, method, path, body=None, host=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(c.close)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        c.request(method, path, body=body, headers={"Host": host or f"127.0.0.1:{self.port}", **headers})
        r = c.getresponse()
        return r.status, r.read()

    def press(self, **kw):
        return self.ask("POST", "/rpc", json.dumps({"method": "press"}), **kw)

    def test_our_page(self):
        me = f"http://127.0.0.1:{self.port}"
        for kw in ({}, {"Origin": me}, {"host": f"localhost:{self.port}", "Origin": f"http://localhost:{self.port}"}):
            code, body = self.press(X_DV_Key=KEY, **kw)
            self.assertEqual((code, json.loads(body)), (200, {"result": "pressed"}))
        code, body = self.ask("GET", "/events?since=-1", X_DV_Key=KEY)
        self.assertEqual((code, json.loads(body)["events"]), (200, []))

    def test_another_website_is_refused(self):
        evil = "https://evil.example"
        tries = {"a form, without the key": {"Origin": evil, "Content_Type": "text/plain"},
                 "no key at all": {},
                 "a wrong key": {"X_DV_Key": "guess"},
                 "an odd key": {"X_DV_Key": "\u00e9"},
                 "the right key from another site": {"X_DV_Key": KEY, "Origin": evil},
                 "a hidden frame": {"X_DV_Key": KEY, "Origin": "null"},
                 "its own name pointed at this PC": {"X_DV_Key": KEY, "host": f"evil.example:{self.port}"}}
        for name, kw in tries.items():
            with self.subTest(name):
                self.assertEqual(self.press(**kw)[0], 403)
        self.assertEqual(self.backend.calls, [])

    def test_another_website_cannot_listen(self):
        self.assertEqual(self.ask("GET", "/events?since=-1")[0], 403)
        self.assertEqual(self.ask("GET", "/remote-help/index.html", host="evil.example")[0], 403)
        self.assertEqual(self.ask("HEAD", "/remote-help/index.html", host="evil.example")[0], 403)

    def test_link_and_new_key_every_time(self):
        self.assertEqual(webapp.serve_url(5, "abc"), "http://127.0.0.1:5/#k=abc")
        code, body = self.ask("GET", "/events", X_DV_Key="")
        self.assertEqual(code, 403)
        self.assertNotIn(KEY.encode(), body)


class PopupSize(unittest.TestCase):
    """GTK keeps thinking a screen is small after its scale went up and down again: Hyprland's size decides."""
    def test_fits_the_screen_you_are_on(self):
        def screen(scale, focused=True, transform=0):
            return {"name": "A", "width": 1280, "height": 800, "scale": scale, "focused": focused, "transform": transform}
        for monitors, want in (([screen(1)], True), ([screen(2)], False), ([screen(1, False), screen(2)], False),
                               ([screen(1, transform=1)], True), ([], False), (None, False)):
            with unittest.mock.patch("dvapps.desk.hypr_json", return_value=monitors):
                self.assertIs(webapp.fits_screen((680, 600)), want, monitors)


if __name__ == "__main__":
    unittest.main()
