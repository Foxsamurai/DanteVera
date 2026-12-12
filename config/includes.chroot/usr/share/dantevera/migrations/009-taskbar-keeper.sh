# Update 9: the taskbar is started by dantevera-bar, which brings it back if it closes and shows a
# simple taskbar if your bar settings can't load. Also catches up anyone whose earlier update stopped
# halfway (their pinned apps, quick settings and Start get restarted here).
dv_refresh .config/hypr/hyprland.conf
f="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprland.conf"
[ -f "$f" ] && sed -i 's/^exec-once = waybar$/exec-once = dantevera-bar/' "$f"
for g in .config/hypr/display.conf .config/hypr/desktop.conf .config/waybar/layout.jsonc; do [ -f "$HOME/$g" ] || dv_refresh "$g"; done
dantevera-desk apply >/dev/null 2>&1 || true
pkill -u "$(id -u)" -x waybar 2>/dev/null || true
pgrep -u "$(id -u)" -f "bin/dantevera-bar" >/dev/null || (setsid dantevera-bar >/dev/null 2>&1 &)
for p in "dantevera-wm daemon" "dantevera-start --hidden" "dantevera-panel --hidden" "dantevera-portal"; do
    pgrep -u "$(id -u)" -f "$p" >/dev/null || (setsid $p >/dev/null 2>&1 &)
done
