#!/usr/bin/env bash
# Put packaging/out/*.deb into an update site folder, rebuild its index and sign it.
# Used by ./dv-repo publish (on your VM) and by the GitHub publishing job.
# Usage: packaging/publish-site.sh SITE_DIR VERSION "what changed"
#        packaging/publish-site.sh SITE_DIR --reindex "what changed"   (packages already put in pool/main,
#                                                                       e.g. the title bars built by hyprbars.yml)
#   Needs packaging/repo.conf (REPO_URL, KEY_FPR). If PASS is set, it's the key's passphrase.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SITE="$(cd "$1" && pwd)"; VER="$2"; NOTE="${3:-Update}"
# shellcheck disable=SC1091
. "$HERE/repo.conf"

pool="$SITE/pool/main"
mkdir -p "$pool"
if [[ "$VER" != --reindex ]]; then
    cp "$HERE"/out/*.deb "$pool/"
    cp "$HERE/out/dantevera-archive-keyring_${VER}_all.deb" "$SITE/dantevera-archive-keyring.deb"
    cp "$HERE/dantevera-archive-keyring.gpg" "$SITE/dantevera-archive-keyring.gpg"
fi
for name in dantevera dantevera-archive-keyring dantevera-hyprbars dantevera-dxvk pcmanfm-qt pcmanfm-qt-l10n lan-mouse mousevera dantevera-taskbar; do   # keep the 3 newest versions of each
    find "$pool" -name "${name}_*.deb" | sort -V | head -n -3 | xargs -r rm -f
done

cd "$SITE"
for arch in all amd64; do
    mkdir -p "dists/stable/main/binary-$arch"
    apt-ftparchive packages pool/main > "dists/stable/main/binary-$arch/Packages"
    gzip -9kf "dists/stable/main/binary-$arch/Packages"
done
apt-ftparchive \
    -o APT::FTPArchive::Release::Origin=DanteVera -o APT::FTPArchive::Release::Label=DanteVera \
    -o APT::FTPArchive::Release::Suite=stable -o APT::FTPArchive::Release::Codename=stable \
    -o APT::FTPArchive::Release::Architectures="all amd64" -o APT::FTPArchive::Release::Components=main \
    -o APT::FTPArchive::Release::Description="DanteVera updates" \
    release dists/stable > dists/stable/Release
rm -f dists/stable/InRelease dists/stable/Release.gpg
sign() { # sign ARGS...
    if [[ -n "${PASS:-}" ]]; then
        printf '%s' "$PASS" | gpg --batch --yes --pinentry-mode loopback --passphrase-fd 0 --default-key "$KEY_FPR" "$@"
    else
        gpg --yes --default-key "$KEY_FPR" "$@"
    fi
}
sign --clearsign -o dists/stable/InRelease dists/stable/Release
sign -abs -o dists/stable/Release.gpg dists/stable/Release

if [[ "$VER" == --reindex ]]; then   # the site still shows the newest DanteVera version
    VER="$(awk '/^Package: dantevera$/{p=1} p&&/^Version:/{print $2; p=0}' dists/stable/main/binary-all/Packages | sort -V | tail -1)"
    echo "$(date -u +%F) $NOTE" >> CHANGES.txt
else
    echo "$(date -u +%F) $VER $NOTE" >> CHANGES.txt
fi
cat > index.html <<HTML
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>DanteVera updates</title>
<style>body{margin:0;background:#111315;color:#E8E8E3;font:15px/1.6 "IBM Plex Sans",system-ui,sans-serif}
main{max-width:760px;margin:0 auto;padding:48px 24px}h1{font:700 18px "IBM Plex Sans Condensed",sans-serif;letter-spacing:.2em}
.l{font:600 11px "IBM Plex Sans Condensed",sans-serif;letter-spacing:.14em;text-transform:uppercase;color:#9AA0A8}
pre{background:#0B0C0D;border:1px solid #34393F;padding:14px;overflow:auto;font:13px "IBM Plex Mono",monospace}a{color:#B4B8BC}</style></head>
<body><main><h1>DANTEVERA · UPDATES</h1>
<p class="l">Latest version</p><p>$VER · $(printf '%s' "$NOTE" | sed 's/&/\&amp;/g;s/</\&lt;/g')</p>
<p class="l">Add updates to a DanteVera installed before the update source existed</p>
<pre>wget $REPO_URL/dantevera-archive-keyring.deb
sudo apt install ./dantevera-archive-keyring.deb
sudo apt update &amp;&amp; sudo apt install dantevera</pre>
<p class="l">History</p><p><a href="CHANGES.txt">CHANGES.txt</a></p></main></body></html>
HTML
echo "Site updated: DanteVera $VER"
