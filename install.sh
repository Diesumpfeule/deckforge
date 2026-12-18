#!/usr/bin/env bash
# deckforge – installs to ~/.local/share/deckforge/app, the command to ~/.local/bin,
# and starts it with Sway through ~/.config/sway/custom.conf.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$HOME/.local/share/deckforge/app"
BIN="$HOME/.local/bin/deckforge"
SWAY="$HOME/.config/sway/custom.conf"

for cmd in python3 adb tmux btop playerctl wpctl; do
  command -v "$cmd" >/dev/null || echo "warning: $cmd is missing"
done

mkdir -p "$APP" "$(dirname "$BIN")"
cp "$HERE/deckforge.py" "$HERE/index.html" "$HERE/deckforge.toml" "$APP/"
printf '#!/bin/sh\nexec python3 "%s/deckforge.py" "$@"\n' "$APP" > "$BIN"
chmod +x "$BIN"

grep -qs 'exec .*deckforge' "$SWAY" || printf '\n# deckforge: phone stream deck\nexec %s\n' "$BIN" >> "$SWAY"
echo "installed – edit the buttons on the phone (pencil, PIN-protected)"
