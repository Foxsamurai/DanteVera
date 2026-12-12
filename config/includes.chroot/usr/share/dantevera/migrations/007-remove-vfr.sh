# Hyprland 0.55 removed misc:vfr (it now always saves power this way), which showed a red config error.
# Remove just that line, even from a hyprland.conf you've edited.
f="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprland.conf"
[ -f "$f" ] && sed -i '/^[[:space:]]*vfr[[:space:]]*=/d' "$f"
dv_refresh .config/hypr/hyprland.conf
hyprctl reload >/dev/null 2>&1 || true
