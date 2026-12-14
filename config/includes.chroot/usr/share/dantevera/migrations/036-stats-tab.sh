# Update 36: the computer stats can fold into a STATS tab (Settings → Taskbar & Start → Computer stats).
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
dantevera-desk apply >/dev/null 2>&1 || true
pkill -SIGUSR2 -x waybar 2>/dev/null || true
