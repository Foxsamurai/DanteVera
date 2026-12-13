# Update 27: a newly opened window always gets the keyboard, even when the desktop icons had it.
dantevera-desk apply >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true
(setsid dantevera-wm daemon >/dev/null 2>&1 &)
