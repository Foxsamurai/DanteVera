# Update 44: a message when an update needs you to sign out and back in, and a reminder when your files have no backup.
dantevera-desk apply >/dev/null 2>&1 || true
(setsid dantevera-reminders >/dev/null 2>&1 &)
