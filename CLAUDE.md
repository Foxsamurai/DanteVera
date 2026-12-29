# DanteVera: guide for Claude

DanteVera is Dante's (GitHub **Foxsamurai**) own Linux: a Debian 13 (trixie) live-build remix with
Hyprland 0.55 from trixie-backports, a Windows-style desktop in a "Lab Instrument" look, its own apps,
and signed automatic updates. This repo is **public**. Dante reads on his phone and is not a
programmer: talk to him in short plain sentences, and be honest when something is untested.

Part of the wider Robotnik project: see `docs/ROBOTNIK-HANDOFF.md`.

## Hard rules
- **The signing key never passes through Claude.** It lives only in the GitHub secrets
  `DV_SIGNING_KEY` / `DV_SIGNING_PASSPHRASE` and Dante's offline backup. Never read, print, move or
  regenerate it.
- Before every commit: `git diff --cached | grep -c "BEGIN PGP PRIVATE\|PRIVATE KEY"` must be 0 (or
  only code text you have checked, e.g. MouseVera's PEM label). Never commit secrets.
- Never type passwords for Dante. Privileged steps go through his terminal (`sudo`) or a pkexec prompt.
- Don't repeat any password, Wi-Fi key or PIN he shares; tell him not to post them.
- Vera's safety design stays: safe commands run on their own; changes ask first; sudo, rm and disk
  operations always ask; Vera works in her own workspace and only looks at the screen when asked; her
  memory refuses anything that looks like a password or key; her memory and chats are mode 600.
- The lock-screen PIN only unlocks the lock screen and is stored as an scrypt hash.
- Commit messages end with the attribution lines from your system reminder.

## How it ships
- Push to `main` → `.github/workflows/publish.yml` builds the `dantevera` package (version
  `packaging/VERSION` + run number, now 1.1.x), signs the apt repo and publishes it to GitHub Pages
  (branch `gh-pages`, https://foxsamurai.github.io/DanteVera). PCs update from there.
- `publish.yml` first runs `tests.yml` = `tests/check-all.sh` (lint, shellcheck, JS, all migrations, the Hyprland
  block, every test file, side by side); if anything fails nothing is published. Keep tests free of fixed ports
  and shared state: a flaky test blocks updates.
- **Hyprland is held at 0.55.x** by `etc/apt/preferences.d/10dantevera-hyprland` (copy for the ISO build:
  `config/archives/hyprland.pref.chroot`; keep them the same). 0.57 removed hyprland.conf (Lua only,
  hyprwm/Hyprland#15539). To move on: port skel `hypr/hyprland.conf`, desk.py's display.conf/desktop.conf, themes and every
  `hyprctl dispatch/keyword` caller to Lua, check hyprbars and the socket events, test on one real PC, then change
  the pin. If Debian drops 0.55 from backports, new ISO builds fail on purpose instead of shipping a broken desktop.
- Check a run with the REST API (gh GraphQL is unreliable):
  `gh api "repos/Foxsamurai/DanteVera/actions/workflows/publish.yml/runs?per_page=1"`, then grep the
  run's logs for `dantevera_1.x.y` to get the version.
- Other workflows: `hyprbars.yml` (daily; title-bar plugin built for Debian's exact Hyprland,
  `dantevera-hyprbars`), `pcmanfm-qt.yml` (patched desktop: icons on screen 0 under Wayland,
  keyboard interactivity NONE), `taskbar.yml` (`dantevera-taskbar`, Waybar CFFI module with a "+N"
  overflow menu, ABI 1 for Waybar 0.12), `mousevera.yml` (MouseVera: package + Windows .exe),
  `remotehelp-windows.yml` (RemoteHelp.exe for Windows),
  `dxvk.yml`, `iso.yml` (monthly, when it changes, or by hand: builds the USB image, then boots it in QEMU and runs a self-test
  that must print `DV-SELFTEST: DONE PASS`). Shared concurrency group `publish` for site writers.
- `packaging/publish-site.sh` keeps the 3 newest versions of each package on the site.
- `packaging/build-debs.sh` builds the package: anything under `usr/bin` is made executable, files
  under `etc/` become conffiles, and the **Recommends** list there is how new dependencies reach
  existing PCs (apt installs new Recommends on upgrade; package lists only affect new installs).
- `packaging/debian-dantevera/postinst` runs as root on every update (e.g. it repairs SDDM
  autologin to start Hyprland).

## Layout
- `config/includes.chroot/` = files copied into the system.
  - `usr/lib/dantevera/dvapps/*.py`: app backends (pywebview). `apps/<name>/`: their web UIs.
    `desk.py` generates Hyprland/Waybar config (display.conf, desktop.conf, layout.jsonc, size.css);
    `settings.py` the Settings app; `vera*.py` Vera; `start.py` Start menu; `tasks.py`/`pkhelper`
    installs and updates.
  - `usr/lib/dantevera/pkhelper`: the root helper for apt. Before updates it frees space, finishes an
    interrupted dpkg, and runs apt with stdin closed (a backgrounded apt was once stopped by SIGTTOU).
  - `usr/bin/dantevera-*`: commands (desktop, wm, ws, arrange, restart, rotate, stats, …).
  - The desktop: `dantevera-icons` (`dvapps/icons.py` GTK3 + gtk-layer-shell, one BOTTOM layer per
    monitor; logic in `dvapps/iconsgrid.py`, tested by `tests/test_iconsgrid.py`). Screen N shows
    ~/Desktop/Screen N; positions in ~/.config/dantevera/desktop-icons.json per screen and shape.
    `dantevera-desktop` runs it when `desktop_engine` is "dantevera" (default) and falls back to the
    patched pcmanfm-qt ("pcmanfm") if it fails. Test look: `dantevera-icons --window` under Xvfb.
  - `etc/skel/`: default user config. `usr/share/dantevera/migrations/NNN-*.sh`: per-user
    migrations run at login by `dantevera-migrate` (newest: 046). They run under `set -e`;
    `dv_refresh FILE` replaces a user's copy only if it still matches a past default. Never
    `dv_refresh` files that `dantevera-desk` generates. Harmless pkill/pgrep need `|| true`.
- `config/hooks/live/*.hook.chroot`: image build hooks (0065 autologin session in Calamares, 0070
  add-ons from the update site, 0080 self-test).
- `config/package-lists/`: packages in the image; `*-offline-*.list.binary` puts boot-loader
  packages on the stick so installs work without internet (Calamares runs
  `/usr/share/calamares/helpers/calamares-bootloader-config`, which apt-installs grub-efi etc.).
- `mousevera/`: MouseVera, mouse/keyboard sharing with Windows (Go, standard library only; Linux reads
  /dev/input and injects via uinput; Windows uses low-level hooks + SendInput; TLS with pinned certs;
  ports 24860/tcp, 24861/udp, UI 127.0.0.1:24862). `go test -race ./...` runs a full crossing.
- `taskbar/`: the Waybar taskbar module (C, GTK3, json-glib).
- Remote Help (`dantevera-remote-help`, `dvapps/remotehelp.py` + `remotehelp_banner.py`, UI `apps/remote-help/`,
  tests `tests/test_remotehelp.py`): see and use a friend's PC over Tailscale. `--daemon` (exec-once in
  desktop.conf) listens on the Tailscale IP only, port 24870/tcp (postinst + firewall-setup allow it on
  tailscale0). TLS 1.3 with the friend's key pinned on first use; the helper proves itself with an HMAC of a
  secret the friend's PC handed out after the first Allow. zenity asks Allow / Deny / Always allow; a red
  layer-shell bar with Stop shows the whole session (if it can't show, the session ends). Screen + input =
  wayvnc on a private unix socket during the session only; the helper's app bridges it to noVNC (Debian
  `novnc`) on 127.0.0.1 with a token. Settings ~/.config/dantevera/remote-help.json (600), key in
  ~/.local/share/dantevera/remote-help (700).
  Windows helper: `remotehelp-windows/RemoteHelp.py` → RemoteHelp.exe (PyInstaller, built and put on the site at
  /remote-help/RemoteHelp.exe by `remotehelp-windows.yml`; no signing key, not code-signed). It runs the same
  backend in browser mode on 127.0.0.1:24873 (only "Help a friend"; getting help needs DanteVera), finds
  tailscale.exe in Program Files, keeps settings in %APPDATA%\DanteVera, makes its key with `cryptography`
  when there's no openssl, and bundles noVNC (pinned tarball + sha256 in the workflow). `--selftest` checks a build.
  During a session (`dvapps/remoteshare.py`, tests/test_remoteshare.py): messages and files over the same connection
  (frame type 2, at most 64 KB unconfirmed: more could deadlock both sides' sendall), and "Only let them watch"
  (WatchFilter drops input from the viewer's VNC stream). New abilities go in "can" so old versions keep working. The
  red bar talks to the daemon in JSON lines on stdin/stdout. "please" = ask for help: it only shows a message.
  Tailscale's CLI sometimes answers slowly: never treat one failed call as "off".
  Browser mode (`webapp.run_serve`) needs the key from its link (`#k=…`, sent as X-DV-Key) and refuses other Hosts and
  Origins, because any website can send requests to localhost (tests/test_webapp.py). Open the exact link it prints.
  Browser-mode pages poll /events?since=-1 first so a reloaded page never replays an old "connected".
  The old open "Remote desktop" (wayvnc on Tailscale :5900, no password, no Allow) was removed in 042;
  `dantevera-quick remote` and Settings/Setup's Remote button now open Remote Help.
- Vera's voice (`dantevera-say`, `dvapps/speech.py`, `speak.py`, tests `tests/test_speech.py`): Piper in its own venv
  (~/.local/share/dantevera/piper, voice in piper-voices), off by default, settings ~/.config/dantevera/vera-speech.json
  (read fresh each time, so the command and Vera's window agree). `speak.py` runs in the venv, plays with pw-play on the
  default output, waits while dictation records. Text goes through pipes, never command lines. Approvals are never by voice.
  Questions for Vera go through `askvera.put` (Vera watches the file); `dantevera-dictate --stop --vera` is the coat's button.
- `dantevera-bar` (`dvapps/barkeeper.py`, tested by `tests/test_barkeeper.py`): the taskbar keeper. One per
  sign-in (flock in XDG_RUNTIME_DIR), closes other Waybars and old keepers, restarts Waybar if it
  closes or if Hyprland's `j/layers` shows two `waybar` layers on one screen; ends with its Hyprland.
  `dantevera-bar --status` shows bars per screen; its log is in dantevera-report.
- `dantevera-reminders` (exec-once in desktop.conf, tested by `tests/test_reminders.py`): "sign out to finish" when the
  installed VERSION differs from the one at sign-in, and a two-weekly reminder while Déjà Dup has no backup.
- Settings → Bluetooth: `dvapps/bluetooth.py` talks to BlueZ over D-Bus (Gio, its own thread and main loop) and is the pairing
  agent, so codes show in the page; `apps/settings/bluetooth.js` draws the whole state it sends as "bt". blueman-applet stays
  for the tray; we're the default agent only while "Let a phone find this PC" is on. tests/test_bluetooth.py has a pretend BlueZ.
- `dantevera-whatsnew` (`dvapps/whatsnew.py`): shows packaging/CHANGES.md; `--check` (from dantevera-reminders) offers it
  once per new "## Update N". Number updates once each, newest first: tests/test_whatsnew.py checks the file.
- dantevera-icons writes who had the keyboard to $XDG_RUNTIME_DIR/dantevera-icons.log (always on; in dantevera-report).

## Things learned the hard way
- Hyprland: if a focused layer surface has keyboard interactivity other than NONE, new windows don't
  get keyboard focus. Layers (desktop, bars) must stay NONE unless actively used. dantevera-icons
  goes ON_DEMAND only from a click on it (or while a rename is being typed; never on hover: that took the
  keyboard from the window you were typing in as soon as the pointer left it, Dec 2026), and back to NONE when the
  pointer leaves, on Hyprland's activewindow/openwindow events (focusing the new window), Escape, or
  launching something. Hyprland 0.55 facts (read from its source): hovering an ON_DEMAND layer gives it
  the keyboard (follow_mouse 1 and 2 alike); clicking a window only moves the keyboard if it is not
  already the focused window, so a layer that kept the keyboard after you clicked it trapped typing
  (Dec 2026).
- Hyprland 0.55's "clicks work, typing doesn't" bug (fixed in 0.56, `rawWindowFocus` in FocusState.cpp): when a layer that
  has the keyboard goes to NONE (or the lock screen starts), the keyboard goes to nobody, and focusing the window that is
  already active is a no-op, by click and by `focuswindow` alike. Only going by way of another window helps. So: hand the
  keyboard over with `desk.hand_keyboard_back()` BEFORE a layer lets go, never after. dantevera-wm's KeyboardKeeper
  repairs what's left (sign: an empty `activewindowv2` event while `hyprctl activewindow` still names a window).
  tests/test_keyboard_focus.py has a pretend Hyprland with these exact rules. Keep both after moving to 0.56: harmless.
- Signing out of Hyprland left a black screen with a blinking cursor: SDDM starts its login screen on
  another VT but doesn't switch to it. `/usr/lib/dantevera/after-signout` (pam_exec close_session in
  /etc/pam.d/sddm and sddm-autologin, added by postinst) activates the greeter's logind session, or
  restarts SDDM if none comes up; it does nothing while shutting down.
- Leave Hyprland's `debug:vfr` on. install.py once turned it off so Calamares' Install button would show; with 0.55 the pages
  draw by themselves, and turning it off made VirtualBox draw 4x slower with 3 s freezes (measured with grim, Dec 2026).
- The live session never locks (`dantevera-lock` checks /run/live): nobody is told the live user's password.
- Hyprland has no InputCapture/RemoteDesktop portal: Deskflow and most remote-control tools can't
  control it (viewing works). That's why MouseVera exists.
  wayvnc works around it with the wlr virtual pointer/keyboard protocols (Hyprland has them); RustDesk doesn't.
- GTK3 popovers can't leave their window; on the thin bar use GtkMenu popups.
- Workspaces: every screen has its own 1–5, labelled 1–5 (slot n gets ids n*5+1–n*5+5). The slot is saved per screen
  (`monitors.NAME.slot`) and never follows the arrangement, or rearranging would send windows to another screen.
  Super+1–5 goes through `dantevera-ws`. Desktop icons still count screens left to right.
- Several screens: `dvapps/screens.py` (pure) fits them together every time display.conf is written: no overlap, no gap,
  top left at 0,0. Saved per screen: `position` plus `area` (the size it had there), so turning one keeps its side.
  Hyprland 0.55 facts (from its source): it moves screens but leaves floating windows at their old coordinates; it places
  bars and wallpaper before it moves the screens (any `keyword` with "monitor" in its name makes it place them again); an
  unplugged screen's workspaces land on another screen without a taskbar button; `keyword monitor` sends no event.
  dantevera-wm's `screens_changed()` repairs all of that; after `keyword monitor`, run `dantevera-wm screens`.
- hyprbars starts a drag on the first pointer movement and took whatever was under the pointer by then, so a quick pull
  dragged nothing. `packaging/hyprbars/*.patch` fixes it; hyprbars.yml applies the patches and rebuilds when they change.
- After a crash, start-hyprland runs Hyprland with --safe-mode (none of the user's config). postinst diverts Hyprland's
  session file to start `/usr/lib/dantevera/hyprland`, which drops that flag until the 3rd crash in 10 minutes.
- Hyprland 0.55 drops set_maximized sent before a window is mapped; Firefox does that (dantevera-wm `wanted_max`).
  Firefox ESR 153 keeps new profiles in ~/.config/mozilla, not ~/.mozilla.
- The bar needs about 1490 px with the stats spelled out; `desk.write_bar` fits it to the narrowest screen.
- Calamares: Debian ships no modules/partition.conf; hook 0060 writes the whole file (Btrfs). PCs installed from the 1.1
  image have ext4, so no snapshots. Its GPU drawing crashed in VirtualBox: install.py uses software drawing.
  (`misc:vfr` is gone since 0.55, and hyprctl's error for a missing option is easy to miss.) To see the
  installer on an installed test PC: reinstall calamares-settings-debian, redo hooks 0060/0100, start it like install.py.
- Debian installs no clock syncing with our package set: `systemd-timesyncd` is a Recommends. A clock that's behind makes
  apt refuse the update site ("signature created after the --not-after date").
- hyprlock dies (exit 134, "Disconnected from pollfd") where dmabufs don't work, as in VirtualBox: before locking (PC open)
  or after (Hyprland's "Oopsie" page). Always lock with `dantevera-lock`: it retries with LIBGL_ALWAYS_SOFTWARE=1 and
  `screencopy_mode = 1`, and `misc:allow_session_lock_restore` lets the new one take over. `pkill -USR1 hyprlock` unlocks.
- A PC that is slow or hangs at sign-in: look for a flood of PCI Express errors (`aer_dev_correctable` in /sys/bus/pci/devices/*,
  the `aerdrv` line in /proc/interrupts). It hangs journald, and everything that logs waits for it. RTL8821AE did this
  (etc/modprobe.d/dantevera-rtl8821ae.conf, Dec 2026).
- Write settings files with `desktopapps.write_safely` (new copy, then swap), never truncate them in place.
- The Start menu must not resend all icons on every open (megabytes with many games → freezes).
- Snapshots (Timeshift) before apt fill small disks; `snapshot-before-apt` skips them under 5 GB/10%.
- /etc/os-release says ID=dantevera (ID_LIKE=debian). Vendor install scripts that only check ID (Tailscale's
  install.sh: "Couldn't determine what kind of Linux is running") fail: add their Debian apt source directly.
- XWayland windows (Electron, Java/Minecraft, Wine) sometimes take clicks but not typing until focus moves
  away and back (Dec 2026, Lunar Client's Microsoft sign-in). desktop.conf sets ELECTRON_OZONE_PLATFORM_HINT=auto
  so Electron apps are native Wayland; Java and Wine windows still go through XWayland.
- Ollama (0.40) lists a model whose file is empty or cut short (power cut around the end of a download), answers 500 to
  /api/show for it, and pulling it again says "success" without downloading: delete it first. vera_models.Ollama does
  that, syncs the disk before saying a model is ready, and notes unfinished pulls in ~/.config/dantevera/vera-downloads.json.
- Vera with Gemini: send back each tool call's `extra_content` (thought signature) or Gemini returns 400.
- Vera Auto mode sends everything but private things to the cloud on PCs without a GPU.
- Two taskbars on one screen at start-up (Surface, Dec 2026): the old bash keeper's "already running?"
  check was racy and an old keeper could outlive its Hyprland and attach a Waybar to the next one.
  Never start Waybar directly; go through `dantevera-bar`. **Never send Waybar SIGUSR2**: 0.12 crashes if it's still
  opening (as at sign-in), and each reload leaves an extra "monitor added" handler, so the next screen plugged in gets one
  more bar per reload (client.cpp, bindInterfaces). `dantevera-bar --reload` starts it afresh instead.

## Dante's machines
This repo is public: never write names, usernames, hardware or addresses of real people or PCs here, in tests or in
demo data. What's known about the PCs DanteVera runs on is in `CLAUDE.local.md` (only on Dante's PC, not in git).
Third-party package keys go in /usr/share/keyrings with signed-by, never in /etc/apt/trusted.gpg.d (trusted for all).

## Checks before pushing
`tests/check-all.sh` (everything the publish gate runs; about 25 s; needs ruff, shellcheck, node, apt), and apps in demo
mode (`DV_FAKE=1`) where possible.
Things that need real hardware (Hyprland, NVIDIA, Wi-Fi) can't be tested here: say so to Dante.
On Dante's Windows PC: WSL Ubuntu runs the Linux-only tests (copy the repo to /tmp and strip CRLF first:
git has core.autocrlf=true there); `pip install --user pyflakes shellcheck-py` gives pyflakes and shellcheck.
There is no `gh`: use curl on the REST API.
