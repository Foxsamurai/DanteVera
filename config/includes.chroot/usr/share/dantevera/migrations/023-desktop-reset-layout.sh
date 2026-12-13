# Update 23: a bad column measurement in update 22 squeezed the desktop icons toward the middle.
# Fixed; this puts the icons back in tidy columns from the top left (the old layout is kept in
# ~/.cache/dantevera/desktop-layout-backup, just in case).
cfg="${XDG_CONFIG_HOME:-$HOME/.config}/pcmanfm-qt/dantevera"
bak="${XDG_CACHE_HOME:-$HOME/.cache}/dantevera/desktop-layout-backup"
running=0
pgrep -u "$(id -u)" -f "pcmanfm-qt.*--desktop" >/dev/null && running=1
[ "$running" = 1 ] && { dantevera-desktop save >/dev/null 2>&1 || true; }
mkdir -p "$bak"
for f in "$cfg"/desktop-items-*.conf; do
    [ -f "$f" ] && mv "$f" "$bak/" 2>/dev/null || true
done
rm -f "${XDG_CACHE_HOME:-$HOME/.cache}/dantevera/desktop-column"
[ "$running" = 1 ] && (setsid dantevera-desktop start >/dev/null 2>&1 &)
exit 0
