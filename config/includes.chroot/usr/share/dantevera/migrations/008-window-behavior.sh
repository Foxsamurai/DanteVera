# Update 8: Windows-like window behavior in floating mode: click to focus, the clicked window comes
# to the front, every window floats, minimize/maximize/close buttons on GTK apps, and clicking an
# open app on the taskbar minimizes or brings it back.
[ -f "$HOME/.config/hypr/desktop.conf" ] || dv_refresh .config/hypr/desktop.conf   # dantevera-desk apply below rewrites it
dv_refresh .config/gtk-3.0/settings.ini
dv_refresh .config/gtk-4.0/settings.ini
dv_refresh .config/waybar/config.jsonc
for f in "${XDG_CONFIG_HOME:-$HOME/.config}"/gtk-[34].0/settings.ini; do
    [ -f "$f" ] && ! grep -q gtk-decoration-layout "$f" && echo "gtk-decoration-layout=icon:minimize,maximize,close" >> "$f"
done
dantevera-desk apply >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "dantevera-wm daemon" 2>/dev/null || true; (setsid dantevera-wm daemon >/dev/null 2>&1 &)
pkill -SIGUSR2 -x waybar 2>/dev/null || true
