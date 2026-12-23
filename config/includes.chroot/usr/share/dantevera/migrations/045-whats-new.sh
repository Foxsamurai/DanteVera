# Update 45: "What's new" after updates. On a PC that was already in use, the notes up to update 27 aren't news.
# (On a new PC nothing is: dantevera-whatsnew then starts counting by itself.)
state="${XDG_STATE_HOME:-$HOME/.local/state}/dantevera"
born=$(stat -c %W "$state/migrations-done" 2>/dev/null || echo 0)
if [[ ! -e "$state/whatsnew-seen" ]] && (( born > 0 && $(date +%s) - born > 3600 )); then
    echo 27 > "$state/whatsnew-seen"
fi
