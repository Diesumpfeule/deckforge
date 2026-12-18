"""How the deck looks: like your desktop (swayforge/hyprforge – its colours, font and the style of its
bar layout) or a theme and colours you pick yourself."""
from __future__ import annotations

import re

from . import paths
from .store import read_json, write_json

COLOR_KEYS = ["crust", "mantle", "base", "surface", "surface2", "overlay", "text", "subtext",
              "accent", "accent2", "red", "green", "yellow", "orange", "blue", "magenta", "cyan"]

# tile styles; "auto" takes the one that matches your desktop's bar layout
STYLES = {
    "flat": "Flat", "islands": "Islands (rounded, floating)", "glass": "Glass (see-through)",
    "bevel": "Classic 98 (3D edges)", "luna": "Luna XP", "terminal": "Terminal (text only)",
    "gothic": "Cathedral (gothic)", "horror": "Dread (red glow)", "chrome": "Metalheart (chrome)",
}
STYLE_OF_LAYOUT = {
    "modern": "islands", "glass": "glass", "solid": "flat", "win98": "bevel", "win7": "glass",
    "winxp": "luna", "dread": "horror", "win11": "islands", "touch": "islands", "wired": "terminal",
    "cathedral": "gothic", "metalheart": "chrome", "minimal": "flat", "sidebar": "flat",
}
DEFAULTS = {"source": "desktop", "theme": "catppuccin-mocha", "style": "auto", "colors": {}, "font": "",
            "radius": None, "gap": 6, "text_scale": 1.0}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def themes() -> dict[str, dict]:
    """The 26 swayforge/hyprforge themes (bundled, so they work without either)."""
    return read_json(paths.PKG / "data/themes.json", {}) or {}


def settings() -> dict:
    return clean(read_json(paths.LOOK, {}) or {})


def clean(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    s = dict(DEFAULTS)
    if raw.get("source") in ("desktop", "theme"):
        s["source"] = raw["source"]
    if raw.get("theme") in themes():
        s["theme"] = raw["theme"]
    if raw.get("style") in ("auto", *STYLES):
        s["style"] = raw["style"]
    cols = raw.get("colors")
    if isinstance(cols, dict):
        s["colors"] = {k: v for k, v in cols.items() if k in COLOR_KEYS and isinstance(v, str) and HEX.match(v)}
    font = raw.get("font")
    if isinstance(font, str) and len(font) <= 80 and not re.search(r"[\"'<>;{}]", font):
        s["font"] = font.strip()
    r = raw.get("radius")
    if isinstance(r, (int, float)) and not isinstance(r, bool):
        s["radius"] = int(min(max(r, 0), 32))
    g = raw.get("gap")
    if isinstance(g, (int, float)) and not isinstance(g, bool):
        s["gap"] = int(min(max(g, 0), 24))
    ts = raw.get("text_scale")
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        s["text_scale"] = round(min(max(float(ts), 0.6), 2.0), 2)
    return s


def save(raw: dict) -> dict:
    s = clean(raw)
    write_json(paths.LOOK, s)
    return s


def desktop() -> tuple[str, dict] | None:
    """(tool, palette) of hyprforge or swayforge – the one written last."""
    found = []
    for tool, f in paths.PALETTES.items():
        try:
            found.append((f.stat().st_mtime, tool, f))
        except OSError:
            continue
    for _t, tool, f in sorted(found, reverse=True):
        d = read_json(f)
        if isinstance(d, dict) and isinstance(d.get("colors"), dict) and "accent" in d["colors"]:
            return tool, d
    return None


def _mix(a: str, b: str, t: float) -> str:
    x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(p + (q - p) * t):02x}" for p, q in zip(x, y))


def bevel(c: dict) -> dict:
    """Win98-style 3D edges from the theme (same formula as swayforge's)."""
    face = _mix(c["surface"], c["text"], 0.10)
    return {"face": face, "hi": _mix(face, c["text"], 0.6), "lo": _mix(face, c["crust"], 0.85),
            "dk": c["crust"], "pressed": _mix(face, c["crust"], 0.35), "title": c["accent"],
            "title2": _mix(c["accent"], c["base"], 0.55)}


def current() -> dict:
    """Everything the pages need: colours, ANSI colours (btop), font, radius, tile style."""
    s = settings()
    all_t = themes()
    base = all_t.get(s["theme"]) or all_t.get("catppuccin-mocha") or {"colors": {}, "ansi": [], "dark": True}
    src, label = "theme", base.get("label", s["theme"])
    pal = {"colors": dict(base["colors"]), "ansi": base.get("ansi", []), "dark": base.get("dark", True),
           "font": "", "radius": base.get("radius"), "layout": base.get("layout") or ""}
    desk = desktop() if s["source"] == "desktop" else None
    if desk:
        tool, d = desk
        src, label = tool, d.get("label", d.get("theme", tool))
        pal = {"colors": {**pal["colors"], **d["colors"]}, "ansi": d.get("ansi") or pal["ansi"],
               "dark": d.get("dark", True), "font": d.get("font", ""), "radius": d.get("radius"),
               "layout": d.get("layout", "")}
    colors = {**pal["colors"], **s["colors"]}
    for k in COLOR_KEYS:                                  # an old palette may lack one
        colors.setdefault(k, colors.get("surface", "#333333") if k == "surface2" else colors.get("text", "#cccccc"))
    style = s["style"] if s["style"] != "auto" else STYLE_OF_LAYOUT.get(pal["layout"], "flat")
    radius = s["radius"] if s["radius"] is not None else pal["radius"]
    if radius is None:
        radius = {"islands": 14, "glass": 12, "luna": 8, "chrome": 10}.get(style, 6)
    return {
        "source": src, "label": label, "dark": pal["dark"], "colors": colors, "ansi": pal["ansi"],
        "bevel": bevel(colors), "font": s["font"] or pal["font"] or "monospace", "radius": int(radius),
        "style": style, "layout": pal["layout"], "gap": s["gap"], "text_scale": s["text_scale"],
        "custom_colors": sorted(s["colors"]),
    }


def stamp() -> float:
    """Changes when the look changes (btop is restarted with the new colours then)."""
    t = 0.0
    for f in [paths.LOOK, *paths.PALETTES.values()]:
        try:
            t = max(t, f.stat().st_mtime)
        except OSError:
            pass
    return t


def fonts() -> list[str]:
    """Font families installed on this PC (for the font picker)."""
    from .system import run
    out = run(["fc-list", ":", "family"], timeout=10).out
    fams = {f.split(",")[0].strip() for f in out.splitlines() if f.strip()}
    return sorted(fams, key=str.lower)


def font_file(family: str) -> str:
    from .system import run
    return run(["fc-match", "-f", "%{file}", family or "monospace"], timeout=5).out

