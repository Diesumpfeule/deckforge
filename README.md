# deckforge

Stream deck and system monitor for an old Android phone, coloured by swayforge.

```bash
./install.sh
```

- Buttons: edit them on the phone (✎, protected by a PIN you set on first use). Saved in `~/.config/deckforge/buttons.json`; `deckforge.toml` only holds the first-start defaults.
- Tabs: Deck, Monitor, btop, Matrix (speed slider), Visualizer (cava, coloured by swayforge).
- Phone: enable USB debugging, plug it in, allow this PC. The page opens by itself.
- Only reachable from this PC and the phone on USB (`127.0.0.1` + `adb reverse`).

## Phone

The app (fullscreen, screen on only while the PC answers):

```bash
android/build.sh && adb install -r android/build/deckforge.apk
```

Apps disabled on the phone are listed in `phone-disabled.txt`. Restore them with:

```bash
while read p; do adb shell pm enable "$p" </dev/null; done < phone-disabled.txt
```
