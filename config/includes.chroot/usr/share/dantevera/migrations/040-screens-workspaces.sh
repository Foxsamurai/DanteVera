# Update 40: every screen has its own workspaces 1–5, and the monitor arrangement is kept after restarting.
dv_refresh .config/waybar/config.jsonc
dantevera-desk apply >/dev/null 2>&1 || true
pkill -SIGUSR2 -x waybar 2>/dev/null || true
