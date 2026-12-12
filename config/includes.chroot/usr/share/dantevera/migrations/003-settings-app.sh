# Update 3: the Settings app (Super + I), like Windows Settings.
# Super + I and the quick settings panel now open Settings; the input, cursor and text-size
# settings it adds are written into desktop.conf.
dv_refresh .config/hypr/hyprland.conf
dv_refresh .config/swaync/config.json
dantevera-desk apply >/dev/null 2>&1 || true
swaync-client -R >/dev/null 2>&1 || true
