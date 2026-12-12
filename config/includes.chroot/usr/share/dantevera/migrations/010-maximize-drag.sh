# Update 10: Alt + drag moves windows (Super + drag still works too). Maximize is handled by
# dantevera-wm the Windows way, so it's restarted here.
dv_refresh .config/hypr/hyprland.conf
f="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprland.conf"
if [ -f "$f" ] && ! grep -q "ALT, mouse:272" "$f"; then
    printf '\n# Alt + drag moves a window (added by a DanteVera update)\nbindm = ALT, mouse:272, movewindow\nbindm = ALT, mouse:273, resizewindow\n' >> "$f"
fi
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true
(setsid dantevera-wm daemon >/dev/null 2>&1 &)
