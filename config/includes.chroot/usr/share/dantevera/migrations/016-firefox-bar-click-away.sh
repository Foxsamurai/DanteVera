# Update 16: Firefox uses DanteVera's title bar (restart Firefox to see it), and clicking anywhere
# else closes the Start menu and quick settings.
dantevera-desk apply >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "dantevera-start --hidden" 2>/dev/null || true
pkill -u "$(id -u)" -f "dantevera-panel --hidden" 2>/dev/null || true
(setsid dantevera-start --hidden >/dev/null 2>&1 &)
(setsid dantevera-panel --hidden >/dev/null 2>&1 &)
