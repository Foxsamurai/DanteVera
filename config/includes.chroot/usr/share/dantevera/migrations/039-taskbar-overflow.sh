# Update 39: when more apps are open than fit, the taskbar puts the rest in a "+N" menu (the clock stays visible).
dv_refresh .config/waybar/style.css
dantevera-desk apply >/dev/null 2>&1 || true
(dantevera-bar --reload >/dev/null 2>&1 &)
