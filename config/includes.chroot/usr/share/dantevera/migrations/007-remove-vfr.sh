# Hyprland 0.55 removed misc:vfr (it now always saves power this way), which showed a red config error.
# An unedited hyprland.conf gets the new default; an edited one just loses that one line.
dv_refresh .config/hypr/hyprland.conf
f="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprland.conf"
[ -f "$f" ] && sed -i '/^[[:space:]]*vfr[[:space:]]*=/d' "$f"
hyprctl reload >/dev/null 2>&1 || true
