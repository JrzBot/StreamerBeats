#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_HOME="$HOME/.local/share/streamerbeats"
ICON_HOME="$HOME/.local/share/icons/hicolor/512x512/apps"
DESKTOP_HOME="$HOME/.local/share/applications"

if [[ ! -f "$ROOT/app/streamerbeats.py" ]]; then
  echo "ERROR: app/streamerbeats.py was not found next to install.sh" >&2
  exit 1
fi
if [[ ! -f "$ROOT/assets/streamerbeats.png" ]]; then
  echo "ERROR: assets/streamerbeats.png was not found next to install.sh" >&2
  exit 1
fi

python3 - <<'PY'
try:
    import PySide6
    from PySide6.QtWebEngineWidgets import QWebEngineView
except Exception as exc:
    raise SystemExit(f"Missing Python dependency: PySide6 with QtWebEngine ({exc})")
PY

command -v secret-tool >/dev/null 2>&1 || {
  echo "ERROR: secret-tool is required for secure Cider token storage." >&2
  exit 1
}

mkdir -p "$APP_HOME" "$ICON_HOME" "$DESKTOP_HOME"
install -m 755 "$ROOT/app/streamerbeats.py" "$APP_HOME/streamerbeats.py"

if [[ -d "$ROOT/overlays" ]]; then
  rm -rf "$APP_HOME/overlays"
  cp -a "$ROOT/overlays" "$APP_HOME/overlays"
fi

install -m 644 "$ROOT/assets/streamerbeats.png" "$ICON_HOME/streamerbeats.png"

cat > "$DESKTOP_HOME/streamerbeats.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=StreamerBeats
Comment=Music requests, playback control, and stream integration
Exec=/usr/bin/python3 $APP_HOME/streamerbeats.py
Icon=streamerbeats
Terminal=false
Categories=AudioVideo;Audio;
StartupNotify=true
DESKTOP
chmod 644 "$DESKTOP_HOME/streamerbeats.desktop"

command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 >/dev/null 2>&1 || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

echo
echo "StreamerBeats installed successfully."
echo "Launch it from your application menu and configure the Cider token in Settings."
echo "Firebot integration files are in: $ROOT/integrations/firebot"
