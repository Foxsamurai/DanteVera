# Update 35: taskbar size (Small / Normal / Large) in Settings → Taskbar & Start.
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
dantevera-desk apply >/dev/null 2>&1 || true
(dantevera-bar --reload >/dev/null 2>&1 &)
