# Update 6: Wi-Fi list in quick settings, Settings in Start search, file backups,
# and a sign-in notification on hotel/café Wi-Fi.
dv_refresh .config/hypr/hyprland.conf
pgrep -u "$(id -u)" -f "dantevera-portal" >/dev/null || (setsid dantevera-portal >/dev/null 2>&1 &)
# Quick settings and Start reload their pages next time they're opened
pkill -u "$(id -u)" -f "dantevera-panel --hidden" 2>/dev/null || true; (setsid dantevera-panel --hidden >/dev/null 2>&1 &)
pkill -u "$(id -u)" -f "dantevera-start --hidden" 2>/dev/null || true; (setsid dantevera-start --hidden >/dev/null 2>&1 &)
