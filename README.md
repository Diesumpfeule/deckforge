# deckforge

Turn an old Android phone or tablet into a **stream deck, system monitor and second screen** for your Linux PC – over USB, nothing on the network.

> ⚠ **Proof of concept, written by Claude (AI) – no warranty, use at your own risk.** See [Disclaimer](#disclaimer).

- **PC app with a window**: set up devices, edit the layout, pick the look.
- **One-click device setup over adb**: debloat, save power, display settings, deckforge as the start app – every step can be undone.
- **Free tile layout**: buttons and widgets on a grid you choose, several pages, an own layout per device and per orientation.
- **Line icons in your theme's colours** ([Lucide](https://lucide.dev), ~2000 icons) – picked automatically from what a button does.
- **Soundboard** with your own MP3s – also **into your microphone**, so Discord, games and calls hear it.
- **Wallpaper** behind the pages, see-through tiles, labels, icon size, border, shadow, gloss.
- **Looks like your desktop**: follows the [swayforge](https://github.com/Diesumpfeule/swayforge) / [hyprforge](https://github.com/Diesumpfeule/hyprforge) theme *and* its bar layout style – or pick a theme, colours and font yourself.
- **Second screen**: the phone/tablet becomes an extra monitor of Sway or Hyprland (wayvnc + AVNC over USB).

## Install

Fedora with Sway or Hyprland:

```bash
git clone https://github.com/Diesumpfeule/deckforge && cd deckforge && ./install.sh
```

This one command installs the missing packages, the `deckforge` command, a menu entry, the autostart for Sway/Hyprland and downloads the Android app (built by CI – no Android SDK needed).

## Updates

**Settings → Updates** in the PC app shows the installed version (with a name like swayforge's, e.g. “Silver Otter”) and checks GitHub; ⬆ next to *Settings* means there is a new one. **Update now** pulls the newest version into the folder you installed from – your own changes there are kept with `git stash` – runs `install.sh --update` and restarts deckforge. Open windows and the devices reload by themselves; a newer Android app is put on the devices over USB. New packages need your password once: then run `./install.sh` in a terminal.

Then on the device: enable **Developer options → USB debugging**, plug it in and allow this PC. The deckforge window shows the device and offers the setup.

## Setting up a device

When a new device appears, deckforge asks what it should do (each step is optional):

| Step | What it does |
|---|---|
| **Start app** | Installs the deckforge app and opens it whenever the device is plugged in |
| **Debloat** | Disables apps you pick (`pm disable-user`, nothing is uninstalled). Grouped: Samsung, Google, browsers, third-party, other enabled apps. deckforge and AVNC are always kept |
| **Save power** | Airplane mode, Wi-Fi, Bluetooth, NFC and location off, Samsung battery protection (85 %) |
| **Display** | No lock screen, screen timeout, brightness, no animations, dark mode, stay awake while charging off |

Every changed setting is journaled with its old value. **Undo** in the device card (or `deckforge restore SERIAL`) puts everything back and enables the apps again.

Per device you can also set the orientation, autostart, and the second-screen side, resolution, scale and frame rate.

## Layout

Open **Layout** in the PC app, or tap ✎ on the device (PIN protected, the first PIN you type is set).

- Grid of 1–12 × 1–12 cells, tiles of any size: drag to move, pull the corner to resize, click an empty cell to add.
- **Buttons**: start a program, window-manager command (`swaymsg`/`hyprctl`), press keys (`wtype`), media/volume, go to page, second screen on/off, screensaver, play a sound.
- **Widgets**: clock, now playing, volume, microphone, **volume slider** (output, microphone or soundboard), **soundboard**, CPU, GPU, memory, disks, network, btop, Matrix rain, visualizer (cava), text. Volume and microphone tiles: tap = mute, drag = louder/quieter.
- **Icons**: buttons get a line icon by themselves – from the command, its `.desktop` file (name, categories) and the label (Steam → gamepad, Discord → chat bubble, kitty → terminal …). **✨ Icons** does it for all buttons; in a button you can search all ~2000 icons or type an emoji. Old emoji icons are shown as matching line icons.
- Pages with their own names, navigation on any side or hidden, optional clock.
- One layout for all devices, or **own layout for a device**, each in landscape and portrait.
- Undo, reset to defaults, keyboard shortcuts (Delete, Ctrl+Z, Ctrl+S, arrows).

Stored in `~/.config/deckforge/layout.json`. An old `buttons.json` from deckforge 1 is taken over.

## Look

- **Like my desktop**: reads the newest `palette.json` of swayforge or hyprforge – colours, terminal colours, font, corner radius – and picks the tile style from the bar layout: modern/win11/touch → islands, glass/win7 → glass, win98 → Classic 98, winxp → Luna, wired → terminal, cathedral → gothic, dread → red glow, metalheart → chrome, the others → flat.
- **A theme I pick**: all 26 swayforge themes are built in.
- On top: tile style, single colours, font (any installed font), corner radius, gap, text size.
- **Icons and labels**: line icons or emoji, text below/above/beside the icon or none, icon size, line width.
- **Tiles**: how see-through they are (over the wallpaper), border width, shadow, gloss.
- **Wallpaper**: none, like your desktop (swayforge's/hyprforge's – the theme picture or your own), or a picture from `~/Pictures/Wallpapers` or uploaded; darker and blur. Shown behind every page but Matrix – per page in Layout.

## Soundboard

The **Soundboard** page plays every sound in `~/.local/share/deckforge/sounds` (four examples are there to start). Add MP3, OGG, Opus, WAV or FLAC files in the PC app under **Sounds** (drag & drop) or put them into the folder. A **Play a sound** button plays one sound anywhere in the layout.

Into the microphone: deckforge makes **deckforge-Mic** with PipeWire – your real microphone plus the sounds – and makes it the default microphone, so apps on “Default” (Discord, games) hear the sounds with your voice. It uses PipeWire's PulseAudio modules only (nothing written to config files); switching it off gives the old default back. In Discord turn noise suppression (Krisp) off, or it filters the sounds. You hear them too (switchable – headphones recommended); volume and which real microphone are in **Sounds**.

## Second screen

Tap the *Second screen* tile on the device or use the device card. deckforge then

1. creates a headless output in Sway (`create_output`) or Hyprland (`hyprctl output create headless`) with the device resolution, next to your screen (left/right/above/below),
2. shares only that output with `wayvnc` on `127.0.0.1`,
3. forwards the port with `adb reverse` and opens it in [AVNC](https://github.com/gujjwal00/avnc) (installed on setup; touch, keyboard and mouse work).

Unplugging the device or *Back to the deck* removes the output again. Needs a Sway or Hyprland session; the scale is picked from the device DPI unless you set one.

## Command line

```bash
deckforge                     # the PC app (window)
deckforge serve               # server only (started by the autostart)
deckforge devices             # connected and known devices
deckforge setup SERIAL [--app --debloat --power --display]   # no flags: the recommended steps
deckforge restore SERIAL [--everything]
deckforge display on|off SERIAL
```

## Security

- Both servers listen on `127.0.0.1` only. The device reaches its page through `adb reverse`; nothing is open on Wi-Fi or LAN.
- The device page gets the layout **without** commands and can only press tiles by id. Changing the layout there needs the PIN (PBKDF2, 10-minute tokens, lock after 5 wrong tries).
- The PC app runs on a second port that is never forwarded and needs a token (`$XDG_RUNTIME_DIR/deckforge-pc.token`, readable only by you).
- Host header check against DNS rebinding, POSTs need a custom header, all input is validated on the server.
- Known limit: other programs running as you on the PC, or apps on the device, can reach the device page and press tiles.

## Android app

Works with old devices too: the device page avoids web features newer than the WebView of Android 11/12 devices without updates (tested down to Chrome 99 features). The app is a fullscreen WebView (`local.deckforge`) that keeps the screen on only while the PC answers. CI builds it on every push and publishes it as the release [`latest`](https://github.com/Diesumpfeule/deckforge/releases/tag/latest).

Without a signing key, CI signs every build with a new key, so an update reinstalls the app (deckforge does that by itself; app settings on the device are lost, your layout is on the PC). For a fixed key, create it **on your own PC** and add it as repository secrets `DECKFORGE_KEYSTORE_B64` (base64 of the keystore), `DECKFORGE_KEYSTORE_PASSWORD` and `DECKFORGE_KEY_ALIAS`:

```bash
keytool -genkeypair -keystore deckforge.keystore -alias deckforge -keyalg RSA -keysize 4096 -validity 10000
base64 -w0 deckforge.keystore    # → DECKFORGE_KEYSTORE_B64
```

Building locally (needs JDK + Android build-tools): `android/build.sh`.

## 3D cases

`holder/case.py` generates screw-together cases with a desk stand for the Galaxy A51 and the Galaxy Tab A7 (`python3 holder/case.py a51|taba7`). Not printed yet.

## Files

| Path | What |
|---|---|
| `~/.config/deckforge/layout.json` | Layouts (all devices, both orientations) |
| `~/.config/deckforge/look.json` | Look settings |
| `~/.config/deckforge/prefs.json` | Screensaver, clock, burn-in protection |
| `~/.config/deckforge/devices/` | One file per device: settings and the setup journal |
| `~/.local/share/deckforge/` | The installed app, the Android APK and the last update's log |
| `~/.local/share/deckforge/sounds/` | The soundboard's sounds |
| `~/.config/deckforge/wallpapers/` | Uploaded wallpapers |

## Credits

Icons: [Lucide](https://github.com/lucide-icons/lucide), ISC licence (`deckforge/data/LICENSE-lucide`, rebuilt with `tools/make_icons.py`). The example sounds are synthesised by `tools/make_sounds.py`.

## Disclaimer

**This is a proof of concept** – not finished, not polished and not tested on every setup.
The code was written by **Claude**, an AI model by Anthropic, following my ideas and
instructions. It is provided **as is, without any warranty**, and I take **no responsibility**
for anything it does to your system, your devices, your data or your accounts. Read the scripts
before you run them – use at your own risk.

## Contributions

This is a personal project: pull requests and outside code are not accepted. Feel free to fork it.
