#!/usr/bin/env bash
# The linux-surface key only counts for linux-surface's own source. With real apt and two pretend sources signed
# with the same key: before the fix apt accepts both, after it only the Surface one. Changes nothing on this PC.
set -euo pipefail
FIX="$(cd "$(dirname "$0")/.." && pwd)/config/includes.chroot/usr/lib/dantevera/surface-key-fix"
SETUP="$(dirname "$FIX")/dvapps/setup.py"
T=$(mktemp -d); export GNUPGHOME="$T/gnupg"
trap 'gpgconf --kill all 2>/dev/null || true; rm -rf "$T"' EXIT
fail() { echo "Surface key: $1"; exit 1; }
mkdir -m 700 "$GNUPGHOME"
gpg -q --batch --passphrase '' --quick-gen-key "Pretend Surface <s@example.invalid>" rsa3072 sign never 2>/dev/null
A="$T/etc/apt"; K=/usr/share/keyrings/linux-surface.gpg
mkdir -p "$A"/{trusted.gpg.d,sources.list.d,preferences.d,apt.conf.d} "$T"/{surface,other,cache/archives/partial}
gpg -q --export > "$A/trusted.gpg.d/linux-surface.gpg"
for r in surface other; do
    : > "$T/$r/Packages"
    printf 'Date: %s\nSHA256:\n %s 0 Packages\n' "$(LC_ALL=C date -u '+%a, %d %b %Y %H:%M:%S UTC')" "$(sha256sum < "$T/$r/Packages" | cut -d' ' -f1)" > "$T/$r/Release"
    gpg -q --batch --clearsign -o "$T/$r/InRelease" "$T/$r/Release"
done
: > "$T/status"
LINE="deb [arch=amd64] https://pkg.surfacelinux.com/debian release main"
echo "$LINE" > "$A/sources.list.d/linux-surface.list"
accepts() { # accepts surface|other: does apt take this source? (its address and key path point into the temp folder)
    local opt="" out
    [[ $1 == surface ]] && grep -q "signed-by=$K" "$A/sources.list.d/linux-surface.list" && opt=" signed-by=$T$K"
    echo "deb [arch=amd64$opt] file:$T/$1 ./" > "$T/one.list"
    rm -rf "$T/state"; mkdir -p "$T/state/lists/partial"
    out=$(LC_ALL=C apt-get -o Dir::Etc="$A" -o Dir::Etc::sourcelist="$T/one.list" -o Dir::Etc::sourceparts=/dev/null \
        -o Dir::Etc::trusted=/dev/null -o Dir::Etc::trustedparts="$A/trusted.gpg.d" -o Dir::State="$T/state" \
        -o Dir::State::status="$T/status" -o Dir::Cache="$T/cache" -o APT::Architecture=amd64 \
        -o APT::Sandbox::User="$(id -un)" update 2>&1) || true
    [[ "$out" != *NO_PUBKEY* && "$out" != *"not signed"* && "$out" != *"GPG error"* ]]
}
accepts surface || fail "the test's own source doesn't work"
accepts other || fail "expected the old setup to trust every source (is this test still right?)"
sh "$FIX" "$T"
[[ ! -e "$A/trusted.gpg.d/linux-surface.gpg" ]] || fail "the key is still trusted for everything"
[[ "$(stat -c %a "$T$K")" == 644 ]] || fail "apt can't read the moved key"
accepts surface || fail "Surface updates stopped working"
if accepts other; then fail "another source is still accepted with the Surface key"; fi
before=$(cat "$A/sources.list.d/linux-surface.list"); sh "$FIX" "$T"
[[ "$before" == "$(cat "$A/sources.list.d/linux-surface.list")" ]] || fail "running it again changed something"
grep -qF "$before" "$SETUP" || fail "Setup writes a different source line than the fix"
if grep -q "trusted.gpg.d" "$SETUP"; then fail "Setup still puts a key in trusted.gpg.d"; fi
cp "$T$K" "$A/trusted.gpg.d/linux-surface.gpg"      # a hand-written source without signed-by keeps working
echo "deb https://pkg.surfacelinux.com/debian release main" > "$A/sources.list.d/mine.list"
sh "$FIX" "$T"; [[ -s "$A/trusted.gpg.d/linux-surface.gpg" ]] || fail "broke a hand-written source"
E="$T/empty"; mkdir -p "$E"; sh "$FIX" "$E"; [[ -z "$(ls -A "$E")" ]] || fail "touched a PC without the Surface kernel"
echo "Surface key: ok"
