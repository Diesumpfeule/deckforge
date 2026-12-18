"""The device as a second screen: a virtual output in Sway/Hyprland, shown on the device over USB.

  virtual output (swaymsg create_output / hyprctl output create headless)
    → wayvnc captures only that output, listening on 127.0.0.1
    → adb reverse makes it reachable on the device
    → AVNC (open-source VNC viewer) opens vnc://127.0.0.1:PORT and shows it fullscreen, with touch.

Move windows there like to any monitor. Unplugging the device removes the output again, so no window
ends up on a screen nobody sees.
"""
from __future__ import annotations

import socket
import threading
import time

from . import adb, compositor, devices, paths
from .system import have, run, spawn

AVNC = "com.gaurav.avnc"
BASE_PORT = 5910


class Screen:
    def __init__(self, serial: str, output: str, port: int, proc) -> None:
        self.serial, self.output, self.port, self.proc = serial, output, port, proc
        self.started = time.time()


_active: dict[str, Screen] = {}
_lock = threading.Lock()


def active() -> dict[str, dict]:
    with _lock:
        return {s: {"output": x.output, "port": x.port, "since": x.started} for s, x in _active.items()}


def missing() -> list[str]:
    """What the PC still needs for this."""
    out = []
    if not compositor.which():
        out.append("Sway or Hyprland (run deckforge inside your session)")
    if not have("wayvnc"):
        out.append("wayvnc (sudo dnf install wayvnc)")
    return out


def auto_scale(dpi: int, half: bool) -> float:
    """Windows the size they have on a desk monitor at arm's length: about 0.8 × the device's density,
    in quarter steps."""
    s = max(1.0, round(dpi / 160 * 0.8 * 4) / 4)
    return max(1.0, s / 2) if half else s


def geometry(info: dict, prefs: dict, orientation: str) -> tuple[int, int, float]:
    w, h = info.get("width") or 1920, info.get("height") or 1080
    long_, short = max(w, h), min(w, h)
    w, h = (short, long_) if orientation == "portrait" else (long_, short)
    half = prefs.get("resolution") == "half"
    if half:
        w, h = w // 2, h // 2
    scale = prefs.get("scale") or auto_scale(info.get("dpi") or 160, half)
    return w - w % 2, h - h % 2, float(scale)


def _free_port() -> int:
    used = {x.port for x in _active.values()}
    for p in range(BASE_PORT, BASE_PORT + 50):
        if p in used:
            continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise OSError("no free port for wayvnc")


def _listening(port: int, wait: float = 6) -> bool:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


def _keyboard() -> str:
    """Your keyboard layout for wayvnc (keys typed on the device's keyboard)."""
    out = run(["localectl", "status"]).out
    layout = variant = ""
    for line in out.splitlines():
        k, _, v = line.partition(":")
        if k.strip() == "X11 Layout":
            layout = v.strip().split(",")[0]
        elif k.strip() == "X11 Variant":
            variant = v.strip().split(",")[0]
    return f"{layout}-{variant}" if layout and variant else layout


def start(serial: str, log=print) -> bool:
    with _lock:
        if serial in _active:
            log("Already a second screen")
            return True
    need = missing()
    if need:
        log("✗ Needed first: " + ", ".join(need))
        return False
    d = devices.load(serial)
    info = d.get("info") or adb.info(serial)
    if not adb.has_package(serial, AVNC):
        log("Installing AVNC (VNC viewer) on the device …")
        try:
            from .setup import avnc_apk
            r = adb.install(serial, avnc_apk(), AVNC)
        except OSError as e:
            log(f"✗ Could not get AVNC ({e}) – install it from F-Droid on the device")
            return False
        if not r.ok:
            log(f"✗ Installing AVNC failed: {(r.err or r.out)[-200:]}")
            return False
    orientation = d["orientation"] if d["orientation"] != "auto" else "landscape"
    w, h, scale = geometry(info, d["display"], orientation)
    name = compositor.create_headless("deckforge-" + "".join(c for c in serial if c.isalnum())[-8:])
    if not name:
        log("✗ Could not add a virtual screen")
        return False
    r = compositor.configure(name, w, h, scale, d["display"]["side"], d["display"]["fps"])
    if not r.ok:
        log(f"  screen settings: {r.err or r.out}")
    port = _free_port()
    sock = paths.RUNTIME / f"deckforge-wayvnc-{port}.sock"
    argv = ["wayvnc", "-o", name, "-S", str(sock), "-f", str(d["display"]["fps"]), "-r"]
    kb = _keyboard()
    if kb:
        argv += ["-k", kb]
    proc = spawn(argv + ["127.0.0.1", str(port)])
    if not proc or not _listening(port):
        if proc:
            proc.kill()
        compositor.remove(name)
        log("✗ wayvnc did not start (run it by hand to see why: " + " ".join(argv) + ")")
        return False
    adb.reverse(serial, port)
    adb.wake(serial)
    adb.shell(serial, "am", "start", "-a", "android.intent.action.VIEW", "-d", f"vnc://127.0.0.1:{port}", AVNC)
    with _lock:
        _active[serial] = Screen(serial, name, port, proc)
    log(f"✓ Second screen {name}: {w}×{h} at scale {scale:g}, {d['display']['side']} of your screens")
    return True


def stop(serial: str, log=print, back_to_deck: bool = True, port: int | None = None) -> bool:
    with _lock:
        scr = _active.pop(serial, None)
    if not scr:
        return False
    if scr.proc and scr.proc.poll() is None:
        scr.proc.terminate()
        try:
            scr.proc.wait(3)
        except Exception:                                # noqa: BLE001
            scr.proc.kill()
    compositor.remove(scr.output)
    try:
        (paths.RUNTIME / f"deckforge-wayvnc-{scr.port}.sock").unlink()
    except OSError:
        pass
    if back_to_deck and serial in adb.devices():
        adb.reverse_remove(serial, scr.port)
        adb.shell(serial, "am", "force-stop", AVNC)
        if port:
            d = devices.load(serial)
            adb.open_deck(serial, port, d["orientation"])
    log(f"✓ Second screen {scr.output} removed")
    return True


def stop_all() -> None:
    for s in list(active()):
        stop(s, log=lambda *_: None, back_to_deck=False)


def toggle(serial: str, port: int, log=print) -> bool:
    if serial in active():
        return stop(serial, log, port=port)
    return start(serial, log)

