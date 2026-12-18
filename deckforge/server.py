"""Two small web servers on 127.0.0.1:

- deck port (8765): the page the device shows. The device reaches it over USB (`adb reverse`); it can
  read its layout without commands, stats and the look, and press tiles by id.
- PC port (8766): the PC app. Never forwarded to a device; every API call needs this run's token.

Both check the Host header (no DNS rebinding) and want a custom header on POSTs (no other website can
send them without a CORS preflight, which is never answered).
"""
from __future__ import annotations

import json
import mimetypes
import re
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote

from . import (__version__, actions, adb, audio, auth, compositor, devices, display, icons, layouts, look, paths, prefs,
               setup, stats, terms, update)
from .system import have, run

STATIC = re.compile(r"^/static/([a-z0-9_-]+\.(?:js|css|svg|html))$")


class Deckforge:
    """What both servers share."""

    def __init__(self, port: int, pc_port: int) -> None:
        self.port, self.pc_port = port, pc_port
        self.pin = auth.Pin()
        self.token = auth.session_token()
        self.manager = devices.Manager(port, on_leave=self.device_left)
        self.terms = {"btop": terms.Terminal("btop", ["btop", "--force-utf"], [])}
        self.lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self._stats = (0.0, None)
        self.started = time.time()
        self.build = update.build()

    def device_left(self, serial: str) -> None:
        display.stop(serial, log=lambda *_: None, back_to_deck=False)

    def stats(self) -> dict:
        with self.lock:
            t, s = self._stats
            if s is None or time.monotonic() - t > 1.0:      # several devices poll – measure once a second
                s = stats.stats()
                self._stats = (time.monotonic(), s)
            return s

    def job(self, title: str, fn, *args) -> str:
        """Long things (setup, second screen) run in the background; the PC app shows their log."""
        jid = uuid.uuid4().hex[:12]
        j = {"title": title, "log": [], "done": False, "ok": None}
        self.jobs[jid] = j

        def work():
            try:
                j["ok"] = bool(fn(*args, j["log"].append))
            except Exception as e:                            # noqa: BLE001
                j["log"].append(f"✗ {type(e).__name__}: {e}")
                traceback.print_exc()
                j["ok"] = False
            j["done"] = True
        threading.Thread(target=work, daemon=True).start()
        return jid

    def reap(self) -> None:
        while True:
            time.sleep(5)
            for t in self.terms.values():
                t.reap()
            done = [k for k, j in self.jobs.items() if j["done"]]
            for k in done[:-30]:                              # keep the last 30 logs
                self.jobs.pop(k, None)


def revision(serial: str = "") -> float:
    """Changes when the layout, the settings or this device's settings change – the device reloads then."""
    files = [paths.LAYOUT, paths.PREFS]
    if serial and devices.SERIAL.match(serial):
        files.append(devices._file(serial))
    t = 0.0
    for f in files:
        try:
            t = max(t, f.stat().st_mtime)
        except OSError:
            pass
    return t


class Base(BaseHTTPRequestHandler):
    df: Deckforge
    hosts: set[str] = set()
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def reply(self, body: bytes, kind: str = "application/json", code: int = 200, cache: int = 0) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", f"max-age={cache}" if cache else "no-store")
        if kind.startswith("image/svg"):
            self.send_header("Content-Security-Policy", "script-src 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def json(self, data, code: int = 200) -> None:
        self.reply(json.dumps(data, ensure_ascii=False).encode(), code=code)

    def raw_body(self, limit: int) -> bytes | None:
        """An upload (a sound, a picture): the bytes, or None when too big."""
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return None
        if not 0 < size <= limit:
            return None
        return self.rfile.read(size)

    def image(self, file: str, cache: int = 0) -> None:
        f = Path(file) if file else None
        kind = mimetypes.guess_type(file)[0] if file else None
        if not f or not f.is_file() or not (kind or "").startswith("image/") or f.stat().st_size > 60 << 20:
            return self.reply(b"", "image/png", 404)
        self.reply(f.read_bytes(), kind, cache=cache)

    def body(self) -> dict:
        try:
            size = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(size)) if 0 < size <= 1 << 20 else {}
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def split(self) -> tuple[str, dict]:
        path, _, q = self.path.partition("?")
        return path, {k: v[0] for k, v in parse_qs(q).items()}

    def host_ok(self) -> bool:
        return self.headers.get("Host") in self.hosts

    def static(self, path: str) -> bool:
        if path == "/favicon.ico":
            self.reply(b"", "image/x-icon", 204)
            return True
        if path == "/font":                                   # not secret – the page loads it without the token
            self.font()
            return True
        if path == "/wallpaper":                              # the one picked in Look, nothing else
            self.image(look.wallpaper_file(), cache=86400)
            return True
        if path == "/api/icons":                              # the line icons (Lucide) for the icon pickers
            self.reply(json.dumps({k: v[:2] for k, v in icons.catalog().items()}, separators=(",", ":")).encode(),
                       cache=3600)
            return True
        if path in ("/", "/index.html"):
            path = "/static/" + self.page
        m = STATIC.match(path)
        if not m:
            return False
        f = paths.WEB / m[1]
        if not f.is_file():
            self.json({"error": "not found"}, 404)
            return True
        kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        self.reply(f.read_bytes(), kind + ("; charset=utf-8" if kind.startswith(("text/", "application/javascript")) else ""))
        return True

    def font(self) -> None:
        file = Path(look.font_file(look.current()["font"]))
        if file.is_file():
            kind = "font/otf" if file.suffix.lower() == ".otf" else "font/ttf"
            return self.reply(file.read_bytes(), kind)
        self.reply(b"", "font/ttf", 204)                         # no such font: the page keeps its own

    def term(self, name: str, q: dict) -> None:
        try:
            cols = min(max(int(q.get("cols", 100)), 40), 200)
            rows = min(max(int(q.get("rows", 30)), 10), 60)
        except ValueError:
            return self.json({"error": "size"}, 400)
        self.json({"html": self.df.terms[name].screen(cols, rows)})

    def cava(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for line in terms.cava_lines(paths.CONF / "cava-raw.conf"):
                self.wfile.write(line)
                self.wfile.flush()
        except OSError:                                    # the page left
            pass

    def common_get(self, path: str, q: dict) -> bool:
        if path == "/api/stats":
            serial = q.get("device", "")
            self.json({**self.df.stats(), "look": look.current(), "rev": revision(serial), "build": self.df.build,
                       "display": serial in display.active() if serial else False})
        elif path == "/api/cava":
            self.cava()
        elif path == "/api/sounds":
            self.json({"sounds": audio.sounds()})
        elif path == "/api/icon-guess":
            self.json({"icon": icons.guess(q.get("type", "cmd"), q.get("value", "")[:500], q.get("label", "")[:40])})
        elif path.startswith("/api/term/") and path[10:] in self.df.terms:
            self.term(path[10:], q)
        else:
            return False
        return True


class DeckHandler(Base):
    """What the device may do."""
    page = "deck.html"

    def do_GET(self) -> None:
        if not self.host_ok():
            return self.json({"error": "host"}, 403)
        path, q = self.split()
        if self.static(path) or self.common_get(path, q):
            return
        if path == "/api/deck":
            device = q.get("device", "*") or "*"
            if not layouts.DEVICE.match(device):
                device = "*"
            doc = layouts.load()
            k = layouts.resolve(doc, device, q.get("o", "landscape"))
            d = devices.load(device) if device != "*" else devices.DEFAULT
            prof = doc["profiles"][k]
            return self.json({"key": k, "profile": layouts.public(prof), "look": look.current(),
                              "icons": icons.drawings(icons.used(prof)), "emoji": icons.EMOJI,
                              "prefs": prefs.load(), "pin": self.df.pin.is_set(), "version": __version__,
                              "device": {"name": d.get("name", ""), "orientation": d.get("orientation", "landscape")}})
        if path == "/api/edit/doc":
            if not self.df.pin.valid(q.get("token")):
                return self.json({"error": "login"}, 403)
            return self.json({"doc": layouts.load(), "catalog": layouts.catalog()})
        self.json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        if not self.host_ok() or self.headers.get("X-Deckforge") != "1":
            return self.json({"error": "forbidden"}, 403)
        path, _ = self.split()
        data = self.body()
        if path == "/api/press":
            doc = layouts.load()
            page = data.get("page")
            tile = layouts.find_tile(doc, str(data.get("key", "")), page if isinstance(page, int) else -1,
                                     str(data.get("id", "")))
            if not tile or tile["kind"] != "button":
                return self.json({"error": "no such button"}, 404)
            serial = str(data.get("device", ""))
            serial = serial if devices.SERIAL.match(serial) and serial in self.df.manager.snapshot() else ""
            r = actions.press(tile, serial, self.port)
            return self.json({"ok": r.ok, "error": r.err[-300:] if not r.ok else ""}, 200 if r.ok else 500)
        if path.startswith("/api/media/") and path[11:] in actions.MEDIA:
            r = audio.toggle_mic() if path[11:] == "mic" else run(actions.MEDIA[path[11:]])
            return self.json({"ok": r.ok})
        if path == "/api/sound":                             # the soundboard widget: a sound by its file name
            name = str(data.get("name", ""))
            r = audio.stop() if name == "stop" else audio.play(name)
            return self.json({"ok": r.ok, "error": r.err}, 200 if r.ok else 404)
        if path == "/api/volume":
            r = audio.set_volume(str(data.get("target", "")), data.get("value"))
            return self.json({"ok": r.ok, "error": r.err}, 200 if r.ok else 400)
        if path == "/api/display/off":
            serial = str(data.get("device", ""))
            return self.json({"ok": display.stop(serial, log=lambda *_: None, port=self.port)})
        if path == "/api/edit/login":
            token, why = self.df.pin.login(data.get("pin"))
            return self.json({"token": token, "why": why}, 200 if token else 403)
        if path == "/api/edit/save":
            if not self.df.pin.valid(data.get("token")):
                return self.json({"error": "login"}, 403)
            try:
                layouts.save(data.get("doc"))
            except layouts.Invalid as e:
                return self.json({"error": str(e)}, 400)
            return self.json({"ok": True})
        self.json({"error": "not found"}, 404)

    @property
    def port(self) -> int:
        return self.df.port


class PcHandler(Base):
    """The PC app: everything, with this run's token."""
    page = "pc.html"

    def authed(self) -> bool:
        tok = self.headers.get("X-Deckforge-Token", "")
        return bool(tok) and tok == self.df.token

    def do_GET(self) -> None:
        if not self.host_ok():
            return self.json({"error": "host"}, 403)
        path, q = self.split()
        if self.static(path):
            return
        if path == "/api/image":                 # pictures for the wallpaper picker (<img> can't send headers)
            ok = q.get("t", "") == self.df.token and q.get("path", "") in look.wallpapers() + [look.desktop_wallpaper()]
            return self.image(q["path"], cache=3600) if ok else self.json({"error": "token"}, 403)
        if not self.authed():
            return self.json({"error": "token"}, 403)
        if self.common_get(path, q):
            return
        if path == "/api/soundboard":
            return self.json(self.soundboard())
        if path == "/api/wallpapers":
            return self.json({"files": look.wallpapers(), "desktop": look.desktop_wallpaper(),
                              "folder": str(look.pictures_dir() / "Wallpapers")})
        if path == "/api/state":
            return self.json(self.state())
        if path == "/api/layout":
            return self.json({"doc": layouts.load(), "catalog": layouts.catalog()})
        if path == "/api/look":
            return self.json({"settings": look.settings(), "current": look.current(), "styles": look.STYLES,
                              "themes": {k: {"label": v["label"], "dark": v.get("dark", True),
                                             "colors": v["colors"]} for k, v in look.themes().items()},
                              "keys": look.COLOR_KEYS, "desktop": (look.desktop() or ("", {}))[0],
                              "labels": look.LABELS, "icon_styles": look.ICON_STYLES, "wall_sources": look.WALL_SOURCES})
        if path == "/api/fonts":
            return self.json({"fonts": look.fonts()})
        if path == "/api/prefs":
            return self.json({"prefs": prefs.load(), "savers": prefs.SAVERS})
        if path == "/api/update":
            return self.json(update.status(check=q.get("check") == "1"))
        if path.startswith("/api/job/"):
            j = self.df.jobs.get(path[9:])
            return self.json(j or {"error": "no such job"}, 200 if j else 404)
        m = re.match(r"^/api/device/([A-Za-z0-9._:-]{1,64})/setup-plan$", path)
        if m:
            if m[1] not in self.df.manager.snapshot():
                return self.json({"error": "not connected"}, 409)
            return self.json({"debloat": setup.debloat_plan(m[1]), "steps": setup.STEPS, "power": setup.POWER,
                              "display": setup.DISPLAY, "timeouts": setup.TIMEOUTS, "stay_on": setup.STAY_ON,
                              "apk": paths.APK.is_file()})
        self.json({"error": "not found"}, 404)

    def soundboard(self) -> dict:
        p = prefs.load()
        return {"sounds": audio.sounds(), "mics": audio.microphones() if have("pactl") else [],
                "active": have("pactl") and audio.active(), "real_mic": audio.real_mic() if have("pactl") else "",
                "prefs": {k: v for k, v in p.items() if k.startswith("soundboard_")},
                "missing": [x for x in ("pactl", "pw-play") if not have(x)], "folder": str(paths.SOUNDS)}

    def state(self) -> dict:
        live = self.df.manager.snapshot()
        shown = display.active()
        out = []
        for serial in sorted(set(live) | set(devices.known())):
            d = devices.load(serial)
            info = (live.get(serial) or {}).get("info") or d.get("info") or {"serial": serial}
            out.append({"serial": serial, "status": (live.get(serial) or {}).get("status", "away"),
                        "info": info, "name": d["name"], "orientation": d["orientation"],
                        "autostart": d["autostart"], "display": d["display"], "display_on": serial in shown,
                        "setup_done": d["setup"].get("done", False), "changes": len(d["setup"].get("journal") or [])})
        return {"version": __version__, "build": self.df.build, "devices": out, "wm": compositor.which(), "adb": have("adb"),
                "display_missing": display.missing(), "apk": paths.APK.is_file(),
                "ports": {"deck": self.df.port, "pc": self.df.pc_port}}

    def do_POST(self) -> None:
        if not self.host_ok() or not self.authed():
            return self.json({"error": "forbidden"}, 403)
        path, _ = self.split()
        data = {} if path.endswith("/upload") else self.body()    # uploads are raw bytes
        if path == "/api/layout":
            try:
                layouts.save(data.get("doc"))
            except layouts.Invalid as e:
                return self.json({"error": str(e)}, 400)
            return self.json({"ok": True})
        if path == "/api/look":
            return self.json({"settings": look.save(data.get("settings") or {}), "current": look.current()})
        if path == "/api/prefs":
            return self.json({"prefs": prefs.save(data.get("prefs") or {})})
        if path == "/api/pin/reset":
            self.df.pin.reset()
            return self.json({"ok": True})
        if path == "/api/sounds/upload":
            name = audio.safe_name(unquote(self.headers.get("X-Filename", "")))
            blob = self.raw_body(40 << 20)
            if not name or blob is None:
                return self.json({"error": "an .mp3, .ogg, .opus, .wav or .flac file up to 40 MB"}, 400)
            paths.SOUNDS.mkdir(parents=True, exist_ok=True)
            dest, n = paths.SOUNDS / name, 2
            while dest.exists():
                stem, ext = name.rsplit(".", 1)
                dest, n = paths.SOUNDS / f"{stem} ({n}).{ext}", n + 1
            dest.write_bytes(blob)
            return self.json({"name": dest.name})
        if path == "/api/sounds/delete":
            f = audio.sound_path(str(data.get("name", "")))
            if f:
                f.unlink()
            return self.json({"ok": bool(f)})
        if path == "/api/sound":
            name = str(data.get("name", ""))
            r = audio.stop() if name == "stop" else audio.play(name)
            return self.json({"ok": r.ok, "error": r.err})
        if path == "/api/soundboard":
            keys = ("soundboard_mic", "soundboard_default", "soundboard_hear", "soundboard_volume", "soundboard_source")
            prefs.save({k: v for k, v in data.items() if k in keys})
            lines: list[str] = []
            audio.ensure(lines.append)
            return self.json({**self.soundboard(), "log": lines})
        if path == "/api/wallpaper/upload":
            name = re.sub(r"[^\w .()-]", "_", unquote(self.headers.get("X-Filename", "")).split("/")[-1]).strip(" .")[:100]
            blob = self.raw_body(60 << 20)
            if not name.lower().endswith(look.IMAGE_EXT) or blob is None:
                return self.json({"error": "a picture (png, jpg, webp, svg …) up to 60 MB"}, 400)
            d = paths.CONF / "wallpapers"
            d.mkdir(parents=True, exist_ok=True)
            (d / name).write_bytes(blob)
            s = look.save({**look.settings(), "wallpaper": {**look.settings()["wallpaper"], "source": "file",
                                                             "file": str(d / name)}})
            return self.json({"settings": s, "current": look.current()})
        if path == "/api/update":
            why = update.start()
            return self.json({"error": why} if why else {"ok": True}, 409 if why else 200)
        m = re.match(r"^/api/device/([A-Za-z0-9._:-]{1,64})/(setup|restore|display|settings|open|forget)$", path)
        if not m:
            return self.json({"error": "not found"}, 404)
        serial, what = m[1], m[2]
        connected = serial in self.df.manager.snapshot()
        if what == "settings":
            return self.json({"device": devices.update(serial, data)})
        if what == "forget":
            display.stop(serial, log=lambda *_: None, back_to_deck=False)
            try:
                devices._file(serial).unlink()
            except OSError:
                pass
            return self.json({"ok": True})
        if not connected:
            return self.json({"error": "the device is not connected"}, 409)
        if what == "open":
            d = devices.load(serial)
            adb.wake(serial)
            adb.open_deck(serial, self.df.port, d["orientation"])
            return self.json({"ok": True})
        if what == "setup":
            def go(log, s=serial, c=data.get("choices") or {}):
                ok = setup.run(s, c, log)
                self.df.manager.refresh(s)
                if c.get("app"):
                    adb.open_deck(s, self.df.port, devices.load(s)["orientation"])
                return ok
            return self.json({"job": self.df.job("Setup", go)})
        if what == "restore":
            return self.json({"job": self.df.job("Undo setup", lambda log: setup.restore(
                serial, log, bool(data.get("everything")))) })
        if what == "display":
            on = data.get("on")
            if on is None:
                on = serial not in display.active()
            fn = (lambda log: display.start(serial, log)) if on else \
                (lambda log: display.stop(serial, log, port=self.df.port))
            return self.json({"job": self.df.job("Second screen", fn)})


def make(handler: type[Base], df: Deckforge, port: int) -> ThreadingHTTPServer:
    cls = type(handler.__name__, (handler,), {"df": df, "hosts": {f"127.0.0.1:{port}", f"localhost:{port}"}})
    srv = ThreadingHTTPServer(("127.0.0.1", port), cls)
    srv.daemon_threads = True
    return srv


def serve(port: int = paths.DECK_PORT, pc_port: int = paths.PC_PORT, phone: bool = True) -> None:
    df = Deckforge(port, pc_port)
    try:
        deck, pc = make(DeckHandler, df, port), make(PcHandler, df, pc_port)
    except OSError as e:
        raise SystemExit(f"deckforge: cannot listen on {port}/{pc_port}: {e} (already running?)")
    layouts.load()                                         # takes deckforge 1's buttons over once
    threading.Thread(target=audio.ensure, daemon=True).start()   # the soundboard's microphone
    if phone and have("adb"):
        threading.Thread(target=df.manager.run, daemon=True).start()
    threading.Thread(target=df.reap, daemon=True).start()
    threading.Thread(target=pc.serve_forever, daemon=True).start()
    print(f"deckforge {__version__}: device page http://localhost:{port}/ · PC app: deckforge app", flush=True)
    try:
        deck.serve_forever()
    finally:
        display.stop_all()
        from .system import run
        run(terms.Terminal.TMUX + ["kill-server"])
