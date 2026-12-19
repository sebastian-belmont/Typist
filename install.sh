#!/bin/sh
# Installs Typist for the current user and adds it to the app menu.
set -e
cd "$(dirname "$0")"
sudo apt install -y xdotool python3-gi gir1.2-gtk-3.0
D="$HOME/.local/share"
mkdir -p "$D/typist" "$D/applications" "$D/icons/hicolor/scalable/apps"
cp typist.py typist.svg uninstall.sh "$D/typist/"
cp typist.svg "$D/icons/hicolor/scalable/apps/typist.svg"
chmod +x "$D/typist/typist.py"
cat > "$D/applications/typist.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Typist
Comment=Types out text where pasting is blocked
Exec=/usr/bin/python3 $D/typist/typist.py
Icon=typist
StartupWMClass=typist
Terminal=false
Categories=Utility;
DESKTOP
# Refresh the menu so it picks up the icon straight away (fine if these are missing).
gtk-update-icon-cache -f -t "$D/icons/hicolor" >/dev/null 2>&1 || true
update-desktop-database "$D/applications" >/dev/null 2>&1 || true
echo "Installed. Find Typist in your app menu under Accessories."
