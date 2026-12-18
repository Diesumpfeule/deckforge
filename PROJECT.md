# deckforge – project summary

Stream deck, system monitor, screensaver and second screen for an old Android phone or tablet, run from a PC app on Linux (Fedora, Sway or Hyprland). Look follows swayforge/hyprforge. Version 2 replaced the single-file v1 (`deckforge.py` + `index.html`).

## Pieces

| Path | What it is |
|---|---|
| `deckforge/` | Python package, stdlib only. `python3 -m deckforge` (CLI in `__main__.py`) |
| `deckforge/server.py` | Two `ThreadingHTTPServer`s on 127.0.0.1: deck port 8765 (device, via `adb reverse`) and PC port 8766 (PC app, token, never forwarded) |
| `deckforge/devices.py` | Device loop: reverse every tick, new device → info + open app, per-device JSON in `~/.config/deckforge/devices/` |
| `deckforge/setup.py` | adb setup (app, debloat, power, display) with a journal of old values; `restore()` |
| `deckforge/display.py`, `compositor.py` | Second screen: headless output (Sway `create_output`, Hyprland `hyprctl output create headless`), `wayvnc -o`, `adb reverse`, AVNC intent |
| `deckforge/layouts.py` | Layout doc v2, validation, defaults, v1 migration, public view without commands |
| `deckforge/look.py` | Palette from swayforge/hyprforge or bundled theme, style from the desktop bar layout, overrides |
| `deckforge/actions.py` | Tile actions (`cmd`, `wm`, `keys` via wtype, `media`, `page`, `display`, `screensaver`) |
| `deckforge/stats.py`, `terms.py` | CPU/GPU/RAM/disks/net/media samples; btop in tmux → HTML; cava raw stream |
| `deckforge/icons.py` | Lucide line icons (`data/icons.json`), emoji → icon, `guess()` from command/.desktop/label |
| `deckforge/audio.py` | Soundboard (sounds folder, `pw-play`), deckforge-Mic (null sink + mic loopback + remap source via `pactl`, default source), volume |
| `tools/` | `make_icons.py` (icons.json from a Lucide checkout), `make_sounds.py` (example sounds) |
| `deckforge/update.py` | Version names and one-click update like swayforge (git pull with stash/backup branch, `install.sh --update`, detached because the server restarts) |
| `deckforge/gui.py` | Window: GTK4 + WebKit 6, else a Chromium `--app` window, else the browser |
| `deckforge/web/` | Plain JS/CSS, no build: `deck.*` (device page), `editor.*` (layout editor, PC and device), `pc.*` (PC app), `widgets.js`, `grid.js` |
| `deckforge/data/` | Default buttons, debloat groups (75 packages), 26 themes from swayforge |
| `install.sh` | One command: packages (dnf), app, launcher, desktop entry, Sway/Hyprland autostart, APK download |
| `android/` | WebView app `local.deckforge`, no Gradle (`build.sh`), takes extras `device`, `orientation`, `port` |
| `.github/workflows/ci.yml` | Tests (Python 3.12/3.13, lint, node --check, Playwright UI tests) and APK build → release `latest` |
| `holder/case.py` | 3D-printable cases for Galaxy A51 and Tab A7 |
| `tests/` | unittest with a fake command runner; UI tests in headless Chrome |

## Data model

Layout `{"version":2,"profiles":{"<device|*>|<landscape|portrait>": {cols, rows, nav, clock, pages:[{name, tiles, wallpaper}]}}, "added":[…]}`. Tile `{id, x, y, w, h, kind: button|widget, label, icon ("lucide:<name>" or ≤ 8 characters), color, action{type,value} | widget, opts}`. `added` remembers default pages put into existing layouts once (the Soundboard page). Resolution: device + orientation → `*` + orientation → defaults. The deck API strips values of `cmd`/`wm`/`keys`; pressing goes by tile id.

## Security model

Loopback only; Host header check; POSTs need `X-Deckforge: 1`; PC API needs the token from `$XDG_RUNTIME_DIR/deckforge-pc.token` (0600, passed to the page in the URL fragment); device edits need the PIN (PBKDF2 200k, 10-min tokens, 5 tries → 60 s lock). Remaining exposure: local programs and device apps can press tiles and read stats.

## Tested

- Unit/integration tests with a fake adb/compositor (setup, undo, reinstall on key mismatch, Sway/Hyprland second screen, wtype, look, server auth), UI tests in headless Chrome (deck, device editor with PIN, PC editor add/drag/save, look).
- v1 ran on a Galaxy A51 (Android 13) with Sway.

## Old WebViews

A Galaxy Tab A7 (Android 12, no Play Store updates) has WebView 99. Device-side files (`deck.*`, `editor.*`, `widgets.js`, `grid.js`, `common.css`) must not use newer features: no `AbortSignal.timeout`, no container query units (tiles get `--cw`/`--ch` from a ResizeObserver), no `color-mix()` (the CSS uses `var(--mx-<a>-<b>-<percent>)`, computed in `widgets.js`). `tests/test_update.py` checks this.

## Unverified / open

- deckforge-Mic (pactl modules, default source switch, Discord) and `pw-play` with MP3 (needs libsndfile ≥ 1.1) are only tested with a fake `pactl`.

- v2 has **not** run on a real device, real Sway/Hyprland session, wayvnc or AVNC yet.
- Hyprland headless output and monitor rule syntax (Lua config via `hyprctl eval`, fallback `keyword monitor`).
- AVNC touch/keyboard behaviour on the second screen; wayvnc keyboard layout from `localectl`.
- Samsung `protect_battery` and power settings on other makers.
- The APK from CI is signed with a throwaway key unless the signing secrets are set. CI only publishes it when `android/` changed; devices get it when its SHA-256 differs from the one they got last.
- Dark drop-down lists in the WebKitGTK window rely on `gtk-application-prefer-dark-theme`.
- The update flow ran in tests with a local git remote, not yet on a real install.
- Cases are not printed.

## Ideas

- Stats as one stream instead of polling.
- Temperature/power widgets, more widget options.
- Wi-Fi (adb over TCP) as an option, with a pairing step.
