"""The deck's layout: a grid of tiles on pages, one set per device and orientation.

doc = {"version": 2, "profiles": {"*|landscape": profile, "<serial>|portrait": profile, …}}
profile = {"cols", "rows", "nav": top|bottom|left|right|hidden, "pages": [{"name", "tiles": [tile]}]}
tile = {"id", "x", "y", "w", "h", "kind": "button"|"widget", "label", "icon", "color",
        "action": {"type", "value"}          (buttons)
        "widget", "opts"}                    (widgets)

Buttons are pressed by id: the device never sends a command, it only says which tile it tapped.
"""
from __future__ import annotations

import copy
import re
import secrets

from . import icons, paths
from .store import read_json, write_json

ORIENTATIONS = ("landscape", "portrait")
NAVS = ("top", "bottom", "left", "right", "hidden")
MEDIA = {"prev": "Previous", "play": "Play / pause", "next": "Next", "vol_down": "Volume down",
         "vol_up": "Volume up", "mute": "Mute", "mic": "Microphone mute"}
ACTIONS = {
    "cmd": "Start a program",
    "wm": "Window manager command",          # swaymsg … / hyprctl dispatch …
    "keys": "Press keys",                    # wtype, e.g. ctrl+shift+m
    "media": "Media / volume",
    "page": "Go to page",
    "display": "Second screen on/off",
    "screensaver": "Screensaver now",
    "sound": "Play a sound",                 # soundboard: a file from the sounds folder, or "stop"
}
SECRET_ACTIONS = {"cmd", "wm", "keys"}       # the device only sees that such a button exists
# widget → (label, smallest w×h, options with their defaults)
WIDGETS: dict[str, tuple[str, tuple[int, int], dict]] = {
    "clock": ("Clock", (1, 1), {"seconds": False, "date": True}),
    "media": ("Now playing", (2, 1), {"controls": True}),
    "volume": ("Volume", (1, 1), {}),
    "mic": ("Microphone", (1, 1), {}),
    "cpu": ("CPU", (1, 1), {"graph": True, "cores": True}),
    "gpu": ("GPU", (1, 1), {"graph": True}),
    "ram": ("Memory", (1, 1), {}),
    "disks": ("Disks", (1, 1), {}),
    "net": ("Network", (1, 1), {"graph": True}),
    "btop": ("btop", (2, 2), {}),
    "matrix": ("Matrix rain", (1, 1), {"speed": 1.0}),
    "visualizer": ("Visualizer", (1, 1), {"mirror": False}),
    "text": ("Text", (1, 1), {"text": "", "size": 1.0}),
    "slider": ("Volume slider", (1, 1), {"target": "output"}),
    "sounds": ("Soundboard", (1, 1), {"size": 1.0}),
}
# options that are a choice: widget → option → allowed values (the first is the default)
CHOICES = {"slider": {"target": ("output", "mic", "soundboard")}}
SLIDER_TARGETS = {"output": "Output volume", "mic": "Microphone", "soundboard": "Soundboard volume"}
COLORS = ("", "accent", "accent2", "red", "green", "yellow", "orange", "blue", "magenta", "cyan")
DEVICE = re.compile(r"^(\*|[A-Za-z0-9._:-]{1,64})$")
SOUND = re.compile(r"(?!\.)[^/\\\x00-\x1f]{1,120}")      # a file name in the sounds folder, or "stop"
LIMITS = {"cols": (1, 12), "rows": (1, 12), "pages": 12, "tiles": 96}


class Invalid(ValueError):
    pass


def key(device: str, orientation: str) -> str:
    return f"{device}|{orientation}"


def tile_id() -> str:
    return "t" + secrets.token_hex(4)


def _clean_opts(widget: str, raw) -> dict:
    defaults = WIDGETS[widget][2]
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for k, d in defaults.items():
        v = raw.get(k, d)
        if isinstance(d, bool):
            out[k] = bool(v)
        elif isinstance(d, (int, float)):
            out[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else d
            out[k] = round(min(max(out[k], 0.1), 4.0), 2)
        elif k in CHOICES.get(widget, {}):
            out[k] = v if v in CHOICES[widget][k] else CHOICES[widget][k][0]
        else:
            out[k] = str(v)[:400]
    return out


def clean_tile(t, cols: int, rows: int, pages: int) -> dict:
    if not isinstance(t, dict):
        raise Invalid("a tile is not an object")
    out = {"id": str(t.get("id") or tile_id())[:16]}
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,16}", out["id"]):
        raise Invalid("bad tile id")
    for k, lo, hi in (("x", 0, cols - 1), ("y", 0, rows - 1), ("w", 1, cols), ("h", 1, rows)):
        v = t.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise Invalid(f"tile {out['id']}: {k} must be {lo}–{hi}")
        out[k] = v
    if out["x"] + out["w"] > cols or out["y"] + out["h"] > rows:
        raise Invalid(f"tile {out['id']} is outside the grid")
    kind = t.get("kind")
    label, icon = str(t.get("label", "")).strip(), str(t.get("icon", "")).strip()
    if len(label) > 32:
        raise Invalid(f"tile {out['id']}: name up to 32 characters")
    if icon.startswith(icons.PREFIX):
        if not icons.exists(icon[len(icons.PREFIX):]):
            raise Invalid(f"tile {out['id']}: unknown icon {icon}")
    elif len(icon) > 8:
        raise Invalid(f"tile {out['id']}: icon up to 8 characters (or a line icon)")
    color = t.get("color", "")
    if color not in COLORS and not (isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color)):
        raise Invalid(f"tile {out['id']}: bad colour")
    out.update(kind=kind, label=label, icon=icon, color=color)
    if kind == "button":
        a = t.get("action")
        if not isinstance(a, dict) or a.get("type") not in ACTIONS:
            raise Invalid(f"button {label or out['id']}: pick what it does")
        typ, value = a["type"], str(a.get("value", "")).strip()
        if typ in SECRET_ACTIONS and not 0 < len(value) <= 500:
            raise Invalid(f"button {label or out['id']}: needs a command (up to 500 characters)")
        if typ == "keys" and not re.fullmatch(r"[A-Za-z0-9_+ -]{1,60}", value):
            raise Invalid(f"button {label or out['id']}: keys like ctrl+shift+m")
        if typ == "media" and value not in MEDIA:
            raise Invalid(f"button {label or out['id']}: unknown media action")
        if typ == "page":
            if not value.isdigit() or int(value) >= pages:
                raise Invalid(f"button {label or out['id']}: that page doesn't exist")
        if typ in ("display", "screensaver"):
            value = ""
        if typ == "sound" and not SOUND.fullmatch(value):
            raise Invalid(f"button {label or out['id']}: pick a sound")
        out["action"] = {"type": typ, "value": value}
    elif kind == "widget":
        w = t.get("widget")
        if w not in WIDGETS:
            raise Invalid(f"tile {out['id']}: unknown widget")
        out["widget"], out["opts"] = w, _clean_opts(w, t.get("opts"))
    else:
        raise Invalid(f"tile {out['id']}: kind must be button or widget")
    return out


def overlaps(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def clean_profile(p) -> dict:
    if not isinstance(p, dict):
        raise Invalid("a layout is not an object")
    out = {}
    for k in ("cols", "rows"):
        lo, hi = LIMITS[k]
        v = p.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise Invalid(f"{k} must be {lo}–{hi}")
        out[k] = v
    out["nav"] = p.get("nav") if p.get("nav") in NAVS else "top"
    out["clock"] = bool(p.get("clock", True))
    pages = p.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= LIMITS["pages"]:
        raise Invalid(f"1–{LIMITS['pages']} pages")
    out["pages"] = []
    for pg in pages:
        if not isinstance(pg, dict):
            raise Invalid("a page is not an object")
        name = str(pg.get("name", "")).strip()[:20] or f"Page {len(out['pages']) + 1}"
        tiles = pg.get("tiles", [])
        if not isinstance(tiles, list) or len(tiles) > LIMITS["tiles"]:
            raise Invalid(f"page {name}: up to {LIMITS['tiles']} tiles")
        clean = [clean_tile(t, out["cols"], out["rows"], len(pages)) for t in tiles]
        ids = [t["id"] for t in clean]
        if len(set(ids)) != len(ids):
            raise Invalid(f"page {name}: two tiles with the same id")
        for i, a in enumerate(clean):
            for b in clean[i + 1:]:
                if overlaps(a, b):
                    raise Invalid(f"page {name}: “{a['label'] or a.get('widget', '')}” and "
                                  f"“{b['label'] or b.get('widget', '')}” overlap")
        wall = pg.get("wallpaper")                      # the Matrix page has its own black background
        if not isinstance(wall, bool):
            wall = not any(t.get("widget") == "matrix" for t in clean)
        out["pages"].append({"name": name, "tiles": clean, "wallpaper": wall})
    return out


def clean_doc(raw) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get("profiles"), dict):
        raise Invalid("no layouts")
    profiles = {}
    for k, p in raw["profiles"].items():
        dev, _, orient = str(k).rpartition("|")
        if not DEVICE.match(dev) or orient not in ORIENTATIONS:
            raise Invalid(f"bad layout name {k}")
        profiles[k] = clean_profile(p)
    for o in ORIENTATIONS:                            # the defaults for every device always exist
        profiles.setdefault(key("*", o), default_profile(o))
    added = [a for a in raw.get("added", []) if a in ADDITIONS] if isinstance(raw.get("added"), list) else []
    return {"version": 2, "profiles": profiles, "added": added}


# ── defaults ────────────────────────────────────────────────────────────
def _button(x, y, label, icon, typ, value, w=1, h=1) -> dict:
    return {"id": tile_id(), "x": x, "y": y, "w": w, "h": h, "kind": "button", "label": label, "icon": icon,
            "color": "", "action": {"type": typ, "value": value}}


def _widget(x, y, w, h, widget, **opts) -> dict:
    return {"id": tile_id(), "x": x, "y": y, "w": w, "h": h, "kind": "widget", "label": "", "icon": "",
            "color": "", "widget": widget, "opts": {**WIDGETS[widget][2], **opts}}


def default_buttons() -> list[dict]:
    b = read_json(paths.DEFAULT_BUTTONS, []) or []
    return [x for x in b if isinstance(x, dict) and x.get("label") and x.get("command")]


def default_profile(orientation: str, buttons: list[dict] | None = None) -> dict:
    """Deck · Monitor · btop · Matrix · Visualizer – like deckforge 1, now as pages you can change."""
    land = orientation == "landscape"
    cols, rows = (6, 4) if land else (4, 7)
    btn_rows = rows - 1
    apps = buttons if buttons is not None else [
        _button(0, 0, b["label"], b.get("icon", ""), "cmd", b["command"]) for b in default_buttons()]
    deck = []
    for i, b in enumerate(apps[:cols * btn_rows]):
        deck.append({**b, "x": i % cols, "y": i // cols, "w": 1, "h": 1})
    y = rows - 1
    if land:
        deck += [_widget(0, y, 3, 1, "media"), _widget(3, y, 1, 1, "volume"), _widget(4, y, 1, 1, "mic"),
                 _widget(5, y, 1, 1, "clock")]
        mon = [_widget(0, 0, 2, 4, "cpu"), _widget(2, 0, 2, 4, "gpu"), _widget(4, 0, 2, 1, "ram"),
               _widget(4, 1, 2, 1, "disks"), _widget(4, 2, 2, 2, "net")]
    else:
        deck += [_widget(0, y, 2, 1, "media"), _widget(2, y, 1, 1, "volume"), _widget(3, y, 1, 1, "mic")]
        mon = [_widget(0, 0, 4, 2, "cpu"), _widget(0, 2, 4, 2, "gpu"), _widget(0, 4, 2, 1, "ram"),
               _widget(2, 4, 2, 1, "disks"), _widget(0, 5, 4, 2, "net")]
    full = lambda w: [_widget(0, 0, cols, rows, w)]
    return {"cols": cols, "rows": rows, "nav": "top", "clock": True, "pages": [
        {"name": "Deck", "tiles": deck, "wallpaper": True}, {"name": "Monitor", "tiles": mon, "wallpaper": True},
        {"name": "btop", "tiles": full("btop"), "wallpaper": True},
        {"name": "Matrix", "tiles": full("matrix"), "wallpaper": False},
        {"name": "Visualizer", "tiles": full("visualizer"), "wallpaper": True},
        soundboard_page(cols, rows)]}


def soundboard_page(cols: int, rows: int) -> dict:
    """All sounds of the sounds folder, a stop button, the soundboard's volume and your mic."""
    if rows < 2 or cols < 2:
        return {"name": "Soundboard", "tiles": [_widget(0, 0, cols, rows, "sounds")], "wallpaper": True}
    y = rows - 1
    tiles = [_widget(0, 0, cols, rows - 1, "sounds"),
             _button(0, y, "Stop", icons.PREFIX + "square", "sound", "stop")]
    if cols >= 4:
        tiles += [_widget(1, y, cols - 2, 1, "slider", target="soundboard"), _widget(cols - 1, y, 1, 1, "mic")]
    else:
        tiles += [_widget(1, y, cols - 1, 1, "slider", target="soundboard")]
    return {"name": "Soundboard", "tiles": tiles, "wallpaper": True}


# things added to the defaults later: put into existing layouts once (doc["added"] remembers it)
ADDITIONS = ("soundboard",)


def _add_new_things(doc: dict) -> bool:
    changed = False
    if "soundboard" not in doc["added"]:
        for p in doc["profiles"].values():
            has = any(t.get("widget") == "sounds" for pg in p["pages"] for t in pg["tiles"])
            if not has and len(p["pages"]) < LIMITS["pages"]:
                p["pages"].append(soundboard_page(p["cols"], p["rows"]))
        doc["added"].append("soundboard")
        changed = True
    return changed


def _from_v1(old: list) -> list[dict]:
    """deckforge 1 buttons.json → buttons (its tabs are pages now)."""
    view_page = {"deck": "0", "mon": "1", "term": "2", "matrix": "3", "cava": "4"}
    out = []
    for b in old if isinstance(old, list) else []:
        if not isinstance(b, dict):
            continue
        typ, value = b.get("type"), str(b.get("value", ""))
        typ, value = {"sway": ("wm", value), "view": ("page", view_page.get(value, "0"))}.get(typ, (typ, value))
        if typ in ACTIONS:
            out.append(_button(0, 0, str(b.get("label", ""))[:32], str(b.get("icon", ""))[:8], typ, value))
    return out


# ── load / save ─────────────────────────────────────────────────────────
def load() -> dict:
    raw = read_json(paths.LAYOUT)
    if raw is not None:
        try:
            doc = clean_doc(raw)
        except Invalid:
            doc = None                                 # broken by hand: the defaults (the file stays)
        if doc is not None:
            if _add_new_things(doc):
                write_json(paths.LAYOUT, doc)
            return doc
    old = read_json(paths.OLD_BUTTONS)
    buttons = _from_v1(old) if old is not None else None
    doc = {"version": 2, "profiles": {key("*", o): default_profile(o, copy.deepcopy(buttons) if buttons else None)
                                      for o in ORIENTATIONS}, "added": list(ADDITIONS)}
    if raw is None:
        write_json(paths.LAYOUT, doc)
    return doc


def save(raw) -> dict:
    doc = clean_doc(raw)
    doc["added"] = list(ADDITIONS)                   # what's saved now is what you want
    write_json(paths.LAYOUT, doc)
    return doc


def resolve(doc: dict, device: str, orientation: str) -> str:
    """Which layout a device shows: its own for this orientation, else the one for all devices."""
    orientation = orientation if orientation in ORIENTATIONS else "landscape"
    for k in (key(device, orientation), key("*", orientation)):
        if k in doc["profiles"]:
            return k
    return key("*", "landscape")


def public(profile: dict) -> dict:
    """What the device may see: no commands."""
    p = copy.deepcopy(profile)
    for page in p["pages"]:
        for t in page["tiles"]:
            if t["kind"] == "button" and t["action"]["type"] in SECRET_ACTIONS:
                t["action"]["value"] = ""
    return p


def find_tile(doc: dict, profile_key: str, page: int, tid: str) -> dict | None:
    p = doc["profiles"].get(profile_key)
    if not p or not 0 <= page < len(p["pages"]):
        return None
    return next((t for t in p["pages"][page]["tiles"] if t["id"] == tid), None)


def catalog() -> dict:
    """For the editors: what tiles can be."""
    return {"actions": ACTIONS, "media": MEDIA, "colors": COLORS, "navs": NAVS, "limits": LIMITS,
            "widgets": {k: {"label": v[0], "min": v[1], "opts": v[2]} for k, v in WIDGETS.items()},
            "choices": {w: {o: list(v) for o, v in c.items()} for w, c in CHOICES.items()},
            "slider_targets": SLIDER_TARGETS, "emoji": icons.EMOJI,
            "defaults": {o: default_profile(o) for o in ORIENTATIONS}}
