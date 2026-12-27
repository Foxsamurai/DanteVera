#!/usr/bin/env bash
# Build DanteVera's own packages from the kit:
#   dantevera                  everything DanteVera adds (apps, Vera, menu, look, configs, services)
#   dantevera-archive-keyring  the update source + its signing key (only after ./dv-repo init)
# Output: packaging/out/*.deb    Usage: packaging/build-debs.sh [BUILD_NUMBER]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
KIT="$(dirname "$HERE")"
SRC="$KIT/config/includes.chroot"
OUT="$HERE/out"
VER="$(cat "$HERE/VERSION").${1:-0}"
[[ "${1:-}" == 0~local ]] && VER="0~local"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
rm -rf "$OUT"; mkdir -p "$OUT"

# Paths that stay in the ISO only (live-session setup, or files another package owns).
EXCLUDE=(etc/skel usr/lib/live etc/default/zramswap)

# ---- dantevera ----
P="$WORK/dantevera"
mkdir -p "$P/DEBIAN"
(cd "$SRC" && find . -type f ! -path '*/__pycache__/*' -print0) | while IFS= read -r -d '' f; do
    rel="${f#./}"
    skip=0
    for e in "${EXCLUDE[@]}"; do [[ "$rel" == "$e" || "$rel" == "$e"/* ]] && skip=1; done
    (( skip )) && continue
    mkdir -p "$P/$(dirname "$rel")"
    cp -p "$SRC/$rel" "$P/$rel"
done
# Default user settings, used by migrations to update existing users safely.
mkdir -p "$P/usr/share/dantevera/skel"
cp -a "$SRC/etc/skel/." "$P/usr/share/dantevera/skel/"
# Remember the hash of every default settings file, so later updates can tell
# "never edited" from "edited by you" (see dantevera-migrate).
(cd "$P/usr/share/dantevera/skel" && find . -type f -print0) | while IFS= read -r -d '' f; do
    rel="${f#./}"
    h=$(sed 's/\r$//' "$P/usr/share/dantevera/skel/$rel" | sha256sum | cut -d' ' -f1)
    hist="$HERE/defaults-history/$rel.sha256"
    mkdir -p "$(dirname "$hist")"
    grep -qx "$h" "$hist" 2>/dev/null || echo "$h" >> "$hist"
done
# Also every earlier version of each default from the kit's git history (what older ISOs shipped).
if git -C "$KIT" rev-parse --git-dir >/dev/null 2>&1; then
    (cd "$P/usr/share/dantevera/skel" && find . -type f -print0) | while IFS= read -r -d '' f; do
        rel="${f#./}"
        hist="$HERE/defaults-history/$rel.sha256"
        git -C "$KIT" log --format=%H -- "config/includes.chroot/etc/skel/$rel" 2>/dev/null | while read -r c; do
            h=$(git -C "$KIT" show "$c:config/includes.chroot/etc/skel/$rel" 2>/dev/null | sed 's/\r$//' | sha256sum | cut -d' ' -f1)
            grep -qx "$h" "$hist" 2>/dev/null || echo "$h" >> "$hist"
        done
    done
fi
mkdir -p "$P/usr/share/dantevera/defaults-history"
cp -a "$HERE/defaults-history/." "$P/usr/share/dantevera/defaults-history/"
# Text files: Unix line endings. Scripts: executable.
find "$P" -type f \( -name '*.py' -o -name '*.sh' -o -name '*.conf' -o -name '*.css' -o -name '*.js' -o -name '*.html' \
    -o -name '*.json' -o -name '*.jsonc' -o -name '*.desktop' -o -name '*.service' -o -name '*.qml' -o -name '*.toml' -o -name '*.ini' \
    -o -path '*/usr/bin/*' -o -path '*/usr/lib/dantevera/*' -o -path '*/etc/*' \) ! -name '*.png' ! -name '*.svg' -exec sed -i 's/\r$//' {} +
chmod 0755 "$P"/usr/bin/* "$P"/usr/lib/dantevera/snapshots-setup "$P"/usr/lib/dantevera/snapshot-before-apt "$P"/usr/lib/dantevera/firewall-setup "$P"/usr/lib/dantevera/dualboot-setup "$P"/usr/lib/dantevera/titlebars-setup "$P"/usr/lib/dantevera/pin-check "$P"/usr/lib/dantevera/after-signout "$P"/usr/lib/dantevera/hyprland "$P"/usr/lib/dantevera/set-pin "$P"/usr/lib/dantevera/popup-click "$P"/usr/lib/dantevera/taskbar-clock "$P"/usr/bin/dantevera-open-package "$P"/etc/grub.d/35_dantevera_clover "$P"/usr/lib/dantevera/pkhelper "$P"/usr/lib/systemd/system-sleep/dantevera-wifi "$P"/usr/bin/dantevera-polkit
find "$P/usr/share/dantevera/migrations" -name '*.sh' -exec chmod 0755 {} + 2>/dev/null || true
echo "$VER" > "$P/usr/share/dantevera/VERSION"
# The system's name and version line follows packaging/VERSION (1.0, 1.1, 2.0 …).
LINE="$(cat "$HERE/VERSION")"
[[ -f "$P/usr/share/dantevera/os-release" ]] && sed -i -E \
    -e "s/^PRETTY_NAME=.*/PRETTY_NAME=\"DanteVera $LINE (Lab)\"/" \
    -e "s/^VERSION_ID=.*/VERSION_ID=\"$LINE\"/" -e "s/^VERSION=.*/VERSION=\"$LINE (Lab)\"/" "$P/usr/share/dantevera/os-release"
cp "$HERE/CHANGES.md" "$P/usr/share/dantevera/CHANGES.md"
(cd "$P" && find etc -type f | sed 's#^#/#') > "$P/DEBIAN/conffiles"
install -m 0755 "$HERE/debian-dantevera/postinst" "$P/DEBIAN/postinst"
install -m 0755 "$HERE/debian-dantevera/prerm" "$P/DEBIAN/prerm"
SIZE=$(du -sk "$P" --exclude=DEBIAN | cut -f1)
cat > "$P/DEBIAN/control" <<CTRL
Package: dantevera
Version: $VER
Architecture: all
Maintainer: DanteVera <dantevera@localhost>
Installed-Size: $SIZE
Depends: python3, bash, python3-gi, gir1.2-gtk-4.0, gir1.2-webkit-6.0
Recommends: dantevera-archive-keyring, systemd-timesyncd, gir1.2-gtk-3.0, gir1.2-gtklayershell-0.1, wayvnc, novnc, openssl, python3-gi-cairo, wl-clipboard, gvfs, xfce4-terminal, zenity, xdg-utils, gsettings-desktop-schemas, libglib2.0-bin, rfkill, usb-modeswitch, iw, deja-dup, network-manager-config-connectivity-debian, gnupg, iio-sensor-proxy, wvkbd, dantevera-hyprbars, dantevera-taskbar, dantevera-dxvk, firmware-amd-graphics, lxqt-policykit, isenkram-cli, libfuse2t64, unar, fonts-crosextra-carlito, fonts-crosextra-caladea, tumbler, ffmpegthumbnailer, gnome-calculator, snapshot, guvcview, thermald, intel-media-va-driver, mesa-va-drivers, mesa-utils, fonts-liberation2, dosfstools, cups-pk-helper, ipp-usb, usb-modeswitch-data, wireless-regdb, firmware-mediatek, firmware-brcm80211, firmware-libertas, firmware-ath9k-htc, firmware-zd1211
Section: misc
Priority: optional
Description: DanteVera desktop, apps and Vera
 Everything DanteVera adds to Debian: the Lab Instrument desktop, Vera, Glove Studio,
 Flash Station, Setup, Get apps, the menu, themes, icons and system services.
CTRL
dpkg-deb --root-owner-group --build "$P" "$OUT/dantevera_${VER}_all.deb" >/dev/null

# ---- dantevera-archive-keyring (only once the update source exists) ----
if [[ -f "$HERE/repo.conf" && -f "$HERE/dantevera-archive-keyring.gpg" ]]; then
    # shellcheck disable=SC1091
    . "$HERE/repo.conf"
    K="$WORK/keyring"
    mkdir -p "$K/DEBIAN" "$K/usr/share/keyrings" "$K/etc/apt/sources.list.d"
    install -m 0644 "$HERE/dantevera-archive-keyring.gpg" "$K/usr/share/keyrings/dantevera-archive-keyring.gpg"
    cat > "$K/etc/apt/sources.list.d/dantevera.sources" <<SRC_
Types: deb
URIs: $REPO_URL
Suites: stable
Components: main
Signed-By: /usr/share/keyrings/dantevera-archive-keyring.gpg
SRC_
    echo "/etc/apt/sources.list.d/dantevera.sources" > "$K/DEBIAN/conffiles"
    cat > "$K/DEBIAN/control" <<CTRL
Package: dantevera-archive-keyring
Version: $VER
Architecture: all
Maintainer: DanteVera <dantevera@localhost>
Section: misc
Priority: optional
Description: DanteVera update source and signing key
 Lets apt download DanteVera updates from $REPO_URL and checks they were signed by you.
CTRL
    dpkg-deb --root-owner-group --build "$K" "$OUT/dantevera-archive-keyring_${VER}_all.deb" >/dev/null
fi
ls "$OUT"
