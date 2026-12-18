# Update 41: DanteVera's own desktop icons (icons on every screen, F2 rename, type to find), in place
# of the classic desktop. Every icon stays where it was: the classic desktop's positions are copied.
# Going back: Settings → Personalization → Windows → Desktop style → Classic.
command -v dantevera-icons >/dev/null || return 0
was=0
pgrep -u "$(id -u)" -f "pcmanfm-qt.*--desktop" >/dev/null && was=1
# The classic desktop writes where its icons are as it closes; then they're copied over (only if
# nothing was moved on the new desktop yet).
if [ "$was" = 1 ]; then dantevera-desktop save >/dev/null 2>&1 || true; fi
dantevera-icons --import >/dev/null 2>&1 || true
if [ "$was" = 1 ] && [ -n "${WAYLAND_DISPLAY:-}" ]; then (setsid dantevera-desktop start >/dev/null 2>&1 &); fi
true
