# Update 2: Windows-style desktop and automatic display size.
# Start menu, floating windows with snapping and minimize, pinned taskbar apps, and the
# display scaled to suit the screen. The files the new configs include are created first,
# so nothing is ever missing while Hyprland and Waybar reload.
dv_refresh .config/hypr/display.conf
dv_refresh .config/hypr/desktop.conf
dv_refresh .config/waybar/layout.jsonc
dantevera-desk apply >/dev/null 2>&1 || true
dv_refresh .config/hypr/hyprland.conf
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
# Things that start at login, started now for this session
pgrep -u "$(id -u)" -f "dantevera-wm daemon" >/dev/null || (setsid dantevera-wm daemon >/dev/null 2>&1 &)
pgrep -u "$(id -u)" -f "dantevera-start --hidden" >/dev/null || (setsid dantevera-start --hidden >/dev/null 2>&1 &)
pkill -SIGUSR2 -x waybar 2>/dev/null || true
