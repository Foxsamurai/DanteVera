# Update 26: make sure the password box (polkit agent) runs, so updates never fall back to a terminal.
dantevera-desk apply >/dev/null 2>&1 || true
dantevera-polkit >/dev/null 2>&1 || true
