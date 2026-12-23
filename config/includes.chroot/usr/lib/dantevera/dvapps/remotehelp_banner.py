"""The red bar at the top of the friend's screen while someone is connected through Remote Help:
"● NAME is connected to this PC · 03:12 · Message · Send a file · Stop". Clicking Stop (or closing it) ends the
session. Their messages show under it. It talks with the session (remotehelp.py) in JSON lines: news comes in on
stdin, what you write or pick goes out on stdout.

A GTK 3 layer-shell surface on every screen, above windows (OVERLAY), with keyboard
interactivity NONE so it never takes the keyboard from the friend's apps. Without gtk-layer-shell
it's a small normal window."""
import json
import os
import subprocess
import sys
import threading
import time


def news(ev):
    """What the bar says about something that happened, or None."""
    k, way, name = ev.get("kind"), ev.get("way"), ev.get("name", "file")
    if k == "progress" and ev.get("size"):
        return f"{'Sending' if way == 'out' else 'Getting'} {name}: {100 * ev.get('n', 0) // ev['size']}%"
    if k == "saved":
        return f"Sent {name}" if way == "out" else f"Got {name}. It's in Downloads, in the Remote Help folder."
    if k == "failed":
        why = {"space": "not enough free space", "big": "it's too big", "off": "they can't take files", "read": "it couldn't be read",
               "disk": "it couldn't be saved", "many": "too many files at once"}.get(ev.get("why"), "it was stopped")
        return f"{name}: {why}"
    return None


def give(msg):
    try:
        os.write(1, json.dumps(msg).encode() + b"\n")
    except OSError:
        pass


def ask_text(name, before=""):
    """A small window to write a message in."""
    text = "Your message:" if not before else "They wrote:\n" + before.replace("&", "&amp;").replace("<", "&lt;") + "\n\nYour answer:"
    r = subprocess.run(["zenity", "--entry", f"--title=Message to {name}", f"--text={text}", "--ok-label=Send", "--width=420"],
                       capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        give({"t": "msg", "text": r.stdout.strip()})


def ask_file(name):
    r = subprocess.run(["zenity", "--file-selection", f"--title=Send a file to {name}"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        give({"t": "file", "path": r.stdout.rstrip("\n")})


def main(name, watch=False):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk, Pango
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
    except (ImportError, ValueError):
        GtkLayerShell = None

    css = Gtk.CssProvider()
    css.load_from_data(b"""
        window.rhbar { background: #B8200F; }
        .rhbar label { color: #FFFFFF; font: 600 13px "IBM Plex Sans", sans-serif; }
        .rhbar .dot { color: #FFD6CE; }
        .rhbar button { background: #FFFFFF; color: #B8200F; border: none; border-radius: 3px;
                        font: 700 12px "IBM Plex Sans", sans-serif; padding: 3px 16px; min-height: 0; }
        .rhbar button label { color: inherit; }        /* or Stop is white on white */
        .rhbar button:hover { background: #FFD6CE; }
        .rhbar button.quiet { background: transparent; color: #FFFFFF; box-shadow: inset 0 0 0 1px #FFFFFF; }
        .rhbar button.quiet:hover { background: #8E1609; }
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    start = time.monotonic()
    labels, extras, said = [], [], []
    last = {"msg": ""}

    def bar(monitor=None):
        win = Gtk.Window(title="Remote Help")
        win.get_style_context().add_class("rhbar")
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box = Gtk.Box(spacing=12, margin_start=14, margin_end=8, margin_top=4, margin_bottom=4)
        dot = Gtk.Label(label="●")
        dot.get_style_context().add_class("dot")
        text = Gtk.Label(label=f"{name} can see this screen (only watching)" if watch else f"{name} is connected to this PC and can use it")
        clock = Gtk.Label(label="00:00")
        labels.append(clock)
        stop = Gtk.Button(label="Stop")
        stop.set_tooltip_text("Disconnect them now")
        stop.connect("clicked", lambda *_: Gtk.main_quit())
        for w in (dot, text, clock):
            box.pack_start(w, False, False, 0)
        box.pack_end(stop, False, False, 0)
        for what, label, tip, do in (("file", "Send a file", "Pick a file to send to them", lambda: ask_file(name)),
                                     ("msg", "Message", "Write to them", lambda: ask_text(name, last["msg"]))):
            b = Gtk.Button(label=label)
            b.get_style_context().add_class("quiet")
            b.set_tooltip_text(tip)
            b.set_no_show_all(True)           # shown once we know their version can do it
            b.connect("clicked", lambda _b, do=do: threading.Thread(target=do, daemon=True).start())
            box.pack_end(b, False, False, 0)
            extras.append((what, b))
        line = Gtk.Label(wrap=True, max_width_chars=70, xalign=0, margin_start=14, margin_end=14, margin_bottom=6)
        line.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        line.set_no_show_all(True)
        said.append(line)
        both.pack_start(box, False, False, 0)
        both.pack_start(line, False, False, 0)
        win.add(both)
        if GtkLayerShell and GtkLayerShell.is_supported():
            GtkLayerShell.init_for_window(win)
            GtkLayerShell.set_namespace(win, "dantevera-remote-help")
            GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.TOP, True)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.TOP, 6)
            GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
            if monitor is not None:
                GtkLayerShell.set_monitor(win, monitor)
        else:
            win.set_keep_above(True)
            win.connect("delete-event", lambda *_: Gtk.main_quit())
        win.show_all()
        return win

    display = Gdk.Display.get_default()
    n = display.get_n_monitors() if display else 0
    if GtkLayerShell and n > 1:
        for i in range(n):
            bar(display.get_monitor(i))
    else:
        bar()

    def tick():
        s = int(time.monotonic() - start)
        for lab in labels:
            lab.set_text(f"{s // 60:02d}:{s % 60:02d}")
        return True
    GLib.timeout_add_seconds(1, tick)
    hide = {"id": 0}

    def say(text, secs):
        """One line under the bar for a while."""
        for line in said:
            line.set_text(text)
            line.show()
        if hide["id"]:
            GLib.source_remove(hide["id"])

        def away():
            hide["id"] = 0
            for line in said:
                line.hide()
                line.get_toplevel().resize(1, 1)
            return False
        hide["id"] = GLib.timeout_add_seconds(secs, away)

    def on_news(ev):
        if ev.get("kind") == "can":
            for what, b in extras:
                b.set_visible(what in ev.get("can", []))
        elif ev.get("kind") == "msg":
            last["msg"] = ev.get("text", "")[:300]
            say(f"{name}: {ev.get('text', '')[:300]}", 60)
        else:
            text = news(ev)
            if text:
                say(text, 12)
        return False

    def listen():
        for ln in sys.stdin:
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            if isinstance(ev, dict):
                GLib.idle_add(on_news, ev)
    if sys.stdin and not sys.stdin.isatty():
        threading.Thread(target=listen, daemon=True).start()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "Someone"))
