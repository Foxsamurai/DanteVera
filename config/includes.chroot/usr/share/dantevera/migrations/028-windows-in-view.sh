# Update 28: windows that open partly off the screen slide fully into view.
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true
(setsid dantevera-wm daemon >/dev/null 2>&1 &)
