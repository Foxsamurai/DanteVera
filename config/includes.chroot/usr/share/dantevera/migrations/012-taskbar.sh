# Update 12: Windows-style taskbar: open apps as icons, pinned apps show a bar when open and switch
# to the open window instead of starting another one.
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
dantevera-desk apply >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true
(setsid dantevera-wm daemon >/dev/null 2>&1 &)
pkill -SIGUSR2 -x waybar 2>/dev/null || true
