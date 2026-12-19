# Update 42: the old "Remote desktop" (anyone on your Tailscale could see and use this PC, with no
# password and no question) is replaced by Remote Help, which always asks you first. Stop an old one
# that is still running. Remote Help's own wayvnc (on a private socket) is left alone.
stopped=0
for pid in $(pgrep -u "$(id -u)" -x wayvnc || true); do
    if ! tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q -- --unix-socket; then
        kill "$pid" 2>/dev/null || true
        stopped=1
    fi
done
if [ "$stopped" = 1 ]; then
    notify-send -a DanteVera -i dantevera "Remote desktop turned off" \
        "It let anyone on your Tailscale in without asking. Use Remote Help instead: it asks you first." 2>/dev/null || true
fi
true
