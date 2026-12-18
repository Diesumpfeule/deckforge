"""btop in a private tmux, shown as HTML, and cava's bar heights for the visualizer."""
from __future__ import annotations

import html
import subprocess
import threading
import time
from pathlib import Path

from . import look
from .system import run


class Terminal:
    TMUX = ["tmux", "-L", "deckforge"]

    def __init__(self, name: str, argv: list[str], watch: list[Path]) -> None:
        self.name, self.argv, self.watch = name, argv, watch
        self.lock = threading.Lock()
        self.used = 0.0
        self.stamp: tuple | None = None

    def mtime(self) -> list[float]:
        return [look.stamp(), *(f.stat().st_mtime if f.exists() else 0 for f in self.watch)]

    def screen(self, cols: int, rows: int) -> str:
        with self.lock:
            self.used = time.monotonic()
            stamp = (cols, rows, *self.mtime())
            alive = subprocess.run(self.TMUX + ["has-session", "-t", self.name], capture_output=True).returncode == 0
            if not alive or stamp != self.stamp:          # new size or new theme: start it again
                run(self.TMUX + ["kill-session", "-t", self.name])
                run(self.TMUX + ["-f", "/dev/null", "new-session", "-d", "-s", self.name, "-x", str(cols),
                                 "-y", str(rows), "env", "COLORTERM=truecolor", *self.argv])
                self.stamp = stamp
                time.sleep(0.8)
            return ansi_to_html(run(self.TMUX + ["capture-pane", "-t", self.name, "-p", "-e", "-N"]).out)

    def reap(self) -> None:
        with self.lock:
            if self.stamp and time.monotonic() - self.used > 15:
                run(self.TMUX + ["kill-session", "-t", self.name])
                self.stamp = None


TERMS = {"btop": Terminal("btop", ["btop", "--force-utf"], [])}

CAVA_BARS = 72
CAVA_RAW = f"""[general]
bars = {CAVA_BARS}
framerate = 60
[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 100
bar_delimiter = 59
frame_delimiter = 10
"""


def color256(n: int) -> str:
    if n < 16:
        ansi = look.current().get("ansi") or []
        return ansi[n] if n < len(ansi) else "inherit"
    if n < 232:
        n -= 16
        level = [0, 95, 135, 175, 215, 255]
        return "#%02x%02x%02x" % (level[n // 36], level[n // 6 % 6], level[n % 6])
    return "#%02x%02x%02x" % ((8 + (n - 232) * 10,) * 3)


def ansi_to_html(text: str) -> str:
    out: list[str] = []
    style: dict[str, str] = {}
    for i, part in enumerate(text.split("\x1b[")):
        if i:
            params, sep, part = part.partition("m")
            codes = [int(c) if c.isdigit() else 0 for c in params.split(";")] if sep else []
            while codes:
                c = codes.pop(0)
                if c == 0:
                    style.clear()
                elif c == 1:
                    style["font-weight"] = "bold"
                elif c in (38, 48) and codes:
                    key = "color" if c == 38 else "background"
                    mode = codes.pop(0)
                    if mode == 2 and len(codes) >= 3:
                        style[key] = "#%02x%02x%02x" % (codes.pop(0), codes.pop(0), codes.pop(0))
                    elif mode == 5 and codes:
                        style[key] = color256(codes.pop(0))
                elif 30 <= c <= 37 or 90 <= c <= 97:
                    style["color"] = color256(c - 30 if c < 90 else c - 82)
                elif 40 <= c <= 47 or 100 <= c <= 107:
                    style["background"] = color256(c - 40 if c < 100 else c - 92)
                elif c == 39:
                    style.pop("color", None)
                elif c == 49:
                    style.pop("background", None)
        if part:
            css = ";".join(f"{k}:{v}" for k, v in style.items())
            out.append(f'<span style="{css}">{html.escape(part)}</span>' if css else html.escape(part))
    return "".join(out)


def cava_lines(conf: Path):
    """cava's bar heights, one line per frame, as long as the caller keeps reading."""
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text(CAVA_RAW)
    try:
        proc = subprocess.Popen(["cava", "-p", str(conf)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return
    try:
        yield from proc.stdout
    finally:
        proc.kill()
        proc.wait()

