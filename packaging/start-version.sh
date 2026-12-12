#!/usr/bin/env bash
# Start a new DanteVera version line. Updates are numbered MAJOR.MINOR.N, where N counts up with
# every published update (fixes and polish). The rule DanteVera follows:
#   1.0.N → 1.0.N+1   fixes and small polish (automatic, nothing to do)
#   1.0   → 1.1       a batch of new features on the same foundation
#   1     → 2         a new foundation (the move to the next Debian release, Debian 14 "forky")
# Usage: packaging/start-version.sh 1.1      (then commit; the next update is 1.1.1)
set -euo pipefail
new="${1:-}"
[[ "$new" =~ ^[0-9]+\.[0-9]+$ ]] || { sed -n '2,7p' "$0"; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
old="$(cat "$here/VERSION")"
if [[ "$(printf '%s\n%s\n' "$old" "$new" | sort -V | tail -1)" != "$new" || "$old" == "$new" ]]; then
    echo "The new version must be higher than $old."; exit 1
fi
# The publisher numbers updates from GitHub's run counter; subtract the runs so far so the new
# line starts at .1 with the next published update.
runs=$(gh run list -R "$(git -C "$here" remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')" \
       -w publish.yml -L 1 --json number -q '.[0].number')
[[ "$runs" =~ ^[0-9]+$ ]] || { echo "Couldn't read the publish run count from GitHub."; exit 1; }
echo "$new" > "$here/VERSION"
echo "-$runs" > "$here/BUILD"
echo "Next published update: $new.1  (was $old.x). Commit packaging/VERSION and packaging/BUILD."
