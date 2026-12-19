#!/bin/sh
# Builds typist_<version>_all.deb. Needs dpkg-deb (on every Debian/Ubuntu/Mint system).
# Usage: sh build-deb.sh [version]
set -e
cd "$(dirname "$0")"
VERSION="${1:-1.0.2}"
OUT="$(pwd)/typist_${VERSION}_all.deb"
ROOT="$(mktemp -d)"
chmod 755 "$ROOT"
trap 'rm -rf "$ROOT"' EXIT

install -Dm755 typist.py "$ROOT/usr/share/typist/typist.py"
install -Dm644 typist.svg "$ROOT/usr/share/typist/typist.svg"
install -Dm644 typist.svg "$ROOT/usr/share/icons/hicolor/scalable/apps/typist.svg"
# PNG sizes too, for menus and docks that don't use the SVG.
if command -v rsvg-convert >/dev/null 2>&1; then
  for size in 16 24 32 48 64 128 256; do
    mkdir -p "$ROOT/usr/share/icons/hicolor/${size}x${size}/apps"
    rsvg-convert -w $size -h $size typist.svg -o "$ROOT/usr/share/icons/hicolor/${size}x${size}/apps/typist.png"
  done
fi
install -Dm644 LICENSE "$ROOT/usr/share/doc/typist/copyright"

mkdir -p "$ROOT/usr/bin"
cat > "$ROOT/usr/bin/typist" <<'SH'
#!/bin/sh
exec /usr/bin/python3 /usr/share/typist/typist.py "$@"
SH
chmod 755 "$ROOT/usr/bin/typist"

mkdir -p "$ROOT/usr/share/applications"
cat > "$ROOT/usr/share/applications/typist.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Typist
Comment=Types out text where pasting is blocked
Exec=typist
Icon=/usr/share/typist/typist.svg
StartupWMClass=typist
Terminal=false
Categories=Utility;
Keywords=type;paste;keyboard;autotype;
DESKTOP

mkdir -p "$ROOT/DEBIAN"
cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: typist
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-gtk-3.0, xdotool
Maintainer: sebastian-belmont <sebastian-belmont@users.noreply.github.com>
Homepage: https://github.com/sebastian-belmont/Typist
Description: Types out text as real keystrokes
 For places that block pasting. Paste your text in, press Start,
 click where you want it, and Typist types it out key by key.
 Human-like rhythm, optional corrected typos, Esc to pause.
 Needs an X11 session.
CONTROL

dpkg-deb --root-owner-group --build "$ROOT" "$OUT" >/dev/null
echo "Built $OUT"
