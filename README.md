# DanteVera 1.0 (Lab)

A branded Linux distribution built on Debian 13 "trixie" with a glossy **Hyprland** desktop
(floating tiled windows, numbered workspaces, a glowing focus border), inspired by Omarchy.
It comes set up for your lab: ESP32 tools, OpenSCAD, PrusaSlicer, Bluetooth, and the
**glove bridge**, which turns glove buttons and gestures into desktop and Home Assistant actions.

## What's branded

| Where | What you'll see |
|---|---|
| Live USB boot menu | DanteVera splash and menu names |
| Boot animation (Plymouth) | Lens logo with a pulsing red glow, progress line, password prompt for encrypted disks |
| Login screen (SDDM) | DanteVera wallpaper |
| Desktop (Hyprland) | Glossy floating windows with gaps, rounded corners, blur, and a red glow on the focused window |
| Top bar (Waybar) | Floating glass bar: lens menu button, workspaces 1–5, clock, CPU, glove status, network, sound, power |
| DanteVera menu | Super+Alt+Space or click the lens: Apps, Lab, Capture, Style, Setup, Update, Install, Power |
| App search (fuzzel) | Super+Space: glossy search box with icons |
| Lock screen (hyprlock) | Blurred wallpaper, big clock, glowing password field |
| Notifications (mako) | Rounded dark cards with an accent border |
| Themes | Signal Red, Amber Forge, Ice Lab: menu → Style switches everything at once |
| System info | Name `DanteVera 1.0 (Lab)` and the logo (`/etc/os-release`) |
| Installer (Calamares) | DanteVera colors, logo and slideshow; "Install DanteVera" icon |
| Installed boot menu (GRUB) | "DanteVera" entries with the DanteVera background |

## Build it (on your Windows PC, using VirtualBox)

You need a **Debian 13 build VM**. The ISO has to be built on Debian 13.

1. **Make the build VM.** Download the Debian 13 "netinst" ISO from debian.org. In VirtualBox,
   create a VM: Linux / Debian (64-bit), **4 CPUs, 8 GB RAM, 60 GB disk**. Install Debian.
   Leave the root password **empty** during setup so your user gets `sudo`.
2. **Copy this project into the VM** and unzip it **inside the VM**. If you unzip on Windows,
   the scripts can lose their "executable" setting. `build.sh` repairs most of that, but unzipping
   in the VM is safest:
   ```
   sudo apt install unzip
   unzip DanteVera-1.0-build-kit.zip
   cd dantevera
   ```
3. **Build:**
   ```
   sudo ./build.sh
   ```
   The script installs `live-build` and checks every package against the Debian archive.
   Packages that don't exist are skipped with a warning. Then it builds. The first build takes
   **20–60 minutes** and downloads several GB.
4. The ISO appears at `output/DanteVera-<version>-amd64.iso` (for example DanteVera-1.1-amd64.iso), with a `.sha256` checksum next to it.

## Test it

Create a second VirtualBox VM:

- Linux / Debian (64-bit), 2+ CPUs, 4 GB RAM, 30 GB disk
- Display: **VMSVGA**, 128 MB video memory, and **tick "Enable 3D Acceleration"**. Hyprland needs
  3D graphics. Without it the screen can stay black or run very slowly.
- Optional: Settings → System → **Enable EFI** to test UEFI boot

Hyprland in VirtualBox works but can be sluggish; it's smooth on real hardware. If the desktop
stays black in VirtualBox, try QEMU/virt-manager with "VirtIO GPU + 3D", or a spare PC from a USB stick.

Attach the ISO and boot **DanteVera Live**. It logs straight into the desktop.
The live user is `dante` and the password is `live`. To install, open the menu
(**Super+Alt+Space**) and choose **Install DanteVera**.

## Keyboard shortcuts

| Keys | Does |
|---|---|
| Super (tap) / Super + S | Start menu (type to search) |
| Super + A | Ask Vera (AI assistant) |
| Super + Alt + Space | DanteVera menu |
| Super + Space | Search apps |
| Super + Tab / Alt + Tab | Jump to a window / cycle windows |
| Super + D | Show the desktop |
| Super + N | Quick settings (Shift: notifications) |
| Super + X | Power: lock, sleep, sign out, restart, shut down |
| Super + V / . / Shift + C | Clipboard history / emoji / color picker |
| Super + Return | Terminal |
| Super + E / B / G | Files / Browser / Glove Studio |
| Super + Shift + G | Games menu |
| Super + Shift + F | Flash Station |
| Super + W / Alt + F4 | Close window |
| Ctrl + Shift + Esc | Task Manager |
| Super + Z | Snap layouts |
| Super + H | Minimize window (click it in the taskbar to bring it back) |
| Super + I | Settings |
| Super + F / T | Fullscreen / float a window |
| Super + 1…5 | Switch workspace (Shift moves the window there) |
| Super + ← / → | Snap the window to a half (tiled mode: move focus) |
| Super + ↑ / ↓ | Maximize / restore or minimize; on a half, make it a quarter |
| Alt or Super + drag | Move a window from anywhere in it (right button resizes) |
| Super + Shift + arrows | Move the window |
| Super + L | Lock |
| Print or Super + Shift + S / Shift + Print | Screenshot an area / the whole screen |
| Super + Shift + R | Start or stop a screen recording |
| Super + K | Show all shortcuts |

Super is the Windows key. In a VM, VirtualBox may catch it: use the right Ctrl ("host key") menu
**Input → Keyboard** if it doesn't reach the VM.

For a real PC, write the ISO to a USB stick with Rufus (choose **DD mode**) or balenaEtcher.
Secure Boot works because DanteVera uses Debian's signed boot chain.

## After installing

Open the menu → **Setup → Lab Setup (PlatformIO)**. It installs PlatformIO (the ESP32/Arduino
build tool) and creates your glove config.

**Lab actions** (menu → Lab) come from `~/.config/dantevera/actions.conf`: one `Label | command`
per line, for example a Home Assistant MQTT command.

ESP32 boards and 3D printers on USB work without joining any extra groups.

## The glove bridge

`dantevera-glove` starts with the desktop and runs in the background. The top bar shows whether the glove is connected. It watches your glove,
which pairs over Bluetooth as a normal keyboard and mouse, and runs commands on a **tap** or a **hold**.

```
dantevera-glove --list     # find your glove's Bluetooth name
dantevera-glove --watch    # press glove buttons and see the key names
```

## DanteVera apps

**Glove Studio** (Super+G) shows your glove live and lets you set up gestures without editing files:

- a live glove view that lights up when you press, plus the last input and how long you held it
- every gesture with a name, a **tap** action and a **hold** action, picked from a list
  (play/pause, volume, workspaces, screenshot, lock, menu…) or typed as your own command
- **Record gesture**: press it, then press a glove button, and that button becomes a new gesture
- on/off switches, a ▶ test button, hold time, and which input device is your glove
- changes save instantly and the glove bridge picks them up right away

**Flash Station** (Super+Shift+F) flashes ESP32 boards:

- finds plugged-in boards and names the USB chip; **Identify chip** asks the board what it is
- lists firmware it finds (PlatformIO builds in `~/Lab`, `~/Projects`, `~/Documents`, `~/Downloads`…)
  or takes a path
- flashes with a progress ring and the full esptool log, with an "erase first" option
- a serial monitor (Connect / Send) and a list of recent flashes

Offsets: use **0x10000** for a PlatformIO `firmware.bin` (the board already has a bootloader) and **0x0**
for a merged/factory image. Flash Station picks one from the file name; you can change it.

**Vera** (Super+A) is the built-in AI assistant. She chats, runs commands, writes scripts and code
in her own workspace (`~/Lab/vera`), runs your lab actions, and looks at your screen when you press
**Look**.

- *First start:* Vera offers to install her engine (Ollama, opens a terminal and asks for your password),
  then downloads the best Gemma 4 model your memory can handle: under 12 GB → `gemma4:e2b`,
  12–27 GB → `gemma4:12b`, 28 GB or more → `gemma4:26b`. Everything runs on your computer, offline.
- *Swap the model* from the model chip: any Ollama model, any OpenAI-compatible server
  (llama.cpp, LM Studio, vLLM), or Claude with an Anthropic API key. Settings live in
  `~/.config/dantevera/vera.json` (readable only by you).
- *Safety:* commands that only look at things run on their own. Changes ask first (Allow / Allow for
  this chat / Deny); **Trusted** mode lets everyday changes run. `sudo`, deleting, disks, installing
  packages and system settings **always** ask, in red. Private files (`~/.ssh`, keys) always ask.
- A VirtualBox VM with 4 GB of memory is too small for Vera; give it 8–12 GB, or use real hardware.

All three apps also run in a browser for testing: `dantevera-glove-studio --serve` (add `DV_FAKE=1` in front
for a demo glove, board or Vera), then open the address it prints.

Edit `~/.config/dantevera/glove.toml`. Changes apply right away. Set `device` to part of the
glove's name, then map keys:

```toml
[tap]
KEY_F13 = "playerctl play-pause"
KEY_F18 = "mosquitto_pub -h homeassistant.local -t lab/glove -m lights_toggle"

[hold]
KEY_F13 = "playerctl stop"
```

**Glove firmware tip:** have the ESP32 send the keys **F13–F24** for its gestures. No normal keyboard
uses them, so they never clash with typing. Most ESP32 BLE keyboard libraries define them
(`KEY_F13` … `KEY_F24`).

## The look: Lab Instrument

DanteVera looks like lab equipment: matte graphite panels, engraved labels (IBM Plex Sans
Condensed), readouts in IBM Plex Mono, and gloss only on keys you can press. Colors have jobs:
red means live, recording or danger, amber means something needs you, and a green LED means on.
The icons are DanteVera's own set (DV-ICONS), drawn on a 24 px grid with cut corners. To change or
add icons, edit `tools/dv_icons.py` and run `python3 tools/make-icons.py`.

## Lock screen PIN

Settings → Accounts → Sign-in options → **Set up a PIN** (4–12 digits; it asks for your password once).
The PIN only unlocks the lock screen (Super + L). Signing in after a restart, sudo and installing software
still need your password. After 5 wrong PINs in a row, only the password works for 15 minutes. PINs are
stored hashed in `/etc/dantevera/pin/` and checked by the `dantevera-lock` PAM service.

## Remote Help

Help a friend on their DanteVera PC, or let them help you, over your own Tailscale network (Start → Remote Help).
On Windows, use [RemoteHelp.exe](https://foxsamurai.github.io/DanteVera/remote-help/RemoteHelp.exe) to help others.

- Nothing is shared until the person clicks **Allow**. They can also choose **Only let them watch**. A red bar
  with **Stop** stays on their screen the whole time.
- **Messages and files** opens a side panel: write to each other, send files (or drop them there). Received files go
  to Downloads → Remote Help. The other person answers and sends files from the red bar.
- **Get help → Ask for help** shows a message on the other PC with a button that connects to yours.

## Settings

**Settings** (Super + I, or Start → Settings) works like Windows Settings: categories on the left
(System, Bluetooth & devices, Network & internet, Personalization, Apps, Accounts, Time & language,
Gaming, Accessibility, Privacy & security, Update), plain switches and sliders on the right, and a
search box ("brightness", "wallpaper", "password"…). Everyday changes apply at once with no terminal;
installing or removing software still opens one so you can see what runs. Display changes ask
"Keep these display settings?" and change back by themselves after 15 seconds.

Open it on a page from a script or shortcut: `dantevera-settings display` (or sound, wifi,
bluetooth, background, update…). Setup remains the welcome screen for first-time things like
drivers and Tailscale.

## The desktop

It works like Windows: a **Start** menu, a taskbar, and windows you drag, resize and snap.
Change any of it in **Settings → Personalization** (Super + I).

- **Start:** tap Super, or click START on the taskbar. All apps A–Z on the left, your pinned tiles on the
  right; just start typing to search, Enter opens the top match. Right-click any app to pin it to Start or
  to the taskbar. Power (lock, sleep, sign out, restart, shut down) is at the bottom left.
- **Windows:** floating by default. Drag apps by their title bar (or anywhere with Super held), snap them to
  a half with Super + ← / →, maximize with Super + ↑, minimize with Super + ↓ or Super + H. Prefer windows
  that arrange themselves? Setup → Desktop → Window style → **Tiled**. Minimize/maximize/close buttons on
  every window: Setup → Desktop → Title bars (built once, needs internet).
- **Display size:** automatic, the size Windows would pick for your screen (200% on a Surface). Change it
  in Setup → Desktop → Display size; it applies at once.
- **Taskbar:** top by default; Setup → Desktop → Taskbar moves it to the bottom. Pinned apps sit next
  to START, then your workspaces and open programs. Click a program to switch to it, middle-click to
  close it. The screen icon (or Super+D) shows the desktop.
- **Desktop icons:** anything in `~/Desktop` appears on the desktop, including shortcuts (`.desktop` files),
  folders and files. Right-click the desktop to create things. Change icon size and more under
  Setup → Desktop icons.
- **Quick settings** (the bell, the clock, or Super+N): Wi-Fi, Bluetooth, microphone, night light,
  stay awake, airplane mode, volume, brightness, media controls, and your notifications. Right-click
  the bell for Do Not Disturb.
- **Snapshots:** DanteVera installs on Btrfs. It snapshots the system daily, at boot, and right before
  any software change. To undo, open Update → Snapshots (Timeshift). If the system won't start, pick a
  snapshot from the boot menu ("snapshots" entry), then restore it with Timeshift. Your files in /home
  aren't included in snapshots, so they're never rolled back; back them up separately.
- **Updates:** an arrow with a number shows up in the top bar when updates are waiting. Click it to
  install system and app updates.
- **Phone:** install KDE Connect on your Android phone (Play Store or F-Droid), then open Setup → Phone
  to pair. You get notifications, file sharing and clipboard sync.
- **Login screen:** the glossy DanteVera login screen is in
  `config/includes.chroot/usr/share/sddm/themes/dantevera/`.

## Version numbers

Updates are numbered `MAJOR.MINOR.N`; `N` counts up with every published update.

| Change | Example | What it means |
| --- | --- | --- |
| Last number | 1.0.49 → 1.0.50 | Fixes and small polish (automatic) |
| Middle number | 1.0 → 1.1 | A batch of new features on the same foundation |
| First number | 1 → 2 | A new foundation: the move to Debian 14 "forky" |

To start a new line, run `packaging/start-version.sh 1.1` and commit `packaging/VERSION` and `packaging/BUILD`; the next update is 1.1.1.

## Updates for installed PCs (GitHub)

This kit lives at **github.com/Foxsamurai/DanteVera**. Whenever the kit changes there, GitHub builds
DanteVera's packages, signs them and publishes them to **foxsamurai.github.io/DanteVera**. Every
installed DanteVera checks that site, so updates show up in the update arrow like any other update.

One time, on your build VM (in this kit folder):

```
./dv-repo cloud-key
```

It signs you in to GitHub, makes your signing key, stores it in the repo as an encrypted secret,
saves a backup copy (put it on a USB stick or in a password manager, then delete it from the VM),
and starts the first publish. The key never leaves your machines except as that encrypted secret.

Then build the ISO as usual. It uses the newest published packages, so a fresh install matches what
everyone else has. `./build.sh --local` builds with this folder's files instead, for testing changes
before they go out (the next published update replaces them).

Other commands: `./dv-repo status`, `./dv-repo publish-now`, `./dv-repo export-key`.

When an update changes a default settings file, add a migration in
`config/includes.chroot/usr/share/dantevera/migrations/` (see the README there). It updates users who
never edited that file and leaves a `.dantevera-new` copy for users who did.

## Installing (the easy way)

In the live session, open **Install DanteVera** (Start, or the last step of the welcome). It checks your
drives and recommends one option, in this order: an empty drive; free space you made next to Windows;
alongside Windows (it shrinks Windows a little); or, if BitLocker is on, the exact steps to make room
from Windows, with a Restart into Windows button. The installer opens already set to that choice, with the
steps listed beside it. Manual partitioning is always available under Other ways.

## Wi-Fi adapters

Most work right away. If one doesn't, open Settings → Wi-Fi (DanteVera also notifies you at login):
it names the adapter and the fix, such as the newer kernel some Realtek USB adapters need. From a
terminal, `dantevera-wifi-check` prints the same diagnosis.

## Dual boot with Windows

Works best on disks of 128 GB or more. Suggested split for 128 GB: Windows 55 GB, DanteVera 50 GB,
Shared 15 GB (adjust to taste; Windows 11 needs at least 52 GB to update comfortably).

1. In Windows: back up, turn off Fast Startup (Control Panel → Power Options → Choose what the power
   buttons do) and run `powercfg /h off` as administrator. If BitLocker or Device encryption is on,
   save the recovery key first.
2. Boot the DanteVera USB, Install DanteVera → **Install alongside**, and drag the divider to give
   DanteVera its share.
3. Back in Windows: Disk Management → right-click C: → Shrink → New Simple Volume → **exFAT**,
   volume label **Shared**.
4. In DanteVera it appears as `~/Shared`, on the desktop and in Files. The boot menu lists Windows,
   the clock stays right in both, and Setup → Windows → **Restart into Windows** boots it once.

## DanteVera Setup (welcome screen)

Opens the first time you log in, and any time from the desktop **Setup** icon or Setup → DanteVera Setup.
Every change runs in a terminal you can watch.

- **Graphics driver:** detects NVIDIA cards and installs the driver `nvidia-detect` recommends
  (with 32-bit parts for Steam, and the Hyprland settings NVIDIA needs). With Secure Boot on you
  make a one-time password and confirm it on the blue screen after restarting. AMD and Intel need nothing.
- **Newer kernel** from Debian backports, for very new hardware. The old one stays in the boot menu.
- **Firewall** (on by default: blocks incoming, keeps KDE Connect and printer discovery working).
- **Automatic security updates** (on by default; a snapshot is taken first).
- **Fingerprint** login and sudo, **Tailscale** (private network to reach this PC from anywhere,
  shown as VPN in the top bar), **remote desktop** (VNC, only on Tailscale) and Remmina to
  connect to other PCs.
- **Voice typing:** Super+Ctrl+D anywhere, or the **Talk** key in Vera. Whisper runs on this computer.
- **Vera's voice** (off until you turn it on): see below.

### Hear Vera's answers

Vera can read her answers aloud. To set it up, one time, with internet:

1. Open Vera (Super+A) and click the model name at the top to open Settings.
2. Under **Voice**, tick **Read Vera's answers aloud**.
3. A window opens and downloads the voice (about 150 MB; it uses about 275 MB on the disk). Wait until Vera says hello.

After that the voice works without internet. (Vera's answers do too, if she runs on this computer and not in the cloud.)

- **Where the sound goes:** to whatever you're listening on now. To hear her in a Bluetooth headset or the smart coat, connect
  it and pick it in the sound settings. People near you can hear her too.
- **Stop her:** press **Stop talking** or Esc, ask something else, or start talking (Super+Ctrl+D, or the coat's button).
- **Mute her:** press **Voice** under the message box. It changes to **Muted**. Press it again to hear her.
- **What she says:** the answer, cut short if it's long. She skips code and tables, and anything that looks like a password
  or key. When she needs your OK, she says so, but you can only give it on the screen.

From a terminal or script: `dantevera-say "text"`, `--stop`, `--mute`, `--unmute`, `--on`, `--off`, `--status`, `--setup`.

### Ask Vera from a button or script

- `dantevera-vera --ask "question"` sends a question to Vera. `--ask -` reads it from a pipe.
- `dantevera-dictate --start`, then `dantevera-dictate --stop --vera`: listens, then sends what you said straight to Vera
  instead of typing it. This is for the smart coat's talk button. It needs voice typing set up first.

If Vera is busy, the question waits until she's done. The usual rules apply: changes still ask first on the screen.

Gaming extras built in: controller support (steam-devices), gamescope, gaming mouse support
(ratbagd), and the SteamOS memory-map and split-lock tweaks. Get apps adds ProtonPlus, Piper
and OpenRGB. There's also a full **App store** (GNOME Software with Flathub).

## Built in, and Get apps

Built in: USB drives and phones show up in Files automatically, network shares, 7-Zip/RAR,
Disks and Disk Usage, all common video and audio codecs, emoji and wide font coverage, a webcam app,
printing and scanning (most printers just work), compressed memory (zram), power modes
(Setup → Power mode), firmware updates (fwupd), System Monitor, PlatformIO, PulseView/sigrok,
Inkscape, and adb/fastboot.

**Get apps** opens once after you install DanteVera (and any time from Setup → Get apps): tick
Discord, Spotify, OBS, LibreOffice, VS Code, GIMP, KiCad, FreeCAD, Arduino IDE 2, Steam, Heroic or
Bottles and press Install. They come from Flathub (Steam from Debian), so the ISO stays small.

## Games and Windows programs

Open **Games** in the DanteVera menu (or Super+Shift+G):

- **Steam**: the first time, "Install Steam" opens a terminal. Steam shows its license there for you to accept.
  Turn on Proton for Windows-only games in Steam → Settings → Compatibility.
- **Bottles / Heroic / Lutris**: they install from Flathub the first time you pick them. Bottles is best for
  Windows programs and non-Steam games. Heroic covers Epic, GOG and Amazon, and Lutris covers everything else.
- **Double-click an .exe or .msi** in Files: DanteVera asks before running it with Wine.
- **Will it run?** checks a game on ProtonDB and the anti-cheat list.
- **Wine settings** and **Winetricks** are in the same menu. Winetricks installs extra Windows parts like .NET and fonts.
- **Performance:** set a game's Steam launch options to `mangohud gamemoderun %command%` to get an FPS overlay
  and the CPU boost. Games that use kernel anti-cheat (Valorant, Fortnite and similar) won't run.
  VirtualBox's 3D support is weak, so games run properly on real hardware.

## Customizing

| Change | Edit |
|---|---|
| Installed apps | `config/package-lists/dantevera.list.chroot` |
| Name and version | `config/includes.chroot/usr/share/dantevera/os-release` and `.../calamares/branding.desc` |
| Logo, wallpaper, splash art | `branding/make-art.py`, then run `python3 branding/make-art.py` |
| Default glove mappings | `config/includes.chroot/etc/dantevera/glove.toml` |
| Boot animation | `config/includes.chroot/usr/share/plymouth/themes/dantevera/` |
| Desktop look, keys, startup apps | `config/includes.chroot/etc/skel/.config/hypr/hyprland.conf` |
| Top bar | `config/includes.chroot/etc/skel/.config/waybar/` |
| Accent themes | `config/includes.chroot/usr/share/dantevera/themes/` (add a file to add a theme) |
| Menu sections | `config/includes.chroot/usr/bin/dantevera-menu` |
| Vera / Glove Studio / Flash Station | `config/includes.chroot/usr/lib/dantevera/` (`dvapps/` = Python side, `apps/` = the pages) |
| Anything else in the system | Add files under `config/includes.chroot/` (mirrors `/`) |

Then run `sudo ./build.sh` again.

## Layout

```
build.sh                      one-command build
auto/                         live-build settings (Debian 13, amd64, boot options)
config/package-lists/         what's installed
config/archives/              trixie-backports (Hyprland comes from there)
config/hooks/live/            branding steps that run inside the image
config/includes.chroot/       files copied straight into the system
branding/                     artwork generator; branding/out/ holds the renders
```

## If the build fails

The full log is `build/build.log`. The last 50 lines usually show the cause:

```
tail -n 50 build/build.log
```
