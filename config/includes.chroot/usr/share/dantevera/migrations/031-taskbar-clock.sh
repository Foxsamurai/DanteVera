# Update 31: the taskbar clock no longer comes up blank.
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
(dantevera-bar --reload >/dev/null 2>&1 &)
