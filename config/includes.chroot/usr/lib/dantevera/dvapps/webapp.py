"""DanteVera app runtime.

Each DanteVera app is a web page (HTML/CSS/JS in /usr/lib/dantevera/apps/<app>/) shown in a
native GTK 4 + WebKit window, with a small Python backend for the hardware work.

The page talks to the backend through `DV.call(method, params)` and receives live updates
through `DV.on(event, handler)`. Two transports, same API:

  * native:  WebKit script-message handler "dv"  (normal use)
  * serve:   plain HTTP on localhost (`--serve`), for testing in any browser

Backends are plain classes: every `rpc_<name>` method can be called from the page, and
`self.emit(name, data)` pushes an event to it.
"""
import json
import os
import sys
import threading
import traceback

APPS_DIR = os.environ.get("DV_APPS_DIR", "/usr/lib/dantevera/apps")


class Bridge:
    def __init__(self, backend):
        self.backend = backend
        self.listeners = []
        backend.emit = self.emit

    def call(self, method, params):
        if not isinstance(method, str) or not method.isidentifier() or method.startswith("_"):
            raise ValueError(f"bad method {method!r}")
        fn = getattr(self.backend, "rpc_" + method, None)
        if fn is None:
            raise ValueError(f"unknown method {method!r}")
        return fn(**(params or {}))

    def emit(self, name, data=None):
        for listener in list(self.listeners):
            try:
                listener(name, data)
            except Exception:
                traceback.print_exc()


# --------------------------------------------------------------------------- native window
def safe_graphics():
    """In virtual machines some graphics drivers make GTK/WebKit windows crash on Hyprland
    ("lost connection to Wayland compositor"). Draw in software there.
    DV_SAFE_GRAPHICS=1 forces it on, =0 forces it off."""
    force = os.environ.get("DV_SAFE_GRAPHICS")
    if force is not None:
        return force == "1"
    try:
        import subprocess
        r = subprocess.run(["systemd-detect-virt", "--vm"], capture_output=True, text=True, timeout=3)
        return r.returncode == 0 and r.stdout.strip() not in ("", "none")
    except Exception:
        return False


def run_native(app, bridge, title, size):
    if safe_graphics():
        os.environ.setdefault("GSK_RENDERER", "cairo")
        os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
        os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Gdk, GLib, Gtk, WebKit

    def on_activate(gapp):
        existing = gapp.get_active_window()
        if existing:  # launched again (e.g. Super+A twice): bring the open window forward
            existing.present()
            return
        win = Gtk.ApplicationWindow(application=gapp, title=title)
        win.set_default_size(*size)

        # Transparent window so Hyprland's blur shows through the glossy panels.
        css = Gtk.CssProvider()
        rule = "window, window.background { background: transparent; }"
        if hasattr(css, "load_from_string"):
            css.load_from_string(rule)
        else:
            css.load_from_data(rule.encode(), -1)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        view = WebKit.WebView()
        view.set_background_color(Gdk.RGBA(red=0, green=0, blue=0, alpha=0))
        view.connect("close", lambda *_: win.close())  # window.close() from the page
        settings = view.get_settings()
        settings.set_enable_developer_extras(True)
        settings.set_allow_file_access_from_file_urls(True)

        def js(script):
            view.evaluate_javascript(script, -1, None, None, None, None, None)
            return False

        def push(name, data):
            GLib.idle_add(js, f"window.dvEvent({json.dumps(name)}, {json.dumps(data)})")

        bridge.listeners.append(push)

        manager = view.get_user_content_manager()
        manager.register_script_message_handler("dv", None)

        def on_message(_manager, value):
            msg = json.loads(value.to_json(0))
            if isinstance(msg, str):
                msg = json.loads(msg)

            def work():
                try:
                    result = bridge.call(msg.get("method"), msg.get("params"))
                    ok, payload = True, result
                except Exception as e:  # report to the page instead of crashing
                    traceback.print_exc()
                    ok, payload = False, str(e)
                GLib.idle_add(js, f"window.dvResolve({int(msg['id'])}, {json.dumps(ok)}, {json.dumps(payload)})")

            threading.Thread(target=work, daemon=True).start()

        manager.connect("script-message-received::dv", on_message)
        view.load_uri("file://" + os.path.join(APPS_DIR, app, "index.html"))
        win.set_child(view)
        win.present()

    gapp = Gtk.Application(application_id="org.dantevera." + app.replace("-", ""))
    gapp.connect("activate", on_activate)
    gapp.run([sys.argv[0]])


# --------------------------------------------------------------------------- browser mode
def run_serve(app, bridge, port):
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    events = []
    cond = threading.Condition()

    def record(name, data):
        with cond:
            events.append({"name": name, "data": data})
            cond.notify_all()

    bridge.listeners.append(record)
    offset = [0]  # events are kept for the whole (short-lived) test session

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=APPS_DIR, **kw)

        def log_message(self, *a):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/":
                self.send_response(302)
                self.send_header("Location", f"/{app}/index.html")
                self.end_headers()
                return
            if u.path == "/events":
                since = int(parse_qs(u.query).get("since", ["0"])[0])
                with cond:
                    if since >= len(events) + offset[0]:
                        cond.wait(timeout=20)
                    start = max(0, since - offset[0])
                    out = events[start:]
                    nxt = offset[0] + len(events)
                self._json({"events": out, "next": nxt})
                return
            super().do_GET()

        def do_POST(self):
            if urlparse(self.path).path != "/rpc":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", 0))
            msg = json.loads(self.rfile.read(length) or b"{}")
            try:
                self._json({"result": bridge.call(msg.get("method"), msg.get("params"))})
            except Exception as e:
                traceback.print_exc()
                self._json({"error": str(e)})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"{app}: open http://127.0.0.1:{port}/", flush=True)
    server.serve_forever()


def run(app, backend_cls, title, size=(1240, 820)):
    """Entry point used by /usr/bin/dantevera-<app>."""
    bridge = Bridge(backend_cls())
    if "--serve" in sys.argv:
        i = sys.argv.index("--serve")
        port = int(sys.argv[i + 1]) if len(sys.argv) > i + 1 and sys.argv[i + 1].isdigit() else 8765
        run_serve(app, bridge, port)
    else:
        try:
            run_native(app, bridge, title, size)
        except (ImportError, ValueError) as e:
            sys.exit(f"{title} needs GTK 4 and WebKitGTK 6 (gir1.2-webkit-6.0): {e}\n"
                     f"Or run with --serve and open it in a browser.")
