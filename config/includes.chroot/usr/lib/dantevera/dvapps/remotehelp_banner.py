"""The red bar at the top of the friend's screen while someone is connected through Remote Help:
"● NAME is connected to this PC · 03:12 · Stop". Clicking Stop (or closing it) ends the session.

A GTK 3 layer-shell surface on every screen, above windows (OVERLAY), with keyboard
interactivity NONE so it never takes the keyboard from the friend's apps. Without gtk-layer-shell
it's a small normal window."""
import sys
import time


def main(name):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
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
        .rhbar button:hover { background: #FFD6CE; }
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    start = time.monotonic()
    labels = []

    def bar(monitor=None):
        win = Gtk.Window(title="Remote Help")
        win.get_style_context().add_class("rhbar")
        box = Gtk.Box(spacing=12, margin_start=14, margin_end=8, margin_top=4, margin_bottom=4)
        dot = Gtk.Label(label="●")
        dot.get_style_context().add_class("dot")
        text = Gtk.Label(label=f"{name} is connected to this PC and can use it")
        clock = Gtk.Label(label="00:00")
        labels.append(clock)
        stop = Gtk.Button(label="Stop")
        stop.set_tooltip_text("Disconnect them now")
        stop.connect("clicked", lambda *_: Gtk.main_quit())
        for w in (dot, text, clock):
            box.pack_start(w, False, False, 0)
        box.pack_end(stop, False, False, 0)
        win.add(box)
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
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "Someone"))
