# Update 4: quick settings panel, power screen, volume/brightness pop-ups, the Store,
# matching colors in other apps, the new lock screen with PIN support, and the step-by-step welcome.
[ -f "$HOME/.config/hypr/desktop.conf" ] || dv_refresh .config/hypr/desktop.conf   # written by dantevera-desk; only create it if missing
dantevera-desk apply >/dev/null 2>&1 || true
dv_refresh .config/hypr/hyprland.conf
dv_refresh .config/hypr/hyprlock.conf
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
dv_refresh .config/swaync/config.json
dv_refresh .config/swaync/style.css
# Matching colors for GTK apps: rendered in your accent color (only if you have no gtk.css of your own)
dantevera-theme "$(cat "${XDG_CONFIG_HOME:-$HOME/.config}/dantevera/theme" 2>/dev/null || echo signal-red)" --no-reload >/dev/null 2>&1 || true
pgrep -u "$(id -u)" -f "dantevera-panel --hidden" >/dev/null || (setsid dantevera-panel --hidden >/dev/null 2>&1 &)
pkill -SIGUSR2 -x waybar 2>/dev/null || true
swaync-client -R >/dev/null 2>&1 || true
