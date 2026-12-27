#!/usr/bin/env bash
# Build the DanteVera ISO. Run on Debian 13 (trixie), amd64:
#     sudo ./build.sh
# The finished ISO lands in ./output/
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
	exec sudo -- "$0" "$@"
fi

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
cd "$HERE"

say()  { printf '\n\033[1;31m[DanteVera]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[warning]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

# ---- 1. Check the build machine -------------------------------------------
. /etc/os-release
if [[ "${VERSION_CODENAME:-}" != "trixie" ]]; then
	warn "This machine is ${PRETTY_NAME:-unknown}. DanteVera is designed to be built on Debian 13 (trixie)."
	read -r -p "Continue anyway? [y/N] " ans
	[[ "$ans" == [yY]* ]] || exit 1
fi
[[ "$(dpkg --print-architecture)" == "amd64" ]] || die "Build on an amd64 (64-bit Intel/AMD) machine."
for tool in curl:curl lb:live-build; do
	command -v "${tool%%:*}" >/dev/null || { say "Installing ${tool#*:}"; sudo apt-get install -y "${tool#*:}"; }
done
free_gb=$(df -Pk "$HERE" | awk 'NR==2 {print int($4/1024/1024)}')
(( free_gb >= 30 )) || warn "Only ${free_gb} GB free here; a build needs about 30 GB."

say "Installing build tools"
apt-get update -qq
apt-get install -y -qq live-build ca-certificates >/dev/null

# ---- 2. Check every package exists in Debian trixie -----------------------
say "Checking the package list against the Debian archive"
APTDIR="$(mktemp -d)"
trap 'rm -rf "$APTDIR"' EXIT
mkdir -p "$APTDIR/lists/partial" "$APTDIR/cache/archives/partial"
cat > "$APTDIR/sources.list" <<EOF
deb http://deb.debian.org/debian trixie main contrib non-free non-free-firmware
deb http://deb.debian.org/debian trixie-updates main contrib non-free non-free-firmware
deb http://deb.debian.org/debian trixie-backports main contrib non-free non-free-firmware
EOF
APTOPTS=(-o "Dir::Etc::SourceList=$APTDIR/sources.list" -o "Dir::Etc::SourceParts=/dev/null"
	-o "Dir::State::Lists=$APTDIR/lists" -o "Dir::Cache=$APTDIR/cache" -o "APT::Architecture=amd64")
apt-get "${APTOPTS[@]}" update -qq

CRITICAL="live-boot live-config hyprland waybar fuzzel sddm calamares calamares-settings-debian plymouth"
LIST_SRC="config/package-lists/dantevera.list.chroot"
LIST_OK="$APTDIR/dantevera.list.chroot"
missing=()
while read -r line; do
	pkg="${line%%#*}"; pkg="${pkg//[[:space:]]/}"
	[[ -z "$pkg" ]] && continue
	if apt-cache "${APTOPTS[@]}" show "$pkg" >/dev/null 2>&1; then
		echo "$pkg" >> "$LIST_OK"
	else
		missing+=("$pkg")
		for c in $CRITICAL; do
			[[ "$c" == "$pkg" ]] && die "Required package '$pkg' was not found in Debian trixie."
		done
	fi
done < "$LIST_SRC"
if (( ${#missing[@]} )); then
	warn "Skipping packages not found in trixie: ${missing[*]}"
else
	echo "All packages found."
fi

# ---- 3. Fresh build folder -----------------------------------------------
say "Preparing the build folder"
if [[ -d build ]]; then
	(cd build && lb clean --purge >/dev/null 2>&1) || true
	rm -rf build
fi
mkdir -p build output
cp -a auto config build/
cp packaging/VERSION build/config/dantevera-version
cp "$LIST_OK" "build/$LIST_SRC"

# Fix things that break if the files passed through Windows.
find build/auto build/config -type f \( -name '*.chroot' -o -name '*.toml' -o -name '*.desc' \
	-o -name '*.desktop' -o -name '*.rules' -o -name '*.cfg' -o -path '*/auto/*' \
	-o -path '*/usr/bin/*' -o -path '*/live/config/*' -o -name '*.script' -o -name '*.py' -o -name '*.conf' -o -name '*.css' -o -name '*.js' -o -name '*.html' -o -name '*.jsonc' -o -name '*.ini' -o -name '*.qml' -o -name '*.json' -o -name '*.service' -o -path '*/usr/lib/dantevera/snapshot*' -o -path '*/usr/lib/dantevera/firewall-setup' -o -path '*/usr/lib/dantevera/dualboot-setup' -o -path '*/usr/lib/dantevera/titlebars-setup' -o -path '*/usr/lib/dantevera/pin-check' -o -path '*/usr/lib/dantevera/set-pin' -o -path '*/pam.d/*' -o -path '*/usr/lib/dantevera/transcribe.py' -o -path '*/sysctl.d/*' -o -path '*/apt.conf.d/*' \) \
	-exec sed -i 's/\r$//' {} +
chmod +x build/auto/* build/config/hooks/live/*.hook.chroot \
	build/config/includes.chroot/usr/bin/* build/config/includes.chroot/usr/lib/live/config/*

# DanteVera's own files go in as packages, so installed PCs can update them later
# (see ./dv-repo). Only live-session files and files other packages own stay as plain files.
say "Getting DanteVera's packages"
# Normally the ISO uses the newest version GitHub published, so it matches what installed PCs get.
# ./build.sh --local uses this kit's files instead (version 0~local, replaced by the next update).
mkdir -p build/config/packages.chroot
got=0
# The update site: from packaging/repo.conf if this kit has one, otherwise the GitHub Pages site of
# the repository this kit was cloned from (https://<owner>.github.io/<repo>).
REPO_URL=""
[[ -f "$HERE/packaging/repo.conf" ]] && REPO_URL=$(. "$HERE/packaging/repo.conf"; echo "${REPO_URL:-}")
if [[ -z "$REPO_URL" ]]; then
	origin=$(git -C "$HERE" remote get-url origin 2>/dev/null | sed -E 's#^.*github\.com[:/]##; s#\.git$##')
	[[ "$origin" == */* ]] && REPO_URL="https://${origin%%/*}.github.io/${origin#*/}"
	REPO_URL="${REPO_URL,,}"; REPO_URL="${REPO_URL/github.io\/dantevera/github.io/DanteVera}"
	[[ -n "$REPO_URL" ]] || REPO_URL="https://foxsamurai.github.io/DanteVera"
fi
if [[ "${1:-}" != --local ]]; then
	if idx=$(curl -fsSL "$REPO_URL/dists/stable/main/binary-all/Packages" 2>/dev/null) && [[ -n "$idx" ]]; then
		for name in dantevera dantevera-archive-keyring; do
			file=$(awk -v n="$name" '/^Package: /{p=($2==n)} p&&/^Filename: /{print $2}' <<<"$idx" | sort -V | tail -1)
			[[ -n "$file" ]] && curl -fsSL -o "build/config/packages.chroot/$(basename "$file")" "$REPO_URL/$file" && got=$((got + 1))
		done
		# DanteVera's own builds of a few programs, so a fresh install has them from the start:
		# desktop icons on one monitor only (pcmanfm-qt) and the taskbar's "+N" menu.
		# (The title bars are left to the first update: they must match Hyprland exactly.)
		idx64=$(curl -fsSL "$REPO_URL/dists/stable/main/binary-amd64/Packages" 2>/dev/null || true)
		for name in pcmanfm-qt pcmanfm-qt-l10n dantevera-taskbar; do
			file=$(awk -v n="$name" '/^Package: /{p=($2==n)} p&&/^Filename: /{print $2}' <<<"$idx
$idx64" | sort -V | tail -1)
			[[ -n "$file" ]] && curl -fsSL -o "build/config/packages.chroot/$(basename "$file")" "$REPO_URL/$file" \
				|| echo "Note: $name isn't on the update site; the first update will bring it."
		done
	fi
fi
if (( got == 2 )); then
	echo "Using the published packages from $REPO_URL:"; ls build/config/packages.chroot
elif [[ "${1:-}" != --local ]]; then
	echo
	echo "Couldn't download DanteVera's newest packages from $REPO_URL."
	echo "Without them the USB stick would install an old DanteVera with no updates."
	echo "Check the internet connection and run ./build.sh again (or ./build.sh --local to build"
	echo "from this kit's files on purpose)."
	exit 1
else
	rm -f build/config/packages.chroot/*.deb
	if [[ -f "$HERE/packaging/repo.conf" && ! -f "$HERE/packaging/dantevera-archive-keyring.gpg" ]]; then
		REPO_URL=$(. "$HERE/packaging/repo.conf"; echo "$REPO_URL")
		curl -fsSL -o "$HERE/packaging/dantevera-archive-keyring.gpg" "$REPO_URL/dantevera-archive-keyring.gpg" 2>/dev/null \
			|| rm -f "$HERE/packaging/dantevera-archive-keyring.gpg"
	fi
	"$HERE/packaging/build-debs.sh" "0~local"
	cp "$HERE"/packaging/out/*.deb build/config/packages.chroot/
	[[ -f "$HERE/packaging/dantevera-archive-keyring.gpg" ]] \
		|| warn "No update source found, so PCs installed from this ISO won't get DanteVera updates. Run ./dv-repo cloud-key first."
fi
inc=build/config/includes.chroot
find "$inc" -mindepth 1 -maxdepth 1 ! -name etc ! -name usr -exec rm -rf {} +
find "$inc/usr" -mindepth 1 -maxdepth 1 ! -name lib -exec rm -rf {} +
find "$inc/usr/lib" -mindepth 1 -maxdepth 1 ! -name live -exec rm -rf {} +
find "$inc/etc" -mindepth 1 -maxdepth 1 ! -name skel ! -name default -exec rm -rf {} +
find "$inc/etc/default" -mindepth 1 -maxdepth 1 ! -name zramswap -exec rm -rf {} +
# New users already have the newest settings: mark every current migration as done.
mkdir -p "$inc/etc/skel/.local/state/dantevera"
find "$HERE/config/includes.chroot/usr/share/dantevera/migrations" -name '*.sh' -printf '%f\n' 2>/dev/null \
	| sed 's/\.sh$//' | sort > "$inc/etc/skel/.local/state/dantevera/migrations-done"

cd build
lb config

# ---- 4. Brand the live ISO's boot menu -----------------------------------
say "Branding the boot menu"
mkdir -p config/bootloaders
cp -a /usr/share/live/build/bootloaders/. config/bootloaders/
SPLASH="$HERE/branding/out/splash.png"
[[ -f "$SPLASH" ]] || die "Missing $SPLASH (run: python3 branding/make-art.py)"
find config/bootloaders -name 'splash.png' -exec cp "$SPLASH" {} \;
b64="$(base64 -w0 "$SPLASH")"
while IFS= read -r -d '' svgf; do
	printf '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="640" height="480"><image width="640" height="480" xlink:href="data:image/png;base64,%s"/></svg>\n' "$b64" > "$svgf"
done < <(find config/bootloaders -name 'splash.svg*' -print0)
grep -rlZ -e 'Live system' -e 'Debian GNU/Linux' config/bootloaders 2>/dev/null \
	| xargs -0 -r sed -i -e 's/Live system/DanteVera Live/g' -e 's#Debian GNU/Linux#DanteVera#g'

# The picture says DanteVera already: no "Live Boot Menu with GRUB" across it.
find config/bootloaders -name theme.txt -exec sed -i 's/^title-text:.*/title-text: ""/' {} +
# GRUB's entries ("Live system (amd64)") are written by live-build itself, not by those files.
sed -i 's/"Live system/"DanteVera/' /usr/lib/live/build/binary_grub_cfg

# ---- 5. Build -------------------------------------------------------------
say "Building the ISO (this takes a while: 20-60 minutes)"
lb build

iso="$(ls -1t ./*.iso 2>/dev/null | head -n1 || true)"
[[ -n "$iso" ]] || die "The build finished without an ISO. Check build/build.log."
final="$HERE/output/DanteVera-$(cat "$HERE/packaging/VERSION")-amd64.iso"
mv "$iso" "$final"
(cd "$HERE/output" && sha256sum "$(basename "$final")" > "$(basename "$final").sha256")
if [[ -n "${SUDO_USER:-}" ]]; then
	chown "$SUDO_USER": "$final" "$final.sha256"
fi

say "Done: $final"
