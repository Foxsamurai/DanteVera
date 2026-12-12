# Update 18: .exe files open through DanteVera's "Run Windows program?" box again (it offers the
# faster DXVK game graphics), even if Wine was picked by hand in "Open with" before.
for f in "${XDG_CONFIG_HOME:-$HOME/.config}/mimeapps.list" "$HOME/.local/share/applications/mimeapps.list"; do
    [ -f "$f" ] || continue
    sed -i -E 's#^(application/(x-ms-dos-executable|x-msdownload|x-msi|x-ms-shortcut|vnd\.microsoft\.portable-executable|x-msdos-program))=wine[^;]*\.desktop;?#\1=dantevera-windows-run.desktop;#' "$f" || true
done
