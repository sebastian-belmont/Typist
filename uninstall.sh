#!/bin/sh
# Removes Typist and its saved settings. Leaves xdotool installed.
# Also installed as ~/.local/share/typist/uninstall.sh, so it works after
# the download is deleted.
D="$HOME/.local/share"
rm -f "$D/applications/typist.desktop" "$D/icons/hicolor/scalable/apps/typist.svg"
rm -rf "$HOME/.config/typist"
# Refresh the menu so the entry disappears straight away (fine if these are missing).
gtk-update-icon-cache -f -t "$D/icons/hicolor" >/dev/null 2>&1 || true
update-desktop-database "$D/applications" >/dev/null 2>&1 || true
echo "Typist removed."
rm -rf "$D/typist"
