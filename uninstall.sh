#!/usr/bin/env bash
set -euo pipefail

APP_HOME="$HOME/.local/share/streamerbeats"
ICON="$HOME/.local/share/icons/hicolor/512x512/apps/streamerbeats.png"
DESKTOP="$HOME/.local/share/applications/streamerbeats.desktop"

rm -f "$DESKTOP" "$ICON"

if [[ -d "$APP_HOME" ]]; then
  rm -f "$APP_HOME/streamerbeats.py"
  echo "StreamerBeats application removed."
  echo "Preserved user data and settings in: $APP_HOME"
else
  echo "StreamerBeats application directory was not present."
fi

command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 >/dev/null 2>&1 || true
