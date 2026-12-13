# Update 32: turning the screen keeps a separate icon layout for landscape and portrait.
if pkill -u "$(id -u)" -f "dantevera-rotate" 2>/dev/null; then
    (setsid dantevera-rotate >/dev/null 2>&1 &)
fi
