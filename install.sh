#!/usr/bin/env bash
# deckforge – one command for everything on the PC side:
#   missing packages, the app in ~/.local/share/deckforge, the `deckforge` command, a menu entry,
#   start with Sway/Hyprland, and the Android app (downloaded – no Android SDK needed).
# Then plug the phone/tablet in: the deckforge window offers to set it up.
#
#   ./install.sh            install or update
#   ./install.sh --no-deps  skip the package check
#   ./install.sh --update   no questions, no new window (what "Update" in the deckforge app runs)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$HOME/.local/share/deckforge/app"
DATA="$HOME/.local/share/deckforge"
BIN="$HOME/.local/bin/deckforge"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
APK_URL="https://github.com/Diesumpfeule/deckforge/releases/download/latest/deckforge.apk"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
fail() { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }
DEPS=1 UPDATE=0
for a in "$@"; do
  case "$a" in --no-deps) DEPS=0 ;; --update) UPDATE=1 ;; *) fail "Unknown option: $a" ;; esac
done
[ "$(id -u)" -ne 0 ] || fail "Please run as your normal user – sudo is asked for when needed."
command -v python3 >/dev/null || fail "python3 is needed."

if [ "$DEPS" -eq 1 ]; then
  # adb · btop+tmux (btop page) · cava (visualizer) · playerctl/wpctl (media) · wayvnc (second screen)
  # wtype (key buttons) · GTK/WebKit (the window) · pw-play/pactl (soundboard, its microphone)
  PKGS=(android-tools tmux btop cava playerctl wireplumber wayvnc wtype fontconfig python3-gobject webkitgtk6.0
        pipewire-utils pulseaudio-utils)
  if command -v dnf >/dev/null; then
    MISSING=()
    for p in "${PKGS[@]}"; do rpm -q "$p" >/dev/null 2>&1 || MISSING+=("$p"); done
    if [ ${#MISSING[@]} -gt 0 ]; then
      bold "Installing what's missing: ${MISSING[*]}"
      if [ "$UPDATE" -eq 1 ] && ! sudo -n true 2>/dev/null; then
        echo "  can't ask for your password here – run ./install.sh in a terminal once to add them"
      else
        sudo dnf install -y --skip-unavailable "${MISSING[@]}" || echo "  some packages could not be installed – the rest works"
      fi
    fi
  else
    echo "Not Fedora: please install these yourself: ${PKGS[*]} (names differ per distribution)"
  fi
fi

bold "Copying deckforge to $APP …"
NEW="$APP.new"
rm -rf "$NEW" && mkdir -p "$NEW" "$(dirname "$BIN")"
cp -r "$HERE/deckforge" "$NEW/"
find "$NEW" -name __pycache__ -prune -exec rm -rf {} +
python3 -m compileall -q "$NEW" >/dev/null || { rm -rf "$NEW"; fail "Syntax error in the new version – the installed one is unchanged."; }
commit="$(git -C "$HERE" rev-parse HEAD 2>/dev/null || echo unknown)"
date="$(git -C "$HERE" log -1 --format=%cs 2>/dev/null || date +%F)"
printf '{"commit": "%s", "date": "%s", "source": "%s"}\n' "$commit" "$date" "$HERE" > "$NEW/version.json"
rm -rf "$APP.old"; [ -d "$APP" ] && mv "$APP" "$APP.old"; mv "$NEW" "$APP"; rm -rf "$APP.old"

cat > "$BIN" <<EOF
#!/bin/sh
export PYTHONPATH="$APP\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m deckforge "\$@"
EOF
chmod +x "$BIN"

mkdir -p "$DATA" "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/deckforge.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=deckforge
Comment=Phone or tablet as stream deck, monitor and second screen
Exec=$BIN app
Icon=phone
Terminal=false
Categories=Utility;Settings;
EOF

bold "Starting with your session …"
SWAY="$CONF/sway/custom.conf"
if [ -d "$CONF/sway" ]; then
  touch "$SWAY"
  sed -i '/^exec .*\.local\/bin\/deckforge\( serve\)\?$/d' "$SWAY"           # deckforge 1's line too
  grep -q 'deckforge serve' "$SWAY" || printf '\n# deckforge: phone/tablet deck\nexec %s serve\n' "$BIN" >> "$SWAY"
  echo "  Sway: $SWAY"
fi
HYPR="$CONF/hypr"
if [ -d "$HYPR" ]; then
  LUA=""
  [ -f "$HYPR/custom.lua" ] && LUA="$HYPR/custom.lua"                     # hyprforge
  [ -z "$LUA" ] && [ -f "$HYPR/hyprland.lua" ] && LUA="$HYPR/hyprland.lua"
  if [ -n "$LUA" ]; then
    grep -q 'deckforge serve' "$LUA" || printf '\n-- deckforge: phone/tablet deck\nhl.on("hyprland.start", function() hl.exec_cmd("%s serve") end)\n' "$BIN" >> "$LUA"
    echo "  Hyprland: $LUA"
  elif [ -f "$HYPR/hyprland.conf" ]; then
    grep -q 'deckforge serve' "$HYPR/hyprland.conf" || printf '\n# deckforge: phone/tablet deck\nexec-once = %s serve\n' "$BIN" >> "$HYPR/hyprland.conf"
    echo "  Hyprland: $HYPR/hyprland.conf"
  fi
fi

bold "The Android app …"
if curl -fsSL --max-time 120 -o "$DATA/deckforge.apk.part" "$APK_URL"; then
  mv "$DATA/deckforge.apk.part" "$DATA/deckforge.apk"; echo "  downloaded – Set up puts it on the device"
else
  rm -f "$DATA/deckforge.apk.part"
  echo "  not downloaded now (offline?) – Set up tries again, or build it: android/build.sh && cp android/build/deckforge.apk $DATA/"
fi

if [ "$UPDATE" -eq 1 ]; then
  if pgrep -f 'python3 -m deckforge serve' >/dev/null; then
    pkill -f 'python3 -m deckforge serve' || true
    sleep 0.5
    setsid -f "$BIN" serve >/dev/null 2>&1
    echo "  server restarted – open windows and devices load the new version"
  fi
  bold "Done – deckforge is updated (${commit:0:7})."
elif [ -n "${SWAYSOCK:-}${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
  pkill -f 'python3 .*deckforge.py' 2>/dev/null || true                     # deckforge 1
  pkill -f 'python3 -m deckforge serve' 2>/dev/null || true
  sleep 0.5
  setsid -f "$BIN" serve >/dev/null 2>&1
  sleep 1
  setsid -f "$BIN" app >/dev/null 2>&1 || true
  bold "Done – the deckforge window is opening. Plug your phone/tablet in (USB debugging on)."
else
  bold "Done – log in to Sway/Hyprland (or run: deckforge serve &), then open deckforge."
fi
