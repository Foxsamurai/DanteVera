# Update 22: a tidy desktop. Only Firefox and the Trash stay there; DanteVera's other shortcuts
# (Files, Terminal, Vera, Glove Studio, Flash Station, Games, Setup) are in Start and the taskbar.
# Only DanteVera's own unchanged shortcuts are removed; your files and shortcuts stay.
desk="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
for f in files flash-station games glove-studio setup terminal vera; do
    p="$desk/$f.desktop"
    [ -f "$p" ] || continue
    [ "$(wc -c < "$p")" -lt 400 ] || continue
    grep -q '^Exec=\(thunar\|dantevera-\)' "$p" || continue
    rm -f "$p"
done
cfg="${XDG_CONFIG_HOME:-$HOME/.config}/pcmanfm-qt/dantevera/settings.conf"
[ -f "$cfg" ] && sed -i 's/^DesktopShortcuts=.*/DesktopShortcuts=Trash/' "$cfg"
# Restart the desktop icons so the changes show (positions are saved first).
if pgrep -u "$(id -u)" -f "pcmanfm-qt.*--desktop" >/dev/null; then
    dantevera-desktop save >/dev/null 2>&1 || true
    (setsid dantevera-desktop start >/dev/null 2>&1 &)
fi
