#!/usr/bin/env bash
# Install Hanpaper from this source tree for the current user on Linux:
# a venv, a `hanpaper` command in ~/.local/bin, and an app launcher entry with its icon.
#
#   bash packaging/install_linux.sh            install (or update after git pull)
#   bash packaging/install_linux.sh --uninstall
#
# Needs: python 3.10+, PyGObject and WebKitGTK 4.1 from the system
#   Arch: sudo pacman -S python-gobject webkit2gtk-4.1
#   Debian/Ubuntu: sudo apt install python3-gi gir1.2-webkit2-4.1 python3-venv
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="${XDG_BIN_HOME:-$HOME/.local/bin}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$DATA/applications"
ICON="$DATA/icons/hicolor/256x256/apps/hanpaper.png"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$BIN/hanpaper" "$APPS/hanpaper.desktop" "$ICON"
    update-desktop-database "$APPS" 2>/dev/null || true
    gtk-update-icon-cache -q "$DATA/icons/hicolor" 2>/dev/null || true
    echo "removed launcher (the venv in $ROOT/.venv and your papers in $DATA/Hanpaper are kept)"
    exit 0
fi

python3 -c 'import gi; gi.require_version("WebKit2", "4.1")' 2>/dev/null || {
    echo "PyGObject / WebKitGTK 4.1 not found. Arch: sudo pacman -S python-gobject webkit2gtk-4.1" >&2
    exit 1
}

# system site packages so the venv sees PyGObject (gi), which pip cannot build without dev headers.
# A venv that cannot import gi (made without them, or left behind by a Python upgrade) is made again.
if ! "$ROOT/.venv/bin/python" -c 'import gi; gi.require_version("WebKit2", "4.1")' 2>/dev/null; then
    rm -rf "$ROOT/.venv"
    python3 -m venv --system-site-packages "$ROOT/.venv"
fi
"$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt"

mkdir -p "$BIN" "$APPS" "$(dirname "$ICON")"
cat > "$BIN/hanpaper" <<EOF
#!/bin/sh
exec "$ROOT/.venv/bin/python" "$ROOT/hanpaper/app.py" "\$@"
EOF
chmod +x "$BIN/hanpaper"

install -m 644 "$ROOT/site/assets/icon.png" "$ICON"

cat > "$APPS/hanpaper.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Hanpaper
Name[ko]=한페이퍼
GenericName=Paper Translator
GenericName[ko]=논문 번역기
Comment=Translate English papers into Korean, keeping the layout
Comment[ko]=영어 논문을 레이아웃 그대로 한글 논문으로
Exec="$BIN/hanpaper"
Icon=hanpaper
Terminal=false
Categories=Office;
Keywords=paper;pdf;translate;latex;논문;번역;
StartupWMClass=hanpaper
StartupNotify=true
EOF

update-desktop-database "$APPS" 2>/dev/null || true
gtk-update-icon-cache -q "$DATA/icons/hicolor" 2>/dev/null || true
echo "installed: run 'hanpaper' or pick 한페이퍼 in the app launcher"
