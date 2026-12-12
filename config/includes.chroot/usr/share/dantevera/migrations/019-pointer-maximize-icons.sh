# Update 19: the pointer no longer jumps into new windows, a maximized window always takes typing,
# and desktop icons can go closer to the right edge.
dantevera-desk apply >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true
(setsid dantevera-wm daemon >/dev/null 2>&1 &)
