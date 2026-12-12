# Update 11: Task Manager (Ctrl + Shift + Esc) and your startup apps (~/.config/autostart) start at sign-in.
dv_refresh .config/hypr/hyprland.conf
f="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprland.conf"
if [ -f "$f" ] && ! grep -q "dantevera-taskman" "$f"; then
    printf '\n# Task Manager (added by a DanteVera update)\nbind = CTRL SHIFT, Escape, exec, dantevera-taskman\nexec-once = dantevera-autostart\n' >> "$f"
fi
