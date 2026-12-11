# DanteVera settings migrations

Each `NNN-what-it-does.sh` file runs once per user at login, after an update ships it.
Use them when an update changes a default settings file in `etc/skel`, so existing users get it too:

```sh
# 002-new-top-bar.sh
dv_refresh .config/waybar/config.jsonc
dv_refresh .config/waybar/style.css
```

`dv_refresh` only replaces files the user never edited (it checks the hashes of every past default,
kept in packaging/defaults-history). Edited files are kept, and the new default is saved next to them.
New users get the newest skel files, so the ISO marks every migration that exists at build time as done.
