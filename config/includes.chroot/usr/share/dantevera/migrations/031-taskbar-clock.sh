# Update 31: the taskbar clock no longer comes up blank.
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
pkill -SIGUSR2 -x waybar 2>/dev/null || true
