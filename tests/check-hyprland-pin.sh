#!/usr/bin/env bash
# The Hyprland block really works: with 0.55.2 installed and a newer Hyprland offered, apt keeps 0.55 but
# takes a 0.55.x fix. Uses a pretend package source; changes nothing on this computer (no root needed).
set -euo pipefail
PREF="$(cd "$(dirname "$0")/.." && pwd)/config/includes.chroot/etc/apt/preferences.d/10dantevera-hyprland"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T"/{repo,etc/preferences.d,etc/apt.conf.d,state/lists/partial,cache/archives/partial}
sed 's/\r$//' "$PREF" > "$T/etc/preferences.d/10dantevera-hyprland"
entry() { printf 'Package: hyprland\nVersion: %s\nArchitecture: amd64\nMaintainer: test\nFilename: ./h_%s.deb\nSize: 1\nSHA256: %064d\nDescription: test\n\n' "$1" "$2" 0; }
printf 'Package: hyprland\nStatus: install ok installed\nVersion: 0.55.2+ds-1~bpo13+1\nArchitecture: amd64\nMaintainer: test\nDescription: test\n\n' > "$T/status"
echo "deb [trusted=yes arch=amd64] file:$T/repo ./" > "$T/etc/sources.list"
candidate() {
    local o=(-o Dir::Etc="$T/etc" -o Dir::Etc::sourcelist="$T/etc/sources.list" -o Dir::Etc::sourceparts=/dev/null
             -o Dir::Etc::preferencesparts="$T/etc/preferences.d" -o Dir::State="$T/state" -o Dir::State::status="$T/status"
             -o Dir::Cache="$T/cache" -o APT::Architecture=amd64 -o APT::Sandbox::User="$(id -un)")
    apt-get "${o[@]}" update -qq >/dev/null 2>&1
    LC_ALL=C apt-cache "${o[@]}" policy hyprland | awk '/Candidate:/ {print $2}'
}
expect() { [[ "$1" == "$2" ]] || { echo "Hyprland block: apt chose '$1', expected '$2'"; exit 1; }; }
entry "0.57.2+ds-1~bpo13+1" new > "$T/repo/Packages"
expect "$(candidate)" "0.55.2+ds-1~bpo13+1"
{ entry "0.57.2+ds-1~bpo13+1" new; entry "0.55.3+ds-1~bpo13+1" fix; } > "$T/repo/Packages"
expect "$(candidate)" "0.55.3+ds-1~bpo13+1"
rm "$T/etc/preferences.d/10dantevera-hyprland"      # and without the block, apt would take the new one
expect "$(candidate)" "0.57.2+ds-1~bpo13+1"
echo "Hyprland block: ok"
