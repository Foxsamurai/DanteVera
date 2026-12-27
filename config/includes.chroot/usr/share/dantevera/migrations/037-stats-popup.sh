# Update 37: STATS pops up a panel (CPU, busiest programs, memory, disk, temperatures, graphics card, network…).
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
dantevera-desk apply >/dev/null 2>&1 || true
(dantevera-bar --reload >/dev/null 2>&1 &)
