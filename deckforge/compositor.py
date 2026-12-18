"""Sway or Hyprland: start programs, run window-manager commands, add and remove virtual screens."""
from __future__ import annotations

import json
import os
import re

from .system import Out, have, run, spawn


def which() -> str:
    """'hyprland', 'sway' or '' (not inside a session deckforge knows)."""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and have("hyprctl"):
        return "hyprland"
    if os.environ.get("SWAYSOCK") and have("swaymsg"):
        return "sway"
    return ""


def exec_cmd(cmd: str) -> bool:
    """A program from a button. Started by deckforge itself, which runs inside your session."""
    return spawn(cmd) is not None


def wm_command(arg: str) -> Out:
    """A raw window-manager command: Sway command (`workspace 3`) or Hyprland dispatcher."""
    wm = which()
    if wm == "sway":
        return run(["swaymsg", arg])
    if wm == "hyprland":
        return run(["hyprctl", "dispatch", *_hypr_dispatch(arg)])
    return Out(1, "", "not inside Sway or Hyprland")


def _hypr_dispatch(arg: str) -> list[str]:
    # Hyprland 0.57+ takes a Lua dispatcher (hl.dsp.…); older ones `name args`
    return [arg] if arg.lstrip().startswith("hl.") else arg.split(None, 1)


# ── outputs ─────────────────────────────────────────────────────────────
def outputs() -> list[dict]:
    """name, x, y, width, height (logical) of every active output."""
    wm = which()
    if wm == "sway":
        try:
            data = json.loads(run(["swaymsg", "-t", "get_outputs", "-r"]).out or "[]")
        except ValueError:
            return []
        return [{"name": o["name"], **o["rect"]} for o in data if o.get("active")]
    if wm == "hyprland":
        try:
            data = json.loads(run(["hyprctl", "-j", "monitors"]).out or "[]")
        except ValueError:
            return []
        out = []
        for m in data:
            s = m.get("scale") or 1
            w, h = m["width"] / s, m["height"] / s
            if m.get("transform", 0) % 2:
                w, h = h, w
            out.append({"name": m["name"], "x": m["x"], "y": m["y"], "width": int(w), "height": int(h)})
        return out
    return []


SIDES = ("right", "left", "above", "below")


def place(side: str, others: list[dict], w: int, h: int) -> tuple[int, int]:
    """Logical position next to the existing screens."""
    if not others:
        return 0, 0
    if side == "left":
        return min(o["x"] for o in others) - w, min(o["y"] for o in others)
    if side == "above":
        return min(o["x"] for o in others), min(o["y"] for o in others) - h
    if side == "below":
        return min(o["x"] for o in others), max(o["y"] + o["height"] for o in others)
    return max(o["x"] + o["width"] for o in others), min(o["y"] for o in others)


def create_headless(name: str) -> str:
    """A new virtual output; returns its name ('' when it failed)."""
    wm = which()
    if wm == "sway":
        before = {o["name"] for o in outputs()}
        if not run(["swaymsg", "create_output"]).ok:
            return ""
        new = [o["name"] for o in outputs() if o["name"] not in before]
        return new[0] if new else ""
    if wm == "hyprland":
        r = run(["hyprctl", "output", "create", "headless", name])
        return name if r.ok and "error" not in r.out.lower() else ""
    return ""


def configure(name: str, width: int, height: int, scale: float, side: str, fps: int = 60) -> Out:
    """Resolution, scale and position of a virtual output (logical size = pixels / scale)."""
    wm = which()
    others = [o for o in outputs() if o["name"] != name]
    lw, lh = round(width / scale), round(height / scale)
    if wm == "sway":
        x, y = place(side, others, lw, lh)
        return run(["swaymsg", f"output {name} mode --custom {width}x{height}@{fps}Hz pos {x} {y} scale {scale}"])
    if wm == "hyprland":
        pos = {"right": "auto-right", "left": "auto-left", "above": "auto-up", "below": "auto-down"}[side]
        lua = (f'hl.monitor({{ output = "{name}", mode = "{width}x{height}@{fps}", '
               f'position = "{pos}", scale = {scale} }})')
        r = run(["hyprctl", "eval", lua])                    # Hyprland 0.57+ (Lua config)
        if r.ok and not re.search(r"error|unknown", r.out, re.I):
            return r
        return run(["hyprctl", "keyword", "monitor", f"{name},{width}x{height}@{fps},{pos},{scale}"])
    return Out(1, "", "not inside Sway or Hyprland")


def remove(name: str) -> Out:
    wm = which()
    if wm == "sway":
        return run(["swaymsg", f"output {name} unplug"])
    if wm == "hyprland":
        return run(["hyprctl", "output", "remove", name])
    return Out(1, "", "not inside Sway or Hyprland")
