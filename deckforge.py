#!/usr/bin/env python3
"""deckforge – a stream deck and system monitor for an old phone, themed by swayforge.

Listens on 127.0.0.1 only; the phone reaches it over USB through `adb reverse`.
Buttons are picked by id from deckforge.toml, so a client can never send a command.
"""
from __future__ import annotations

import glob
import hashlib
import html
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONF_DIR = Path.home() / ".config/deckforge"
SEED = [HERE / "deckforge.toml", CONF_DIR / "deckforge.toml"]   # first start: default buttons
BUTTONS, PREFS, PINFILE = CONF_DIR / "buttons.json", CONF_DIR / "prefs.json", CONF_DIR / "pin.json"
PALETTE = Path.home() / ".local/share/swayforge/generated/palette.json"
PORT = int(os.environ.get("DECKFORGE_PORT", 8765))
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

MEDIA = {
    "prev": ["playerctl", "previous"],
    "play": ["playerctl", "play-pause"],
    "next": ["playerctl", "next"],
    "vol_down": ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"],
    "vol_up": ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"],
    "mute": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"],
    "mic": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"],
}


def run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read(path: str, default: str = "") -> str:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


TYPES = {"cmd", "sway", "media", "view"}
VIEWS = {"deck", "mon", "term", "matrix", "cava"}


def clean_buttons(raw) -> list[dict] | None:
    """Only well-formed buttons get in; anything else rejects the whole list."""
    if not isinstance(raw, list) or len(raw) > 40:
        return None
    out = []
    for b in raw:
        if not isinstance(b, dict) or b.get("type") not in TYPES:
            return None
        label, icon, value = (str(b.get(k, "")).strip() for k in ("label", "icon", "value"))
        if len(label) > 24 or len(icon) > 8 or len(value) > 500 or not value:
            return None
        if b["type"] == "media" and value not in MEDIA or b["type"] == "view" and value not in VIEWS:
            return None
        out.append({"label": label, "icon": icon, "type": b["type"], "value": value})
    return out


def buttons() -> list[dict]:
    try:
        return clean_buttons(json.loads(BUTTONS.read_text())) or []
    except (OSError, ValueError):
        pass
    for seed in SEED:                                     # first start: take the default list
        try:
            old = tomllib.loads(seed.read_text()).get("app", [])
        except (OSError, tomllib.TOMLDecodeError):
            continue
        return clean_buttons([{**a, "type": "cmd", "value": a.get("command", "")} for a in old]) or []
    return []


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def clamp_prefs(d: dict) -> dict:
    speed, idle = d.get("matrix_speed", 1.0), d.get("matrix_idle", 0)
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    return {"matrix_speed": min(max(float(speed), 0.1), 4.0) if num(speed) else 1.0,
            "matrix_idle": min(max(int(idle), 0), 120) if num(idle) else 0}      # minutes until the screensaver, 0 = off


def prefs() -> dict:
    try:
        return clamp_prefs(json.loads(PREFS.read_text()))
    except (OSError, ValueError, AttributeError):
        return clamp_prefs({})


class Editing:
    """Changing buttons needs a PIN, because a button can run any command on this PC."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.tokens: dict[str, float] = {}
        self.fails, self.locked_until = 0, 0.0

    def has_pin(self) -> bool:
        return PINFILE.exists()

    @staticmethod
    def digest(pin: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 200_000).hex()

    def login(self, pin) -> tuple[str | None, str]:
        with self.lock:
            if time.monotonic() < self.locked_until:
                return None, "wait"
            if not isinstance(pin, str) or not (pin.isdigit() and 4 <= len(pin) <= 8):
                return None, "format"
            if not self.has_pin():                         # the first one to ask sets it
                salt = secrets.token_hex(16)
                write_json(PINFILE, {"salt": salt, "hash": self.digest(pin, salt)})
            else:
                saved = json.loads(PINFILE.read_text())
                if not secrets.compare_digest(self.digest(pin, saved["salt"]), saved["hash"]):
                    self.fails += 1
                    if self.fails >= 5:
                        self.fails, self.locked_until = 0, time.monotonic() + 60
                    return None, "wrong"
            self.fails = 0
            token = secrets.token_hex(16)
            self.tokens = {t: e for t, e in self.tokens.items() if e > time.monotonic()}
            self.tokens[token] = time.monotonic() + 600
            return token, "ok"

    def valid(self, token) -> bool:
        with self.lock:
            return isinstance(token, str) and self.tokens.get(token, 0) > time.monotonic()


EDITING = Editing()


def theme() -> dict:
    try:
        return json.loads(PALETTE.read_text())
    except (OSError, ValueError):
        return {}


# ---- monitoring --------------------------------------------------------------

class Sampler:
    """CPU load and network speed are differences between two calls."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.prev: tuple | None = None
        self.last = (0.0, [], 0.0, 0.0)

    def sample(self) -> tuple[float, list[float], float, float]:
        with self.lock:
            now = time.monotonic()
            if self.prev and now - self.prev[0] < 0.5:
                return self.last
            cpu = {}
            for line in read("/proc/stat").splitlines():
                if line.startswith("cpu"):
                    name, *v = line.split()
                    n = [int(x) for x in v[:8]]
                    cpu[name] = (sum(n), n[3] + n[4])
            rx = tx = 0
            for line in read("/proc/net/dev").splitlines()[2:]:
                dev, data = line.split(":", 1)
                if dev.strip().startswith(("en", "eth", "wl")):
                    f = data.split()
                    rx, tx = rx + int(f[0]), tx + int(f[8])
            if self.prev:
                then, old, orx, otx = self.prev
                load = {}
                for k, (total, idle) in cpu.items():
                    dt = total - old.get(k, (0, 0))[0]
                    di = idle - old.get(k, (0, 0))[1]
                    load[k] = round(100 * (dt - di) / dt, 1) if dt > 0 else 0.0
                cores = [load[k] for k in sorted((k for k in load if k != "cpu"), key=lambda k: int(k[3:]))]
                self.last = (load.get("cpu", 0.0), cores, (rx - orx) / (now - then), (tx - otx) / (now - then))
            self.prev = (now, cpu, rx, tx)
            return self.last


SAMPLER = Sampler()


def hwmon(name: str) -> str | None:
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        if read(f"{d}/name") == name:
            return d
    return None


def number(path: str, div: float = 1.0) -> float | None:
    v = read(path)
    return round(int(v) / div, 1) if v.lstrip("-").isdigit() else None


def disks() -> list[dict]:
    out, seen = [], set()
    for line in read("/proc/mounts").splitlines():
        dev, mount = line.split()[:2]
        if not dev.startswith("/dev/") or dev in seen or mount.startswith("/boot"):
            continue
        seen.add(dev)
        u = shutil.disk_usage(mount)
        out.append({"name": "System" if mount in ("/", "/home") else Path(mount).name,
                    "used": u.used, "total": u.total})
    return out


def stats() -> dict:
    cpu, cores, rx, tx = SAMPLER.sample()
    mem = {k: int(v.split()[0]) * 1024 for k, v in
           (l.split(":", 1) for l in read("/proc/meminfo").splitlines())}
    core, amd = hwmon("coretemp") or hwmon("k10temp"), hwmon("amdgpu")
    gpu = {}
    if amd:
        dev = f"{amd}/device"
        gpu = {
            "load": number(f"{dev}/gpu_busy_percent"),
            "temp": number(f"{amd}/temp1_input", 1000),
            "hotspot": number(f"{amd}/temp2_input", 1000),
            "power": number(f"{amd}/power1_average", 1e6),
            "fan": number(f"{amd}/fan1_input"),
            "vram_used": number(f"{dev}/mem_info_vram_used"),
            "vram_total": number(f"{dev}/mem_info_vram_total"),
        }
    freqs = [int(read(f, "0")) for f in glob.glob("/sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq")]
    return {
        "cpu": {"load": cpu, "cores": cores, "temp": number(f"{core}/temp1_input", 1000) if core else None,
                "ghz": round(max(freqs, default=0) / 1e6, 2)},
        "gpu": gpu,
        "ram": {"used": mem["MemTotal"] - mem["MemAvailable"], "total": mem["MemTotal"]},
        "disks": disks(),
        "net": {"rx": rx, "tx": tx},
        "media": run(["playerctl", "metadata", "--format", "{{artist}} – {{title}}"]).strip(" –"),
        "volume": run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]),
        "mic": run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"]),
    }


# ---- btop (runs in a private tmux, shown as HTML) and cava (raw bar heights) --------------

class Terminal:
    TMUX = ["tmux", "-L", "deckforge"]

    def __init__(self, name: str, argv: list[str], watch: list[Path]) -> None:
        self.name, self.argv, self.watch = name, argv, watch
        self.lock = threading.Lock()
        self.used = 0.0
        self.stamp: tuple | None = None

    def mtime(self) -> list[float]:
        return [f.stat().st_mtime if f.exists() else 0 for f in [PALETTE, *self.watch]]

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
            return ansi_to_html(run(self.TMUX + ["capture-pane", "-t", self.name, "-p", "-e", "-N"]))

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
        ansi = theme().get("ansi") or []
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


# ---- HTTP ----------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def reply(self, body: bytes, kind: str = "application/json", code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, data, code: int = 200) -> None:
        self.reply(json.dumps(data).encode(), code=code)

    def do_GET(self) -> None:
        if self.headers.get("Host") not in HOSTS:          # blocks DNS rebinding
            return self.json({"error": "host"}, 403)
        path, _, query = self.path.partition("?")
        if path == "/":
            return self.reply((HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/font":                                  # the phone does not have your Nerd Font
            file = Path(run(["fc-match", "-f", "%{file}", theme().get("font", "monospace")]))
            if file.is_file():
                return self.reply(file.read_bytes(), "font/ttf")
        if path == "/api/config":
            return self.json({"buttons": [{k: b[k] for k in ("label", "icon", "type")} | {"value": b["value"]
                                           if b["type"] in ("view", "media") else ""} for b in buttons()],
                              "pin": EDITING.has_pin(), "prefs": prefs()})
        if path == "/api/stats":
            return self.json({**stats(), "theme": theme()})
        if path == "/api/cava":                              # one line of bar heights per frame, as long as the page listens
            CONF_DIR.mkdir(parents=True, exist_ok=True)
            conf = CONF_DIR / "cava-raw.conf"
            conf.write_text(CAVA_RAW)
            proc = subprocess.Popen(["cava", "-p", str(conf)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                for line in proc.stdout:
                    self.wfile.write(line)
                    self.wfile.flush()
            except OSError:                                  # the page left
                pass
            finally:
                proc.kill()
                proc.wait()
            return
        if path.startswith("/api/term/") and path[10:] in TERMS:
            args = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
            try:
                cols = min(max(int(args.get("cols", 100)), 40), 200)
                rows = min(max(int(args.get("rows", 30)), 10), 60)
            except ValueError:
                return self.json({"error": "size"}, 400)
            return self.json({"html": TERMS[path[10:]].screen(cols, rows)})
        self.json({"error": "not found"}, 404)

    def body(self) -> dict:
        try:
            size = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(size)) if 0 < size <= 65536 else {}
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def do_POST(self) -> None:
        # The custom header forces a CORS preflight, so other websites cannot press buttons.
        if self.headers.get("Host") not in HOSTS or self.headers.get("X-Deckforge") != "1":
            return self.json({"error": "forbidden"}, 403)
        kind, _, key = self.path.removeprefix("/api/").partition("/")
        if kind == "press" and key.isdigit() and int(key) < len(buttons()):
            b = buttons()[int(key)]
            if b["type"] == "media":
                cmd = MEDIA[b["value"]]
            elif b["type"] == "cmd":
                cmd = ["swaymsg", "exec", b["value"]]
            elif b["type"] == "sway":
                cmd = ["swaymsg", b["value"]]
            else:
                return self.json({"ok": True})             # tab switches happen on the phone
            ok = subprocess.run(cmd, capture_output=True).returncode == 0
            return self.json({"ok": ok}, 200 if ok else 500)
        if kind == "prefs":
            data = self.body()
            if not any(isinstance(data.get(k), (int, float)) and not isinstance(data.get(k), bool)
                       for k in ("matrix_speed", "matrix_idle")):
                return self.json({"error": "prefs"}, 400)
            write_json(PREFS, clamp_prefs({**prefs(), **{k: data[k] for k in ("matrix_speed", "matrix_idle") if k in data}}))
            return self.json({"ok": True})
        if kind == "edit" and key == "login":
            token, why = EDITING.login(self.body().get("pin"))
            return self.json({"token": token, "why": why, "buttons": buttons() if token else []},
                             200 if token else 403)
        if kind == "edit" and key == "save":
            data = self.body()
            new = clean_buttons(data.get("buttons"))
            if not EDITING.valid(data.get("token")):
                return self.json({"error": "login"}, 403)
            if new is None:
                return self.json({"error": "invalid"}, 400)
            write_json(BUTTONS, new)
            return self.json({"ok": True})
        self.json({"error": "not found"}, 404)


# ---- phone -------------------------------------------------------------------

def phone_loop() -> None:
    """When a phone shows up on USB: forward the port, wake it and open the page."""
    connected: set[str] = set()
    while True:
        for term in TERMS.values():
            term.reap()
        found = {l.split()[0] for l in run(["adb", "devices"]).splitlines()[1:] if l.endswith("\tdevice")}
        for serial in found:                              # a quick USB reconnect drops the forward
            run(["adb", "-s", serial, "reverse", f"tcp:{PORT}", f"tcp:{PORT}"])
        for serial in found - connected:
            adb = ["adb", "-s", serial]
            run(adb + ["shell", "input", "keyevent", "KEYCODE_WAKEUP"])
            if "package:local.deckforge" in run(adb + ["shell", "pm", "list", "packages", "local.deckforge"]):
                run(adb + ["shell", "am", "start", "-n", "local.deckforge/.MainActivity"])
            else:
                run(adb + ["shell", "am", "start", "-a", "android.intent.action.VIEW",
                           "-d", f"http://localhost:{PORT}/"])
            print(f"deckforge: phone {serial} connected", flush=True)
        connected = found
        time.sleep(5)


def main() -> None:
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as e:
        raise SystemExit(f"deckforge: cannot listen on port {PORT}: {e}")
    if shutil.which("adb") and not os.environ.get("DECKFORGE_NO_PHONE"):
        threading.Thread(target=phone_loop, daemon=True).start()
    print(f"deckforge: http://localhost:{PORT}/", flush=True)
    try:
        server.serve_forever()
    finally:
        run(Terminal.TMUX + ["kill-server"])


if __name__ == "__main__":
    main()
