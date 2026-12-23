#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_MENU_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor"

mkdir -p "$APP_MENU_DIR" "$ICON_DIR/128x128/apps" "$ICON_DIR/scalable/apps"
cp "$APP_DIR/yt-lite.png" "$ICON_DIR/128x128/apps/yt-lite.png"
cp "$APP_DIR/yt-lite.svg" "$ICON_DIR/scalable/apps/yt-lite.svg"

cat > "$APP_MENU_DIR/yt-lite.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=YT-Lite
Comment=YouTube ultraleve com yt-dlp e mpv (GTK3)
Exec=$APP_DIR/run-desktop.sh
Icon=$ICON_DIR/128x128/apps/yt-lite.png
Terminal=false
Categories=AudioVideo;Video;
StartupWMClass=YT-Lite
EOF
chmod +x "$APP_MENU_DIR/yt-lite.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APP_MENU_DIR" 2>/dev/null || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$ICON_DIR" 2>/dev/null || true
fi

echo "Atalho instalado em $APP_MENU_DIR/yt-lite.desktop"
