"""What a button does on the PC. The device only names the tile it tapped; the command comes from the
layout saved here."""
from __future__ import annotations

from . import audio, compositor, display
from .system import Out, have, run

MEDIA = {
    "prev": ["playerctl", "previous"],
    "play": ["playerctl", "play-pause"],
    "next": ["playerctl", "next"],
    "vol_down": ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"],
    "vol_up": ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"],
    "mute": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"],
    "mic": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"],
}
MODS = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt", "altgr": "altgr",
        "super": "logo", "win": "logo", "logo": "logo", "meta": "logo", "mod4": "logo"}


def wtype_args(combo: str) -> list[str]:
    """'ctrl+shift+m' → wtype -M ctrl -M shift -k m -m shift -m ctrl."""
    parts = [p.strip() for p in combo.replace(" ", "+").split("+") if p.strip()]
    mods = [MODS[p.lower()] for p in parts[:-1] if p.lower() in MODS]
    key = parts[-1] if parts else ""
    if key.lower() in MODS:                               # only modifiers: press and release them
        mods.append(MODS[key.lower()])
        key = ""
    argv = ["wtype"]
    for m in mods:
        argv += ["-M", m]
    if key:
        argv += ["-k", key if len(key) > 1 else key.lower()]
    for m in reversed(mods):
        argv += ["-m", m]
    return argv


def press(tile: dict, serial: str, port: int) -> Out:
    a = tile["action"]
    typ, value = a["type"], a["value"]
    if typ == "cmd":
        return Out(0) if compositor.exec_cmd(value) else Out(1, "", "could not start")
    if typ == "wm":
        return compositor.wm_command(value)
    if typ == "keys":
        if not have("wtype"):
            return Out(1, "", "wtype is not installed (sudo dnf install wtype)")
        return run(wtype_args(value))
    if typ == "media":
        return audio.toggle_mic() if value == "mic" else run(MEDIA[value])
    if typ == "sound":
        return audio.stop() if value == "stop" else audio.play(value)
    if typ == "display":
        if not serial:
            return Out(1, "", "open the deck from the deckforge app for this")
        lines: list[str] = []
        ok = display.toggle(serial, port, lines.append)
        return Out(0 if ok else 1, "\n".join(lines), "" if ok else "\n".join(lines))
    return Out(0)                                           # page, screensaver: the device does it
