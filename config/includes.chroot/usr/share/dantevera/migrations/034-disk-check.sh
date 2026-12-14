# Update 34: a warning when the disk is nearly full (with a Clean up button); Restart waits for updates and says so.
dantevera-desk apply >/dev/null 2>&1 || true
(setsid dantevera-disk-check >/dev/null 2>&1 &)
