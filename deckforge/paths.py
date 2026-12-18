"""Where deckforge keeps things. Everything is per user; nothing needs root."""
from __future__ import annotations

import os
from pathlib import Path

HOME = Path.home()
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
XDG_DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/deckforge-{os.getuid()}")

CONF = XDG_CONFIG / "deckforge"
LAYOUT = CONF / "layout.json"             # grid, pages and tiles per device and orientation
LOOK = CONF / "look.json"                 # follow swayforge/hyprforge, or your own colours and font
PREFS = CONF / "prefs.json"               # screensaver, second screen, clock …
DEVICES = CONF / "devices"                # one file per device: name, what setup changed, display settings
PIN = CONF / "pin.json"                   # editing on the device itself needs this PIN
OLD_BUTTONS = CONF / "buttons.json"       # deckforge 1 – taken over into the layout once

DATA = XDG_DATA / "deckforge"
APK = DATA / "deckforge.apk"              # the Android app (downloaded by install.sh, or built)
CACHE = DATA / "cache"                    # AVNC for the second screen
SOUNDS = DATA / "sounds"                  # the soundboard: drop .mp3/.ogg/.wav/.flac files here
APP = DATA / "app"                        # the installed copy (install.sh); version.json says which commit
SRC = DATA / "src"                        # where updates clone to when the installing copy is gone
UPDATE_LOG = DATA / "update.log"          # the last update's output
UPDATE_RESULT = DATA / "update.result"    # its exit code, written when it is done
UPDATE_PID = RUNTIME / "deckforge-update.pid"
# hyprforge first: after switching from swayforge both may exist, the newer one wins (see look.py)
PALETTES = {"hyprforge": XDG_DATA / "hyprforge/generated/palette.json",
            "swayforge": XDG_DATA / "swayforge/generated/palette.json"}

PKG = Path(__file__).resolve().parent
WEB = PKG / "web"
DEBLOAT = PKG / "data/debloat.json"
DEFAULT_BUTTONS = PKG / "data/buttons.json"

DECK_PORT = int(os.environ.get("DECKFORGE_PORT", 8765))           # the device reaches this one (adb reverse)
PC_PORT = int(os.environ.get("DECKFORGE_PC_PORT", DECK_PORT + 1))  # the PC app only – never forwarded
TOKEN = RUNTIME / "deckforge-pc.token"
REPO = "Diesumpfeule/deckforge"
APK_URL = f"https://github.com/{REPO}/releases/download/latest/deckforge.apk"
