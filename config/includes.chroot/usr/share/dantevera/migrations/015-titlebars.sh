# Update 15: title bars made by DanteVera (package dantevera-hyprbars, rebuilt automatically for each
# Hyprland version). Title bars were never chosen on purpose if they're off and were never built, so
# let them follow "on when installed".
f="${XDG_CONFIG_HOME:-$HOME/.config}/dantevera/desktop.json"
if [ -f "$f" ] && command -v python3 >/dev/null; then
    python3 - "$f" <<'PY' || true
import json, sys
p = sys.argv[1]
d = json.load(open(p))
if d.get("titlebars") is False:
    d["titlebars"] = "auto"
    open(p, "w").write(json.dumps(d, indent=2) + "\n")
PY
fi
dantevera-desk apply >/dev/null 2>&1 || true
