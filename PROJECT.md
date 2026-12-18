# deckforge – project summary

A stream deck, system monitor and screensaver for an old Android phone or tablet. A small Python server on the Linux PC serves one web page. The device shows it in a WebView app, only while the PC is on. Colours and font come from swayforge (Sway rice).

Tested on: Fedora, Sway/Wayland, Galaxy A51 (Android 13) over USB. A Galaxy Tab A7 (SM-T500) case is modelled but the tablet has not been connected yet.

## Pieces

| Path | What it is |
|---|---|
| `deckforge.py` | Server (stdlib only, `ThreadingHTTPServer`, `127.0.0.1:8765`) plus the phone loop (adb) |
| `index.html` | The whole UI: one file, no build step, no dependencies |
| `deckforge.toml` | First-start default buttons |
| `install.sh` | Copies the app to `~/.local/share/deckforge/app`, creates `~/.local/bin/deckforge`, adds a Sway autostart line |
| `android/` | WebView app (`local.deckforge`), built without Gradle by `build.sh` |
| `holder/case.py` | Generates the 3D-printable cases (STL) for the A51 and the Tab A7 |
| `phone-disabled.txt` | Apps disabled on the phone for power saving (restore command in README) |

User data lives in `~/.config/deckforge/`: `buttons.json`, `prefs.json`, `pin.json`, `cava-raw.conf`.

## How it works

- The phone reaches the server through `adb reverse tcp:8765 tcp:8765`. Nothing listens on the network.
- `phone_loop()` re-applies the reverse every 5 s, wakes the screen and starts the app when a device appears. It supports several devices at once.
- The page polls `/api/stats` every 2 s. While the PC answers, the app keeps the screen on (JS bridge `deck.awake(bool)` sets `FLAG_KEEP_SCREEN_ON`). When the PC is off the screen timeout (30 s) turns the display off, and it wakes again on reconnect.
- Theme: `~/.local/share/swayforge/generated/palette.json` is read per request, the font is served through `/font` (via `fc-match`).

### Tabs

- **Deck**: editable buttons plus media row (prev/play/next, volume, mute, mic).
- **Monitor**: CPU, GPU (sysfs amdgpu), RAM, disks, network, graphs.
- **btop**: runs in a private tmux (`tmux -L deckforge`), captured with `capture-pane -p -e` and converted to HTML. The font is sized so btop gets at least 26 rows (it refuses to draw in fewer than 24).
- **Matrix**: canvas rain, speed slider, fullscreen button and idle timer (screensaver). Every glyph is redrawn each frame from its age, so no ghost trails. A tap ends the screensaver.
- **Visualizer**: `cava` in raw mode (`/api/cava` streams one line of 72 bar heights per frame), drawn on a canvas at screen rate.

The page is designed for 914 px width and scaled up for bigger screens (tablet).

### Buttons

Types: `cmd` (swaymsg exec), `sway` (swaymsg), `media` (playerctl/wpctl), `view` (switches a tab on the phone). Max 40 buttons. Editing needs a PIN (PBKDF2-SHA256, 200k rounds, 10-minute tokens, 5 wrong tries lock for 60 s; the first caller sets the PIN). The page API hides `cmd`/`sway` values unless unlocked.

### Security model

Host header check (blocks DNS rebinding), POSTs need `X-Deckforge: 1`, buttons are validated server-side, server bound to loopback. Known exposure: any program on the PC or any app on the phone can reach the port, press buttons and read stats including the btop process list. There is no access token (the user declined one).

## Build and run

```bash
./install.sh                                          # server + autostart
android/build.sh && adb install -r android/build/deckforge.apk   # app
python3 holder/case.py [a51|taba7]                    # STL files
```

Android build uses a local JDK, build-tools (aapt2, d8, zipalign, apksigner) and `android.jar`; paths are in `android/build.sh`. Use a named static class for the WebViewClient (old d8 crashes on anonymous inner classes from newer javac) and `javac --release 8`.

Test instance without touching real data:
`HOME=/tmp/dfhome DECKFORGE_PORT=8799 DECKFORGE_NO_PHONE=1 python3 deckforge.py`

## 3D cases (`holder/case.py`)

Closed, screw-together case with an integrated desk stand (70° tilt, no supports). M2.5 screws, nuts in hex pockets, 6 screws for the A51, 14 for the Tab A7. The tablet case is cut into halves because it is wider than the Prusa MK3(S) bed (250 × 210 mm): four parts, seams of front and back offset by 24 mm. Models are generated as watertight voxel solids; the script asserts one piece and bed fit. **Nothing has been printed yet**; fit is based on spec-sheet dimensions (A51 158.5 × 73.6 × 7.9 mm, Tab A7 247.6 × 157.4 × 7.0 mm).

## Phone setup used

Android 13, airplane mode, Wi-Fi/BT/NFC/location off, 54 apps disabled via `pm disable-user`, battery protection at 85 %, lock screen removed, `svc power stayon false`.

## Unverified / open

- Editing buttons with the phone keyboard (`adjustPan`) is untested.
- Whether charging really stops at 85 % is not observed. With ErP off in the BIOS the USB port keeps power when the PC is off.
- A real PC shutdown/boot cycle was only simulated by stopping/starting the server.
- Slicer merge of the overlapping case shells and the real fit.
- Tablet: not connected yet, app untested there (only a 1334 × 800 browser view).
- Screensaver tap-to-exit and idle start were tested in a browser only.

## Ideas for improvement

- Optional access token for the page.
- Per-device layouts or button sets (phone vs tablet).
- Visualizer: choose bar count, colours from the cava/swayforge gradient, mirror mode.
- Matrix: charset and colour options, screensaver also for the visualizer.
- Add deckforge to the swayforge catalog (needs a GitHub repo).
- Replace the polling stats with a single stream; add temperature/power panels as originally requested.
