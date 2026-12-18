"""Volume, and the soundboard: sounds into your microphone (Discord & co. hear them) and your headphones.

The microphone apps get is made with PipeWire's PulseAudio modules – nothing is written to a config file,
a PipeWire restart removes it:
  deckforge_fx    a null sink: your real microphone (loopback) and the sounds are mixed here
  deckforge_mic   its monitor as a microphone ("deckforge-Mic") – the default microphone while it is on
Switching it off unloads the modules and gives the old default microphone back.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import threading

from . import paths, prefs
from .store import read_json, write_json
from .system import Out, have, run

SINK, SOURCE = "deckforge_fx", "deckforge_mic"
SOUND_EXT = (".mp3", ".ogg", ".oga", ".opus", ".wav", ".flac")
STATE = paths.RUNTIME / "deckforge-audio.json"       # modules and the old default mic (this login session)
POPEN = subprocess.Popen                              # tests swap this
_lock = threading.Lock()
_playing: list = []


# ── sounds ──────────────────────────────────────────────────────────────
def _examples() -> None:
    """The first time: a few example sounds in the folder (delete them if you like)."""
    if paths.SOUNDS.exists():
        return
    paths.SOUNDS.mkdir(parents=True)
    for f in sorted((paths.PKG / "data/sounds").glob("*")):
        shutil.copy(f, paths.SOUNDS / f.name)


def pretty(name: str) -> str:
    stem = name.rsplit(".", 1)[0]
    return re.sub(r"\s+", " ", stem.replace("_", " ").replace("-", " ")).strip()[:40] or name


def sounds() -> list[dict]:
    """The sound files in ~/.local/share/deckforge/sounds, A–Z."""
    _examples()
    try:
        files = [p for p in paths.SOUNDS.iterdir() if p.suffix.lower() in SOUND_EXT and p.is_file()]
    except OSError:
        files = []
    return [{"name": p.name, "label": pretty(p.name), "size": p.stat().st_size}
            for p in sorted(files, key=lambda p: p.name.lower())][:400]


def sound_path(name: str):
    """The file for a name from sounds() – never anything outside the folder."""
    if not isinstance(name, str) or "/" in name or "\\" in name or name.startswith("."):
        return None
    _examples()
    p = paths.SOUNDS / name
    return p if p.suffix.lower() in SOUND_EXT and p.is_file() else None


def safe_name(name: str) -> str:
    """An upload's file name, made harmless ('' when it isn't a sound)."""
    base = re.sub(r"[^\w .()+&'!,-]", "_", str(name).split("/")[-1].split("\\")[-1]).strip(" .")[:100]
    return base if base.lower().endswith(SOUND_EXT) else ""


# ── PipeWire ────────────────────────────────────────────────────────────
def pactl(*args: str) -> Out:
    return run(["pactl", *args], timeout=5)


def _sources() -> list[str]:
    return [line.split("\t")[1] for line in pactl("list", "short", "sources").out.splitlines() if "\t" in line]


def _ours() -> list[str]:
    """Ids of the modules deckforge loaded (also after a server restart)."""
    return [line.split("\t")[0] for line in pactl("list", "short", "modules").out.splitlines()
            if "deckforge_" in line and "\t" in line]


def active() -> bool:
    return SOURCE in _sources()


def real_mic() -> str:
    """The microphone mixed into deckforge's: the one picked in the PC app, else the one that was the
    default before deckforge's, else the first real one."""
    p = prefs.load()
    have_src = [s for s in _sources() if not s.endswith(".monitor") and s != SOURCE]
    if p["soundboard_source"] in have_src:
        return p["soundboard_source"]
    old = (read_json(STATE, {}) or {}).get("previous", "")
    if old in have_src:
        return old
    cur = pactl("get-default-source").out.strip()
    if cur in have_src:
        return cur
    return have_src[0] if have_src else ""


def microphones() -> list[dict]:
    """Real microphones for the PC app's picker."""
    out = []
    for line in pactl("list", "short", "sources").out.splitlines():
        parts = line.split("\t")
        if len(parts) > 1 and not parts[1].endswith(".monitor") and parts[1] != SOURCE:
            out.append({"name": parts[1], "label": parts[1].split(".")[-1].replace("_", " ") or parts[1]})
    return out


def enable(log=print) -> bool:
    """Make deckforge's microphone (your mic + the sounds)."""
    if not have("pactl"):
        log("✗ pactl is missing (sudo dnf install pulseaudio-utils) – sounds only play on your speakers")
        return False
    with _lock:
        p = prefs.load()
        if active():
            if p["soundboard_default"] and pactl("get-default-source").out.strip() != SOURCE:
                pactl("set-default-source", SOURCE)
            return True
        for m in _ours():                                  # half-made by an earlier run
            pactl("unload-module", m)
        old_src = pactl("get-default-source").out.strip()
        old_sink = pactl("get-default-sink").out.strip()
        mic = real_mic()
        state = read_json(STATE, {}) or {}
        state["previous"] = old_src if old_src and old_src != SOURCE else state.get("previous", "")
        r = pactl("load-module", "module-null-sink", f"sink_name={SINK}",
                  "sink_properties=device.description=deckforge-soundboard")
        if not r.ok:
            log(f"✗ Couldn't make the soundboard's mix: {r.err or r.out}")
            return False
        if mic:
            pactl("load-module", "module-loopback", f"source={mic}", f"sink={SINK}", "latency_msec=20",
                  "source_dont_move=true", "sink_dont_move=true")
        r = pactl("load-module", "module-remap-source", f"master={SINK}.monitor", f"source_name={SOURCE}",
                  "source_properties=device.description=deckforge-Mic")
        if not r.ok:
            log(f"✗ Couldn't make deckforge's microphone: {r.err or r.out}")
            for m in _ours():
                pactl("unload-module", m)
            return False
        if old_sink and pactl("get-default-sink").out.strip() == SINK:   # never the default speakers
            pactl("set-default-sink", old_sink)
        if p["soundboard_default"]:
            pactl("set-default-source", SOURCE)
        state["mic"] = mic
        write_json(STATE, state)
        log(f"✓ deckforge-Mic is on ({mic or 'no microphone found – sounds only'})")
        return True


def disable(log=print) -> None:
    with _lock:
        was_default = pactl("get-default-source").out.strip() == SOURCE
        for m in _ours():
            pactl("unload-module", m)
        old = (read_json(STATE, {}) or {}).get("previous", "")
        if was_default and old and old in _sources():
            pactl("set-default-source", old)
        log("deckforge-Mic is off")


def ensure(log=print) -> None:
    """As the settings say (server start, settings changed)."""
    if prefs.load()["soundboard_mic"]:
        enable(log)
    elif _ours():
        disable(log)


# ── playing ─────────────────────────────────────────────────────────────
def _player(path, sink: str | None, volume: float) -> list[str]:
    if have("pw-play"):
        return ["pw-play", *(["--target", sink] if sink else []), "--volume", f"{volume:.2f}", str(path)]
    return ["paplay", *([f"--device={sink}"] if sink else []), f"--volume={int(volume * 65536)}", str(path)]


def play(name: str) -> Out:
    path = sound_path(name)
    if not path:
        return Out(1, "", "no such sound")
    if not have("pw-play") and not have("paplay"):
        return Out(1, "", "pw-play is missing (sudo dnf install pipewire-utils)")
    p = prefs.load()
    vol = p["soundboard_volume"] / 100
    targets = ([SINK] if p["soundboard_mic"] and active() else []) + ([None] if p["soundboard_hear"] else [])
    with _lock:
        _playing[:] = [x for x in _playing if x.poll() is None]
        for sink in targets:
            try:
                _playing.append(POPEN(_player(path, sink, vol), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, start_new_session=True))
            except OSError as e:
                return Out(1, "", str(e))
    return Out(0) if targets else Out(1, "", "the soundboard plays nowhere (mic and headphones are off)")


def stop() -> Out:
    with _lock:
        for x in _playing:
            if x.poll() is None:
                x.terminate()
        _playing.clear()
    return Out(0)


# ── volume ──────────────────────────────────────────────────────────────
def _source_text(name: str) -> str:
    """pactl's volume of a source, written like wpctl's ('Volume: 0.40 [MUTED]')."""
    m = re.search(r"(\d+)%", pactl("get-source-volume", name).out)
    muted = "yes" in pactl("get-source-mute", name).out
    return f"Volume: {int(m[1]) / 100:.2f}" + (" [MUTED]" if muted else "") if m else ""


def mic_text() -> str:
    """The microphone level the deck shows: your real one while deckforge-Mic is on."""
    if have("pactl") and active():
        mic = (read_json(STATE, {}) or {}).get("mic") or real_mic()
        if mic:
            return _source_text(mic)
    return run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"], timeout=3).out


def toggle_mic() -> Out:
    if have("pactl") and active():
        mic = (read_json(STATE, {}) or {}).get("mic") or real_mic()
        if mic:
            return pactl("set-source-mute", mic, "toggle")
    return run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"])


def set_volume(target: str, percent) -> Out:
    """target: output | mic | soundboard; percent 0–150."""
    if not isinstance(percent, (int, float)) or isinstance(percent, bool):
        return Out(1, "", "bad value")
    v = int(min(max(percent, 0), 150))
    if target == "output":
        return run(["wpctl", "set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SINK@", f"{v}%"])
    if target == "mic":
        if have("pactl") and active():
            mic = (read_json(STATE, {}) or {}).get("mic") or real_mic()
            if mic:
                return pactl("set-source-volume", mic, f"{v}%")
        return run(["wpctl", "set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SOURCE@", f"{v}%"])
    if target == "soundboard":
        prefs.save({"soundboard_volume": v})
        return Out(0)
    return Out(1, "", "unknown target")
