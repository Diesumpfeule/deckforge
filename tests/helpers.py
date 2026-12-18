"""A throw-away HOME for every test, and fakes for adb, Sway and Hyprland."""
from __future__ import annotations

import importlib
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODULES = ["paths", "store", "system", "icons", "adb", "compositor", "look", "layouts", "prefs", "devices", "net", "setup",
           "display", "actions", "auth", "stats", "terms", "update", "server", "gui"]


def fresh_home() -> Path:
    home = Path(tempfile.mkdtemp(prefix="deckforge-test-"))
    os.environ["HOME"] = str(home)
    os.environ["XDG_RUNTIME_DIR"] = str(home / "run")
    for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY"):
        os.environ.pop(k, None)
    import deckforge  # noqa: F401
    for m in MODULES:
        name = f"deckforge.{m}"
        if name in sys.modules:
            importlib.reload(sys.modules[name])
        else:
            importlib.import_module(name)
    return home


class Fake:
    """Stands in for system.RUN: answers by regex on the joined command, records every call."""

    def __init__(self, rules: list[tuple[str, object]] | None = None) -> None:
        self.rules = list(rules or [])
        self.calls: list[str] = []

    def __call__(self, cmd, timeout=10, stdin=None):
        from deckforge.system import Out
        line = " ".join(cmd)
        self.calls.append(line)
        for pat, ans in self.rules:
            if re.search(pat, line):
                if callable(ans):
                    ans = ans(line)
                if isinstance(ans, Out):
                    return ans
                return Out(0, ans)
        return Out(0, "")

    def has(self, pat: str) -> bool:
        return any(re.search(pat, c) for c in self.calls)

    def install(self):
        from deckforge import system
        system.RUN = self
        return self


def device_rules(serial: str = "R58N", enabled=(), disabled=(), settings: dict | None = None) -> list:
    """An Android 13 phone (Galaxy A51-like) over adb."""
    settings = dict(settings or {})

    def get(line):
        m = re.search(r"settings get (\w+) (\w+)", line)
        return settings.get(f"{m[1]}/{m[2]}", "null")

    def put(line):
        m = re.search(r"settings put (\w+) (\w+) (\S+)", line)
        settings[f"{m[1]}/{m[2]}"] = m[3]
        return ""

    def pkgs(line):
        if " -e" in line:
            return "\n".join(f"package:{p}" for p in enabled)
        if " -d" in line:
            return "\n".join(f"package:{p}" for p in disabled)
        if " -3" in line:
            return ""
        m = re.search(r"pm list packages (\S+)$", line)
        everything = set(enabled) | set(disabled)
        return "\n".join(f"package:{p}" for p in everything if not m or p == m[1])

    return [
        (r"^adb devices$", f"List of devices attached\n{serial}\tdevice"),
        (r"wm size", "Physical size: 1080x2400"),
        (r"wm density", "Physical density: 420"),
        (r"getprop ro.product.model", "SM-A515F"),
        (r"getprop ro.product.manufacturer", "samsung"),
        (r"getprop ro.build.version.release", "13"),
        (r"getprop ro.build.version.sdk", "33"),
        (r"dumpsys battery", "  level: 85"),
        (r"pm list packages", pkgs),
        (r"shell settings get ", get),
        (r"shell settings put ", put),
    ], settings
