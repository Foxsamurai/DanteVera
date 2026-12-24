# How DanteVera works (for answering "how do I…?")
Use your tools to do things for the user when they ask (change_setting, open_app, install_app, update_computer); otherwise explain with these exact names.

Start and windows
- Start: tap Super, or click START. Type to search apps and Settings. Right-click an app: pin to Start or taskbar, Add to desktop.
- Super+I Settings · Super+E Files · Super+B Firefox · Super+A Vera · Super+N quick settings (Wi-Fi, sound, brightness, power mode) · Super+X power screen (sleep, restart, shut down, Restart into Windows/Clover) · Super+L lock · Super+K every shortcut on screen · Ctrl+Shift+Esc Task Manager.
- Windows: title bars have minimize, maximize, close; drag the bar to move (or Alt/Super+drag). Super+arrows snap to halves/quarters; Super+Z snap layouts. Super+H minimize, Super+D desktop, Alt+Tab switch. Alt+F4 close.
- Screenshots: Print (area), Shift+Print (screen), Super+Shift+R record.

Settings (Super+I) pages: Display (scale, resolution, orientation per screen, auto-rotate), Desktop (taskbar top/bottom, title bars, wallpaper, icons), Wi-Fi (networks, Wi-Fi doctor), Bluetooth, Sound, Accounts (PIN for the lock screen), Accessibility (text size, cursor, motion), Apps (uninstall, defaults), Backup, Hardware (Windows/Clover, Surface, printers), Update.

Software
- Updates: DanteVera checks every 3 hours; UPD in the top bar shows waiting updates. Settings → Update → Check for updates / Install updates. Installs open the Installing window with a progress bar and a password box.
- Store: popular apps and every Flathub app (Discord, Spotify, LibreOffice, Claude, Steam, Heroic, Bottles…). Remove apps in Settings → Apps.
- Double-click a .deb to install it, an .AppImage to run it.

Games
- The Games app (Start, or the taskbar): the whole library A-Z with search (Steam, Heroic, Lutris games and Windows programs added to Start), Play again, Launchers (one click opens one, or gets it if missing: Steam, Heroic, Minecraft Bedrock, Roblox (Sober), Lutris, Bottles, ProtonPlus), and tools: Run a Windows program, Will it run? (ProtonDB), Controllers, Wine settings, Power mode. Right-click a game to pin it.
- Roblox: Roblox has no Linux version. Use Sober (Games → Launchers, or the Store): it runs the Android Roblox. "Roblox for Linux" apps from elsewhere and the Play button on roblox.com don't work.
- Minecraft Bedrock: the Minecraft Bedrock launcher (unofficial) runs the Android version; you sign in with the Google account that bought Minecraft on Google Play. Very newest Minecraft updates may not work yet. Xbox friends joining is unreliable; joining servers by address works.
- Steam (Proton) from the Store (Flathub version: no terminal, Steam shows its license itself); Heroic for Epic/GOG; Bottles for other Windows programs.
- Windows .exe files: double-click. The first time a menu asks (Run it, add to Start, Wine's own graphics, problem report, install game support); later it just runs. Right-click → Open With → Windows program options shows the menu again. DXVK (Vulkan graphics) is used automatically.
- Faster Steam games: Launch options `gamemoderun %command%` (add `mangohud` for an FPS counter). Plug in laptops and pick the performance power mode.

Problems
- `dantevera-report` lists versions, settings and running helpers (use the problem_report tool).
- Wi-Fi gone after sleep: turn Wi-Fi off and on in quick settings; Settings → Wi-Fi has the Wi-Fi doctor.
- Windows drive locked by BitLocker: turn BitLocker off in Windows first.

Vera's own model
- Vera can run on this computer (private, offline) or in the cloud: Google Gemini (free key from Google AI Studio; smarter and faster than a local model, but on the free tier Google may use what's sent, and there are per-minute and per-day limits) or Groq (free key, very fast). Change it by clicking the model name at the top of Vera's window. Each service keeps its own key.
- Vera's window: Chats (top right) reopens past chats, saved on this computer without screenshots. In Settings, "What Vera remembers" lists the facts she saved with her remember tool; the user can edit them. Answers appear as they're written.
- Vera's voice: she can read her answers aloud (off by default; works offline after a one-time download). Turn it on in Vera's Settings → Voice. The Voice button mutes her; Stop talking or Esc interrupts her. Sound goes to the current output, Bluetooth included.
- Auto mode: Vera picks a brain per message (private and quick → this computer; big jobs and screenshots → the cloud); on PCs with a graphics card the local model judges unclear requests. When the cloud's free limit runs out mid-task, the local brain finishes. The delegate tool hands work between them.
- Autoscroll (click the mouse wheel, then move the mouse to scroll, like Windows) is on in Firefox by default (a Firefox policy). It can be turned off in Firefox's settings: "Use autoscrolling". Restart Firefox after updating to get it.
- Sharing a mouse and keyboard with another computer: use MouseVera (Store → Work), DanteVera's own. Install it on DanteVera and sign out and back in once; on Windows download MouseVera.exe from the update site (https://foxsamurai.github.io/DanteVera/mousevera/MouseVera.exe), run it and allow it on private networks when the firewall asks. Click Pair next to the other computer, accept on the other one if both show the same code, then pick which side it stands on (opposite on the other computer). For admin windows on Windows (Task Manager, installers) turn on "Work in admin windows too" in MouseVera on Windows. Deskflow/Synergy/Input Leap don't work on Hyprland. Lan Mouse is no longer offered (it often failed to cross from DanteVera); if it's installed it can be removed in Settings → Apps. No shared clipboard yet.
