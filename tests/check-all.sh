#!/usr/bin/env bash
# Every check DanteVera must pass before an update is published (publish.yml runs this first; a failure
# stops the update, so no PC gets it). Needs Linux with python3, node, shellcheck, apt and ruff.
# Usage: tests/check-all.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
ROOT=$PWD
C=config/includes.chroot
OUT=$(mktemp -d); trap 'rm -rf "$OUT"' EXIT
check() { # check NAME COMMAND...
    local name="$1" out; shift
    if out=$("$@" 2>&1); then echo "ok    $name (${SECONDS}s)"
    else touch "$OUT/failed.$BASHPID"; echo "FAIL  $name"$'\n'"$(printf '%s\n' "$out" | tail -40 | sed 's/^/      /')"
        # shown on the run's page (and in the REST API) without signing in
        [[ -z "${GITHUB_ACTIONS:-}" ]] || echo "::error title=$name::$(printf '%s\n' "$out" | tail -15 | sed 's/%/%25/g' | sed ':a;N;$!ba;s/\n/%0A/g')"
    fi
}
first_line() { local l; l=$(head -c 80 "$1" | tr -d '\0'); printf '%s' "${l%%$'\n'*}"; }
is_script() { [[ "$(first_line "$1")" =~ ^'#!'\ ?(/usr)?/bin/(env\ )?(ba)?sh ]]; }

python_lint() { ruff check --no-cache --select E9,F "$C/usr/lib/dantevera" tests remotehelp-windows; }
python_bins() {   # the commands without a .py ending
    local f; for f in "$C"/usr/bin/*; do
        [[ "$(first_line "$f")" == *python* ]] || continue
        python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' "$f" || return 1
    done
}
js() { local f bad=0; while IFS= read -r f; do node --check "$f" || bad=1; done < <(find "$C/usr/lib/dantevera/apps" -name '*.js'); return $bad; }
shell() {
    local f bad=0
    while IFS= read -r f; do
        is_script "$f" || continue
        shellcheck -S warning "$f" || bad=1
    done < <(find "$C/usr/bin" "$C/usr/lib/dantevera" "$C/etc" packaging tests -type f ! -name '*.py' ! -name '*.png')
    shellcheck -S warning -s bash "$C"/usr/share/dantevera/migrations/*.sh || bad=1
    for f in config/hooks/live/*.hook.chroot; do bash -n "$f" || bad=1; done
    return $bad
}
json() { local f bad=0; while IFS= read -r f; do python3 -m json.tool "$f" >/dev/null || { echo "$f"; bad=1; }; done < <(find "$C" -name '*.json'); return $bad; }
migrations() {   # all of them, in order, for a new user, with pretend desktop commands
    local h c m; h=$(mktemp -d); mkdir -p "$h/bin" "$h/home" "$h/run"
    for c in hyprctl pkill pgrep systemctl notify-send gsettings setsid swaync-client waybar xdg-mime gio \
             xdg-settings killall dconf flatpak gtk-launch "$C"/usr/bin/*; do
        printf '#!/bin/sh\nexit 0\n' > "$h/bin/$(basename "$c")"
    done
    chmod +x "$h"/bin/*
    cp -R "$C/etc/skel/." "$h/home/"
    for m in "$C"/usr/share/dantevera/migrations/*.sh; do
        env HOME="$h/home" XDG_RUNTIME_DIR="$h/run" PATH="$h/bin:$PATH" bash -c \
            'dv_refresh() { [[ -f "$0/$1" ]] || { echo "no such default: $1"; return 1; }; }; set -e; . "$1"' \
            "$ROOT/$C/etc/skel" "$ROOT/$m" || { echo "failed: $m"; rm -rf "$h"; return 1; }
    done
    rm -rf "$h"
}
# Checks don't depend on each other: all at the same time.
check "Python: lint" python_lint &
check "Python: commands" python_bins &
check "JavaScript" js &
check "Shell scripts" shell &
check "JSON files" json &
check "Settings migrations" migrations &
check "Hyprland update block" bash tests/check-hyprland-pin.sh &
check "Surface key" bash tests/check-surface-key.sh &
# The Bluetooth tests need python3-gi, which only the system's own python3 has.
py() { if [[ "$1" == *bluetooth* ]] && /usr/bin/python3 -c 'import gi' 2>/dev/null; then echo /usr/bin/python3; else echo python3; fi; }
for t in tests/test_*.py; do check "Tests: $(basename "$t" .py)" timeout 180 "$(py "$t")" -W ignore -m unittest "$t" & done
wait
if compgen -G "$OUT/failed.*" >/dev/null; then echo "Some checks failed"; exit 1; fi
echo "All checks passed"
