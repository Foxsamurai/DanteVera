# DanteVera changes

## Update 42 · Vera notices a broken download
- Fixed: when the computer went off while Vera's model was downloading, Vera could think the model was there while it was
  broken, and downloading it again did nothing. She now tells you, removes the broken one and downloads it again
- Fixed: a download that stopped halfway could be reported as finished
- Vera now says so when the chosen model isn't downloaded yet

## Update 41 · Typing stays in your window
- Fixed: moving the mouse off a window, without clicking, stopped your typing. The desktop now only takes the keyboard
  when you click it

## Update 40 · Sound from your monitor, and lists you can read
- Fixed: on some PCs sound went to an optical output with nothing plugged in, instead of to the monitor or TV
- Fixed: the drop-down lists in Glove Studio and Flash Station were white with white text

## Update 39 · Calmer Wi-Fi on some older PCs
- Fixed: on some PCs with a Realtek RTL8821AE Wi-Fi card, a flood of hardware messages kept the computer busy and
  could make it freeze while signing in. Restart once after this update

## Update 38 · NVIDIA drivers, and updates that wait their turn
- Fixed: "Install NVIDIA driver" couldn't find the driver any more after a PC's first update
- Fixed: updating or installing right after starting the PC could stop with an error, because DanteVera was just looking
  for updates by itself. It now waits until that's done

## Update 37 · Installing from USB, tested for real
- Fixed: the snapshot before every update was never taken (Timeshift refused how we asked, and nobody was told). It works
  now on PCs with Btrfs (installed from a USB image made after 27 December 2026), and you're told if it ever fails
- Fixed: the installer's picture could freeze for seconds at a time
- Fixed: DanteVera on the USB stick locked itself after 10 minutes, even in the middle of installing
- Fixed: a white frame around the picture while installing
- Fixed: on small screens the power button was partly cut off when updates were waiting and two windows were open
- Fixed: the Start menu could stay half its size after signing in or after changing the display size
- Fixed: Hyprland's own news window could pop up (or crash) after signing in
- Fixed: on small and sideways screens the search button had disappeared from the taskbar

## Update 36 · A lock screen you can count on
- Fixed: with some graphics cards the lock screen closed by itself: the PC stayed open, or stayed locked with no way back
  in. It now comes back in a plainer way that works, and the PC stays locked meanwhile
- New: if the screen really can't be locked, DanteVera tells you
- Fixed: on small screens the date covered your picture on the lock screen
- Takes effect after signing out and in again

## Update 35 · The right time, and a better installer
- Fixed: nothing kept the clock right, so it slowly drifted. A clock that's behind makes updates and secure websites fail
- New: dantevera-report also shows what crashed, and whether the PC ran out of memory
- Installer: the last page's buttons are no longer cut off on small screens; drive names and round buttons are easy to see

## Update 34 · Tested hands-on, and tougher
- Fixed: two (or more) taskbars on one screen, and the taskbar turning plain, after signing in or plugging in a screen
- Fixed: pulling a window quickly by its title bar did nothing, most of all upwards
- Fixed: on small and sideways screens the taskbar ran off the edge, and the clock and power button with it
- Fixed: after unplugging a screen, the taskbar showed 1–5 twice
- New: if the desktop ever crashes, yours comes back by itself, instead of a bare one without a taskbar
- Fixed: Firefox opened as a tiny strip on small screens, with two sets of window buttons
- Fixed: a hint covered the search box while you typed in it
- Vera now also asks before reading the new folder where Firefox keeps passwords
- The Display page follows screens you plug in, and your settings are safe when the disk is full
- Installer: it opens on more PCs, and picks the disk layout that lets you go back to a snapshot
- Takes effect after signing out and in again

## Update 33 · Several screens, any way up
- New: Settings → System → Display shows your screens to scale. Drag them to match your desk, turn one with a button, and
  press Apply. If you don't press Keep changes within 15 seconds, everything goes back
- Fixed: turning a screen sideways no longer says the screens overlap or needs a second try. The others make room
- Fixed: no more getting lost in an empty area after arranging screens: they always fit together without gaps
- Fixed: when you turn, move or unplug a screen, its windows come back where you can reach them, title bar included. Plug
  the screen in again and they return to it
- Fixed: windows stay with their screen when you move it to the other side
- Fixed: the automatic display size was wrong for a sideways screen
- Takes effect after signing out and in again

## Update 32 · Typing works where you click
- Fixed: windows that took clicks but not typing (the Wi-Fi password box, Gmail, Discord…) until you switched to another
  window and back. Moving the mouse over the desktop and back was enough to cause it; so was unlocking the screen
- Fixed: DanteVera now also notices when nothing has the keyboard and gives it back to the window you're using
- Fixed: clicking a window while renaming something on the desktop finishes the rename, so you can type in that window
- Takes effect after signing out and in again

## Update 31 · A new Bluetooth screen
- New: Settings → Bluetooth has a radar. Press Add a device and what's around you shows up; closer to the middle is a
  stronger signal
- New: pairing codes show right in the window, so keyboards, phones and older headsets can be added too
- New: a card for each device, with its battery if the device reports it. Options has rename, connect by itself, forget,
  and for headphones where the sound goes and whether their microphone is used
- New: Let a phone find this PC, for devices that only pair from their own side
- New: not sure how to put something in pairing mode? The screen explains it for headphones, controllers and more
- Fixed: headphones you connect from this screen now get the sound straight away
- Faster: devices appear as they're found instead of after an 8-second wait, and problems are explained in plain words

## Update 30 · Vera can talk
- New: Vera can read her answers aloud (Settings → Voice in Vera). It's off until you turn it on. After a one-time
  download it works without internet. Mute her with the Voice button, stop her with Stop talking or Esc
- New: `dantevera-dictate --stop --vera` sends what you said straight to Vera, for the smart coat's talk button
- Fixed: a question from an "Ask Vera" button could be missed when Vera's window was already in front or she was busy
- Fixed: those questions no longer erase what you were typing to Vera
- Voice typing starts listening sooner, so your first words aren't lost

## Update 29 · Remote Help: messages, files and "only watch"
- New: write to each other during a session. Your friend sees your message on the red bar and answers from there
- New: send files both ways while connected. They land in Downloads, in the Remote Help folder, never replace a file
  and are never opened by themselves
- New: when someone asks to help you, you can choose "Only let them watch": they see your screen but can't use it
- New: ask for help. Remote Help → Get help → Ask for help shows a message on the other PC with a button that
  connects to yours. You still click Allow
- New: this window. After an update it offers to show what changed, and it's in Start as What's New
- Fixed: the Stop button on the red bar looked blank (white on white)
- Fixed: one slow answer from Tailscale could end a running session, or show "Tailscale off"

## Update 28 · Steadier windows
- Maximizing a window no longer undoes itself straight away on update days
- A window that opens on another workspace no longer pulls you over to it
- Task Manager's End task can only close the app you picked, never a different one that just started
- The window and screen-rotation helpers stop when you sign out instead of staying behind
- Settings only saves real screen resolutions and rotations, so a bad value can't leave your screens unset
- Behind the scenes: a new check stops an update if a key, taskbar button or menu entry would start a
  DanteVera command that doesn't exist

## Update 27 · Surface updates
- Safer: on a Surface with the Surface kernel, that project's key is now only trusted for its own updates, not for
  every package source. PCs that already have it are changed by this update

## Update 26 · Remote Help on Windows
- Safer: another website open in your browser can no longer press Remote Help's buttons on Windows. The page only
  works through the link RemoteHelp.exe opens. Download RemoteHelp.exe again to get this
- Remote Help now also warns when this PC's own Tailscale sign-in is about to run out

## Update 25 · Vera keeps your secrets
- Safer Vera: she can no longer read your SSH keys, her own AI key, Remote Help's keys or browser logins with a
  terminal command without asking you first (with the red warning), however the command is written
- "rm", "sudo" and disk commands always ask, also when tucked inside another command (like "timeout … rm",
  "script -c 'rm …'" or "find … -delete")

## Update 24 · safer updates
- Hyprland stays on 0.55: version 0.57 can't read DanteVera's desktop settings. Newer ones wait until DanteVera
  is tested with them
- Every update must pass all of DanteVera's checks before it's published
- New: a message when an update needs you to sign out and back in
- New: a reminder when your files have never been backed up (choose "Don't remind me" to stop it)
- Remote Help: send copied text to the other PC and get theirs, with two buttons. A friend who reinstalled can
  connect again. It warns when a PC's Tailscale sign-in is about to run out
- dantevera-report now shows whether the desktop had the keyboard, for "clicks work but typing doesn't"

## Update 23 · typing after clicking the desktop
- Fixed: after clicking the desktop (an icon or an empty spot) and then clicking back into the window you
  were using, that window took clicks but not typing until you switched to another window and back. The
  desktop now lets go of the keyboard as soon as the pointer leaves it. Takes effect after signing in again
- Safer Vera: "rm", "sudo" and disk commands always ask, even when hidden behind another command
  (like "env rm" or "nohup sudo"). Her memory refuses more kinds of passwords and keys, and her chats,
  memory and settings are private to you from the moment they're written

## Update 22 · Vera and a busy Gemini
- Fixed: Vera with Gemini kept saying the service had high traffic. When Google's servers are busy she now
  waits a moment and tries again, then tries another Gemini Flash model. In Auto mode this computer takes over

## Update 21 · typing in apps
- Fixed: in some apps (Lunar Client and its Microsoft sign-in window, other Electron apps) you could click
  but not type until you switched to another window and back. They now run as native Wayland windows.
  Sign out and back in once after updating

## Update 20 · wallpaper
- Fixed: picking a wallpaper in Settings could leave the desktop showing the old one. The desktop now
  always notices the change (within 2 seconds), and Settings marks your choice straight away

## Update 19 · Remote Help for Windows
- New: help a friend's DanteVera PC from a Windows PC. Download RemoteHelp.exe from
  https://foxsamurai.github.io/DanteVera/remote-help/RemoteHelp.exe, install Tailscale for Windows with the same
  account, open RemoteHelp.exe and pick your friend's PC. They still click Allow and see the red bar
- Fixed: Remote Help in a web browser could drop the screen right after connecting

## Update 18 · signing out
- Fixed: signing out showed a black screen with a blinking cursor. Now the login screen comes up
- Fixed: setting up Tailscale said it couldn't tell which Linux this is. It now installs from Tailscale's own
  Debian package source

## Update 17 · Remote Help
- New app: Remote Help (Start → Remote Help). See and use a friend's DanteVera PC to help them, over Tailscale
- Your friend always chooses Allow or Deny first (or "Always allow" for your PCs). While you're connected, a red bar
  at the top of their screen shows it, with a Stop button
- Encrypted, with each PC's key remembered; no passwords. Works in the app's window or your web browser
- The old Remote desktop switch is gone: it let anyone on your Tailscale in without asking. If it was on, it's
  turned off; Settings → Tailscale & Remote Help opens Remote Help instead

## Update 16 · one taskbar
- Fixed: sometimes two taskbars showed on one screen right after start-up. Only one can run now, and
  if a second one ever appears it is closed by itself within a few seconds

## Update 15 · DanteVera's own desktop icons
- A new desktop, made for DanteVera: icons on every screen. The main screen shows your Desktop folder;
  screen 2 shows the "Screen 2" folder inside it, and so on. Drag an icon to another screen to move it there.
- Works like Windows: F2 renames, Delete moves to the Trash, Enter opens, arrow keys, type a name to
  jump to it, Ctrl + A / C / X / V, drag a box to select several, right-click for more
- New windows always get the keyboard (the desktop only takes it while you're using it)
- Your icons stay where they were. Going back: Settings → Personalization → Windows → Desktop style → Classic

## Update 14 · tablet features
- Auto-rotate on tablets and 2-in-1s like the Surface Book: the screen, touch and pen turn with the
  device (Settings → System → Display, and Rotation lock in quick settings)
- On-screen keyboard: Keyboard in quick settings (loads by itself on PCs with a touch screen)

## Update 13 · snap layouts
- Super + Z: pick a layout (halves, two-thirds, thirds, quarters…) and a spot for the window you're using
- Super + arrows work like Windows: ← / → snap to a half, then ↑ / ↓ make it a quarter; the opposite
  arrow puts the window back to its old size

## Update 12 · Windows-style taskbar
- Open apps show as icons; a bar underneath means open, the bright one is the window you're using
- Pinned apps show a bar when they're open and switch to the open window instead of starting another
  (click again to minimize; with several windows, clicking goes through them)

## Update 11 · Task Manager
- Task Manager (Ctrl + Shift + Esc, or Start): your apps and background processes with CPU and memory,
  End task (closes it, and forces it after 3 seconds if it's frozen), live CPU / memory / disk / network
  graphs, and Startup apps you can turn on or off
- Apps you set to start on login (Discord, Steam…) now actually start when you sign in

## Update 10 · maximize like Windows
- Maximized windows (Firefox!) no longer sit behind everything and keep the keyboard: maximize now
  makes an ordinary big window, so clicking another window brings it forward and gives it the keyboard.
  The app's own maximize button, double-clicking its title and Super + ↑ / ↓ all work this way.
- Alt + drag moves any window by grabbing it anywhere (Super + drag still works)
- dantevera-report: a short desktop report to send when something looks wrong

## Update 9 · power button, keyboard, a taskbar that stays
- Power button: press to lock, hold for 5 seconds to shut down (after a restart)
- Login screen: the on-screen keyboard only appears when you press the ⌨ key (bottom right)
- The taskbar comes back by itself if it closes, and a simple taskbar is shown if your bar settings can't load
- DanteVera updates now install by themselves (daily, in the background, after a snapshot) when
  automatic updates are on in Settings → Update
- Fixed: updates that stopped halfway now finish; Settings → Accounts and the welcome no longer fail to open
  on some PCs; Default apps shows a message instead of failing

## Update 8 · windows behave like Windows
- Click a window to focus it; the window you click or Alt+Tab to comes to the front
- Every window floats in floating mode, so nothing gets stuck behind (Firefox included)
- Minimize, maximize and close buttons on apps with their own title bar (Firefox, Files, Terminal,
  the DanteVera apps), and you can drag them by the title bar
- Click an open app on the taskbar to minimize it, click again to bring it back
- Power screen: Restart into Windows on dual-boot PCs

## Update 7 · right-click and updates that fix themselves
- Right-click text in any DanteVera app for Cut, Copy, Paste and Select all
- The terminal is now Xfce Terminal in DanteVera colors: right-click for Copy and Paste
  (Ctrl+Shift+C / Ctrl+Shift+V also work). foot stays as the backup.
- If a PC's update source is missing, the taskbar shows UPD ! and Settings → Update turns it back on in one click
- The login screen starts in DanteVera's desktop even when other desktops are installed
- Settings → Background lists DanteVera's pictures first

## Update 6 · Wi-Fi in quick settings, backups
- Quick settings: the arrow on the Wi-Fi tile lists networks right there; tap one, type the password, done
- Start search finds settings too: type "wifi", "brightness" or "wallpaper"
- Settings → System → Backup: copies of your files to a USB drive, another PC or Google Drive (Déjà Dup),
  automatic if you like, with Restore
- Hotel, café and airport Wi-Fi: a notification opens the sign-in page when the network asks for it

## Update 5 · easier installs and Wi-Fi
- Install DanteVera now looks at your drives and picks the simplest safe way (an empty drive, the free
  space next to Windows, alongside Windows, or how to make room when BitLocker is on), then opens the
  installer already set to it, with the steps beside it. Manual partitioning is still there.
- No more "EFI partition too small" warning: Windows' own EFI partition is used as it is
- USB Wi-Fi: adapters that start in "driver CD" mode switch automatically; more Wi-Fi firmware on the USB stick
- Wi-Fi doctor: Settings → Wi-Fi (and a notification at login) explains why an adapter isn't working,
  with a one-click fix (for example, the newer kernel some Realtek USB adapters need)
- Surface support: one click in Settings → System → Drivers & hardware (or the welcome) installs the
  linux-surface kernel for touch, pen and cameras; on a Surface Book, the screen detach button too

## Update 4 · everyday polish
- Lock screen PIN (Settings → Accounts → Sign-in options): unlocks the lock screen only; 5 wrong tries and
  only your password works for 15 minutes
- New lock screen and login screen: clock at the top, your tile in the middle, readable on high-resolution screens
- Quick settings (Super + N, or click Wi-Fi, volume or battery): big toggles, volume and brightness sliders,
  what's playing, notifications
- Power screen (Super + X, or PWR on the taskbar), with Update and restart when updates are waiting
- Volume and brightness keys show a small pop-up; battery level on the taskbar
- The Store replaces Get apps and the separate app store: popular picks plus search across all of Flathub
- Files, dialogs and other GTK apps match DanteVera's colors and follow your accent color
- First login is now a step-by-step welcome: Wi-Fi, look, PIN, safety, apps

## Update 3 · Settings
- New Settings app (Super + I), laid out like Windows Settings, with search
- Display: size, resolution, refresh rate, rotation, brightness, night light, with a 15-second undo
- Sound, Bluetooth pairing, Wi-Fi with passwords, airplane mode, power mode, screen and sleep timers
- Wallpaper, accent color, taskbar, window style, installed apps, default apps
- Time zone, keyboard layout, mouse and touchpad, text size, pointer size, reduce motion
- Device name, specs, storage and clean-up, firewall, snapshots, updates and what's new

## Update 2 · Windows-style desktop
- Start menu: tap Super (or click START) for all apps A–Z, pinned tiles, search, places and power
- Floating windows by default, with snapping (Super + arrows), maximize and minimize
- Pin apps to the taskbar; taskbar on top or bottom
- Display size is automatic for your screen (no more tiny text on high-resolution laptops),
  adjustable in Setup → Desktop
- Setup → Desktop: window style, display size, taskbar, Start key, desktop icons, optional title bars
- Installing works without internet (the boot loader packages are on the USB stick)

## Update 1 · tactile motion and optimizations
- Windows, panels and menus arrive fast and settle; keys sink when pressed everywhere
- Lighter effects automatically in VMs and on PCs without a graphics card
- Lighter top-bar polling, zram tuning, log size cap, faster startup
- Vera frees model memory sooner on smaller PCs

## 1.0 · first release
- Lab Instrument desktop on Hyprland, Vera, Glove Studio, Flash Station, Setup, Get apps,
  gaming, snapshots, dual boot, and signed updates from GitHub
