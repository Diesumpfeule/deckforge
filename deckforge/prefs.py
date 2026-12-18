"""Settings for all devices: screensaver, clock, burn-in protection, soundboard."""
from __future__ import annotations

import re

from . import paths
from .store import read_json, write_json

SAVERS = {"matrix": "Matrix rain", "visualizer": "Visualizer", "clock": "Big clock", "black": "Black"}
DEFAULTS = {"saver": "matrix", "saver_idle": 0, "saver_speed": 1.0, "clock24": True, "burnin": True,
            "soundboard_mic": True, "soundboard_default": True, "soundboard_hear": True, "soundboard_volume": 100,
            "soundboard_source": ""}


def _num(v, lo, hi, default):
    return min(max(v, lo), hi) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def clean(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    # deckforge 1 names
    raw.setdefault("saver_idle", raw.get("matrix_idle"))
    raw.setdefault("saver_speed", raw.get("matrix_speed"))
    src = raw.get("soundboard_source", "")
    return {
        "saver": raw.get("saver") if raw.get("saver") in SAVERS else "matrix",
        "saver_idle": int(_num(raw.get("saver_idle"), 0, 120, 0)),          # minutes, 0 = off
        "saver_speed": round(float(_num(raw.get("saver_speed"), 0.1, 4.0, 1.0)), 2),
        "clock24": bool(raw.get("clock24", True)),
        "burnin": bool(raw.get("burnin", True)),
        # soundboard: into a microphone of its own (default mic), into your headphones, how loud, which real mic
        "soundboard_mic": bool(raw.get("soundboard_mic", True)),
        "soundboard_default": bool(raw.get("soundboard_default", True)),
        "soundboard_hear": bool(raw.get("soundboard_hear", True)),
        "soundboard_volume": int(_num(raw.get("soundboard_volume"), 0, 150, 100)),
        "soundboard_source": src if isinstance(src, str) and re.fullmatch(r"[\w.:@+-]{1,200}", src) else "",
    }


def load() -> dict:
    return clean(read_json(paths.PREFS, {}) or {})


def save(raw) -> dict:
    p = clean({**load(), **(raw if isinstance(raw, dict) else {})})
    write_json(paths.PREFS, p)
    return p
