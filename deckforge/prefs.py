"""Settings for all devices: screensaver, clock, burn-in protection."""
from __future__ import annotations

from . import paths
from .store import read_json, write_json

SAVERS = {"matrix": "Matrix rain", "visualizer": "Visualizer", "clock": "Big clock", "black": "Black"}
DEFAULTS = {"saver": "matrix", "saver_idle": 0, "saver_speed": 1.0, "clock24": True, "burnin": True}


def _num(v, lo, hi, default):
    return min(max(v, lo), hi) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def clean(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    # deckforge 1 names
    raw.setdefault("saver_idle", raw.get("matrix_idle"))
    raw.setdefault("saver_speed", raw.get("matrix_speed"))
    return {
        "saver": raw.get("saver") if raw.get("saver") in SAVERS else "matrix",
        "saver_idle": int(_num(raw.get("saver_idle"), 0, 120, 0)),          # minutes, 0 = off
        "saver_speed": round(float(_num(raw.get("saver_speed"), 0.1, 4.0, 1.0)), 2),
        "clock24": bool(raw.get("clock24", True)),
        "burnin": bool(raw.get("burnin", True)),
    }


def load() -> dict:
    return clean(read_json(paths.PREFS, {}) or {})


def save(raw) -> dict:
    p = clean({**load(), **(raw if isinstance(raw, dict) else {})})
    write_json(paths.PREFS, p)
    return p
