# Update 46: lock with dantevera-lock, which starts the lock screen again if it crashes. The date no longer covers
# your tile on small screens.
dv_refresh .config/hypr/hyprlock.conf
f="$HOME/.config/hypr/hyprland.conf"
[ -f "$f" ] && sed -i --follow-symlinks 's/^\(bind = \$mod\( CTRL\)\{0,1\}, L, exec, \)hyprlock[[:space:]]*$/\1dantevera-lock/' "$f"
f="$HOME/.config/hypr/hypridle.conf"
if [ -f "$f" ] && grep -q 'lock_cmd = pidof hyprlock || hyprlock' "$f"; then
    sed -i --follow-symlinks 's/lock_cmd = pidof hyprlock || hyprlock[[:space:]]*$/lock_cmd = dantevera-lock/' "$f"
    # Read it now; if "Stay awake" is on, hypridle isn't running and stays off
    if pkill -u "$(id -u)" -x hypridle; then (setsid hypridle >/dev/null 2>&1 &); fi
fi
