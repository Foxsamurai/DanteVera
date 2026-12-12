# Update 17: Add to desktop (right-click an app in Start), maximized and snapped windows keep their
# title bar below the taskbar, and new windows (like a rename box) get the keyboard right away.
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true
(setsid dantevera-wm daemon >/dev/null 2>&1 &)
pkill -u "$(id -u)" -f "dantevera-start --hidden" 2>/dev/null || true
(setsid dantevera-start --hidden >/dev/null 2>&1 &)
