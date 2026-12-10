#!/bin/bash
# Builds dist/Hanpaper/ and dist/Hanpaper-linux-<arch>.tar.gz (and .AppImage if appimagetool is on PATH).
#   bash packaging/build_linux.sh
#
# Environment variables:
#   PYTHON               Python binary to use (default: python3)
#   HANPAPER_LINUX_GUI   qt (default, self-contained PySide6 WebEngine) or gtk (uses system WebKitGTK)
set -e
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
GUI=${HANPAPER_LINUX_GUI:-qt}
ARCH=$(uname -m)
case "$ARCH" in
  x86_64|amd64) ARCH="x86_64" ;;
  aarch64|arm64) ARCH="aarch64" ;;
esac

[ -d .venv ] || "$PY" -m venv .venv
. .venv/bin/activate
if [ "$GUI" = "qt" ]; then
  pip install -q -r requirements.txt pyinstaller Pillow qtpy PySide6
else
  pip install -q -r requirements.txt pyinstaller Pillow
fi

python packaging/make_icon.py
HANPAPER_LINUX_GUI="$GUI" python -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging/hanpaper.spec

cp packaging/hanpaper.png dist/Hanpaper/hanpaper.png
cp packaging/hanpaper.desktop dist/Hanpaper/hanpaper.desktop
cat > dist/Hanpaper/install-desktop.sh <<'EOF'
#!/bin/sh
# Install a desktop launcher for the current user (no root needed).
set -e
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APP_DIR"
sed -e "s|^Exec=.*|Exec=\"$DIR/Hanpaper\"|" \
    -e "s|^Icon=.*|Icon=$DIR/hanpaper.png|" \
    "$DIR/hanpaper.desktop" > "$APP_DIR/hanpaper.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APP_DIR" || true
echo "Installed launcher to $APP_DIR/hanpaper.desktop"
EOF
chmod +x dist/Hanpaper/install-desktop.sh

TAR="dist/Hanpaper-linux-${ARCH}.tar.gz"
rm -f "$TAR"
tar -czf "$TAR" -C dist Hanpaper

if command -v appimagetool >/dev/null 2>&1; then
  APPDIR="dist/Hanpaper.AppDir"
  rm -rf "$APPDIR"
  mkdir -p "$APPDIR/usr/bin"
  cp -a dist/Hanpaper/. "$APPDIR/usr/bin/"
  cp packaging/hanpaper.desktop "$APPDIR/hanpaper.desktop"
  cp packaging/hanpaper.png "$APPDIR/hanpaper.png"
  ln -sf hanpaper.png "$APPDIR/.DirIcon"
  cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE=$(dirname "$(readlink -f "$0")")
exec "$HERE/usr/bin/Hanpaper" "$@"
EOF
  chmod +x "$APPDIR/AppRun"
  appimagetool "$APPDIR" "dist/Hanpaper-linux-${ARCH}.AppImage"
fi

echo "Done: dist/Hanpaper, $TAR"
