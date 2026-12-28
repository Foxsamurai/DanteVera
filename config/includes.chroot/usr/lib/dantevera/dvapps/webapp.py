"""DanteVera app runtime.

Each DanteVera app is a web page (HTML/CSS/JS in /usr/lib/dantevera/apps/<app>/) shown in a
native GTK 4 + WebKit window, with a small Python backend for the hardware work.

The page talks to the backend through `DV.call(method, params)` and receives live updates
through `DV.on(event, handler)`. Two transports, same API:

  * native:  WebKit script-message handler "dv"  (normal use)
  * serve:   plain HTTP on localhost (`--serve`), for testing in any browser, and for RemoteHelp.exe on
             Windows. Every website open in that browser can send requests to localhost too, so the
             page needs the key from its link (#k=…), and requests from other sites are refused.

Backends are plain classes: every `rpc_<name>` method can be called from the page, and
`self.emit(name, data)` pushes an event to it.
"""
import hmac
import json
import os
import secrets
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


def fits_screen(size):
    """Does a window of this size fit the screen you're on, by Hyprland's word? GTK 4.18 notices a screen getting
    smaller (its scale going up, also for a moment at sign-in) but not bigger again, and then keeps menus that wait
    in the background small: Start stayed 640x400 until you signed out."""
    try:
        from . import desk
        monitors = desk.hypr_json("monitors") or []
        m = next((m for m in monitors if m.get("focused")), monitors[0])
        width, height = desk.area_now(m)
    except Exception:
        return False
    return width >= size[0] and height >= size[1]


def run_native(app, bridge, title, size, popup=False, transient=False):
    if safe_graphics():
        os.environ.setdefault("GSK_RENDERER", "cairo")
        os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
        os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Gdk, GLib, Gtk, WebKit

    state = {"win": None, "shown_once": False, "auto_hid": 0.0}

    flag = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), f"dantevera-{app}.open")

    def show_popup(win):
        screens = [m.get_geometry() for m in Gdk.Display.get_default().get_monitors()]
        # The page asks for its full size only when GTK is wrong about the screen: it keeps the smallest it has seen
        wrong = any(g.width < size[0] or g.height < size[1] for g in screens) and fits_screen(size)
        win.get_child().set_size_request(*(size if wrong else (-1, -1)))
        win.present()
        if popup:  # lets a click anywhere else on the screen close it (popup-click)
            try:
                open(flag, "w").close()
            except OSError:
                pass
        GLib.timeout_add(30, lambda: (bridge.emit("shown", {}), False)[1])

    def hide_popup(win):
        win.set_visible(False)
        try:
            os.unlink(flag)
        except OSError:
            pass
        if transient:  # one-off screens (power) quit instead of waiting in the background
            win.get_application().quit()

    def popup_command(cmd):
        """toggle / show / hide / search: from dantevera-start (control socket) or a second launch."""
        import time
        win = state["win"]
        if win is None:
            return False
        if cmd == "away":  # clicked somewhere else on the screen (the desktop, the taskbar…)
            if win.get_visible():
                state["auto_hid"] = time.monotonic()
                hide_popup(win)
        elif cmd == "hide" or (cmd == "toggle" and win.get_visible()):
            hide_popup(win)
        elif cmd == "toggle" and time.monotonic() - state["auto_hid"] < 0.35:
            pass  # the click that closed it (focus moved to the Start key) shouldn't reopen it
        elif not win.get_visible():
            show_popup(win)
        return False

    def on_activate(gapp):
        existing = state["win"] or gapp.get_active_window()
        if existing:
            if popup:  # the Start menu: pressing Super again closes it
                popup_command("toggle")
                return
            existing.present()  # launched again (e.g. Super+A twice): bring the open window forward
            return
        win = Gtk.ApplicationWindow(application=gapp, title=title)
        state["win"] = win
        win.set_default_size(*size)
        if not popup:
            try:  # DanteVera's title bars are on: use them instead of drawing a second one
                from . import desk
                if desk.load()["titlebars"] and desk.hyprbars_installed():
                    win.set_decorated(False)
            except Exception:
                pass
        if popup:
            win.set_decorated(False)
            win.set_resizable(False)

            def on_active(w, _pspec):  # clicking anywhere else closes it, like Windows' Start
                import time
                if w.is_active():
                    state["shown_once"] = True
                elif state["shown_once"] and w.get_visible():
                    state["auto_hid"] = time.monotonic()
                    hide_popup(w)
            win.connect("notify::is-active", on_active)
            win.connect("close-request", lambda w: (hide_popup(w), True)[1])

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
        if popup:
            view.connect("close", lambda *_: hide_popup(win))  # window.close() hides the menu
        else:
            view.connect("close", lambda *_: win.close())  # window.close() from the page
        try:  # Settings → Accessibility → Text size makes the DanteVera apps bigger too
            from . import desk
            zoom = float(desk.load().get("text_scale", 1.0))
            if abs(zoom - 1.0) > 0.01:
                view.set_zoom_level(zoom)
        except Exception:
            pass
        settings = view.get_settings()
        settings.set_enable_developer_extras(True)
        settings.set_allow_file_access_from_file_urls(True)
        settings.set_javascript_can_access_clipboard(True)  # the right-click Cut / Copy / Paste menu

        def on_context_menu(*_a):  # the page draws its own right-click menu (shared/dv.js)
            return not os.environ.get("DV_DEBUG")
        view.connect("context-menu", on_context_menu)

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
        query = os.environ.get("DV_APP_QUERY", "")  # e.g. page=display, to open Settings on a page
        view.load_uri("file://" + os.path.join(APPS_DIR, app, "index.html") + ("?" + query if query else ""))
        win.set_child(view)
        if popup:
            gapp.hold()  # stay ready in the background so Start opens instantly
            serve_control(app, lambda cmd: GLib.idle_add(popup_command, cmd))
            if "--hidden" not in sys.argv:
                show_popup(win)
        else:
            win.present()

    gapp = Gtk.Application(application_id="org.dantevera." + app.replace("-", ""))
    gapp.connect("activate", on_activate)
    gapp.run([sys.argv[0]])


def control_path(app):
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), f"dantevera-{app}.sock")


def serve_control(app, handler):
    """A tiny socket so the Start key opens the menu instantly, without starting Python + GTK again."""
    import socket
    path = control_path(app)
    try:
        os.unlink(path)
    except OSError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    os.chmod(path, 0o600)
    srv.listen(4)

    def loop():
        while True:
            conn, _ = srv.accept()
            with conn:
                conn.settimeout(1)
                try:
                    cmd = conn.recv(64).decode().strip()
                except OSError:
                    continue
                if cmd in ("toggle", "show", "hide", "search", "away"):
                    handler(cmd)
    threading.Thread(target=loop, daemon=True).start()


# --------------------------------------------------------------------------- browser mode
def serve_url(port, key):
    """The page's link. The key is after the #: browsers never send that part anywhere."""
    return f"http://127.0.0.1:{port}/#k={key}"


def run_serve(app, bridge, port, key=None):
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    key = key or secrets.token_urlsafe(24)
    hosts = (f"127.0.0.1:{port}", f"localhost:{port}")
    events = []
    cond = threading.Condition()

    def record(name, data):
        with cond:
            events.append({"name": name, "data": data})
            if len(events) > 400:       # long-running (Remote Help for Windows): keep the recent ones
                del events[:200]
                offset[0] += 200
            cond.notify_all()

    bridge.listeners.append(record)
    offset = [0]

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

        def _refused(self, need_key):
            """Only our own page may talk to us. Host: a website can point its own name at 127.0.0.1.
            Origin: a website can send us forms. Key: neither knows it."""
            origin = self.headers.get("Origin")
            ok = self.headers.get("Host") in hosts and (origin is None or origin in [f"http://{h}" for h in hosts])
            if ok and need_key:
                ok = hmac.compare_digest((self.headers.get("X-DV-Key") or "").encode(), key.encode())
            if not ok:
                if self.command == "POST":    # Windows drops our answer if what they sent is left unread
                    self.connection.settimeout(5)
                    self.rfile.read(min(65536, max(0, int(self.headers.get("Content-Length") or 0))))
                self._json({"error": "refused"}, 403)
            return not ok

        def end_headers(self):
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Referrer-Policy", "no-referrer")
            super().end_headers()

        def do_HEAD(self):
            if not self._refused(False):
                super().do_HEAD()

        def do_GET(self):
            u = urlparse(self.path)
            if self._refused(need_key=u.path == "/events"):
                return
            if u.path == "/":
                self.send_response(302)
                self.send_header("Location", f"/{app}/index.html")
                self.end_headers()
                return
            if u.path == "/events":
                since = int(parse_qs(u.query).get("since", ["0"])[0])
                with cond:
                    if since < 0:   # a page that just loaded: only events from now on, never old ones
                        self._json({"events": [], "next": offset[0] + len(events)})
                        return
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
            if self._refused(need_key=True):
                return
            length = int(self.headers.get("Content-Length", 0))
            msg = json.loads(self.rfile.read(length) or b"{}")
            try:
                self._json({"result": bridge.call(msg.get("method"), msg.get("params"))})
            except Exception as e:
                traceback.print_exc()
                self._json({"error": str(e)})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"{app}: open {serve_url(port, key)}", flush=True)
    server.serve_forever()


def run(app, backend_cls, title, size=(1240, 820), popup=False, transient=False):
    """Entry point used by /usr/bin/dantevera-<app>."""
    bridge = Bridge(backend_cls())
    if "--serve" in sys.argv:
        i = sys.argv.index("--serve")
        port = int(sys.argv[i + 1]) if len(sys.argv) > i + 1 and sys.argv[i + 1].isdigit() else 8765
        run_serve(app, bridge, port)
    else:
        try:
            run_native(app, bridge, title, size, popup, transient)
        except (ImportError, ValueError) as e:
            sys.exit(f"{title} needs GTK 4 and WebKitGTK 6 (gir1.2-webkit-6.0): {e}\n"
                     f"Or run with --serve and open it in a browser.")
