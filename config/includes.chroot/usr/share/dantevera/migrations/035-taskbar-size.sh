# Update 35: taskbar size (Small / Normal / Large) in Settings → Taskbar & Start.
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
dantevera-desk apply >/dev/null 2>&1 || true
pkill -SIGUSR2 -x waybar 2>/dev/null || true
