# Update 13: snap layouts (Super + Z) and Windows' Super + arrow quarters.
dv_refresh .config/hypr/hyprland.conf
f="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprland.conf"
if [ -f "$f" ] && ! grep -q "dantevera-snap" "$f"; then
    printf '\n# Snap layouts (added by a DanteVera update)\nbind = SUPER, Z, exec, dantevera-snap\n' >> "$f"
fi
dantevera-desk apply >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true
(setsid dantevera-wm daemon >/dev/null 2>&1 &)
