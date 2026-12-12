# Update 14: tablet features: auto-rotate (with Rotation lock in quick settings) and an on-screen
# keyboard (Keyboard in quick settings) on touch screens.
dv_refresh .config/hypr/hyprland.conf
f="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprland.conf"
if [ -f "$f" ] && ! grep -q "dantevera-rotate" "$f"; then
    printf '\n# Tablet features (added by a DanteVera update)\nexec-once = dantevera-osk start\nexec-once = dantevera-rotate\n' >> "$f"
fi
pgrep -u "$(id -u)" -f "bin/dantevera-rotate" >/dev/null || (setsid dantevera-rotate >/dev/null 2>&1 &)
dantevera-osk start >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "dantevera-panel --hidden" 2>/dev/null || true
(setsid dantevera-panel --hidden >/dev/null 2>&1 &)
