"""The phones and tablets: what deckforge knows about each, and the loop that notices them on USB."""
from __future__ import annotations

import hashlib
import re
import threading

from . import adb, paths
from .store import read_json, write_json

ORIENTATIONS = ("auto", "landscape", "portrait")
DEFAULT = {"name": "", "orientation": "landscape", "autostart": True, "app_sha": "", "setup": {"done": False, "journal": []},
           "display": {"side": "right", "scale": 0, "fps": 60, "resolution": "native"}}
SERIAL = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


def _file(serial: str):
    return paths.DEVICES / (re.sub(r"[^A-Za-z0-9._-]", "_", serial) + ".json")


_sha: dict = {}


def apk_sha() -> str:
    """Fingerprint of the downloaded Android app ('' when there is none)."""
    try:
        st = paths.APK.stat()
    except OSError:
        return ""
    key = (st.st_mtime_ns, st.st_size)
    if _sha.get("key") != key:
        _sha.update(key=key, sha=hashlib.sha256(paths.APK.read_bytes()).hexdigest())
    return _sha["sha"]


def update_app(serial: str, d: dict) -> None:
    """A newer deckforge app was downloaded (update): put it on the device that has the old one."""
    sha = apk_sha()
    if not sha or d.get("app_sha") == sha:
        return
    r = adb.install(serial, paths.APK, adb.APP_ID)
    print(f"deckforge: {serial}: app {'updated' if r.ok else 'update failed: ' + (r.err or r.out)[-200:]}", flush=True)
    if r.ok:
        d["app_sha"] = sha
        save(serial, d)


def load(serial: str) -> dict:
    raw = read_json(_file(serial), {}) or {}
    d = {**DEFAULT, **{k: v for k, v in raw.items() if k in DEFAULT or k == "info"}}
    d["display"] = {**DEFAULT["display"], **(raw.get("display") or {})}
    d["setup"] = {**DEFAULT["setup"], **(raw.get("setup") or {})}
    return d


def save(serial: str, d: dict) -> None:
    write_json(_file(serial), d)


def update(serial: str, changes: dict) -> dict:
    """Name, orientation, autostart, second-screen settings – checked here."""
    d = load(serial)
    if isinstance(changes.get("name"), str):
        d["name"] = changes["name"].strip()[:40]
    if changes.get("orientation") in ORIENTATIONS:
        d["orientation"] = changes["orientation"]
    if isinstance(changes.get("autostart"), bool):
        d["autostart"] = changes["autostart"]
    disp = changes.get("display")
    if isinstance(disp, dict):
        from .compositor import SIDES
        if disp.get("side") in SIDES:
            d["display"]["side"] = disp["side"]
        if disp.get("resolution") in ("native", "half"):
            d["display"]["resolution"] = disp["resolution"]
        s = disp.get("scale")
        if isinstance(s, (int, float)) and not isinstance(s, bool) and (s == 0 or 0.5 <= s <= 4):
            d["display"]["scale"] = round(float(s), 2)
        f = disp.get("fps")
        if isinstance(f, int) and not isinstance(f, bool) and 10 <= f <= 120:
            d["display"]["fps"] = f
    save(serial, d)
    return d


def known() -> list[str]:
    out = []
    for f in sorted(paths.DEVICES.glob("*.json")) if paths.DEVICES.is_dir() else []:
        info = (read_json(f, {}) or {}).get("info") or {}
        if SERIAL.match(str(info.get("serial", ""))):
            out.append(info["serial"])
    return out


class Manager:
    """Every few seconds: which devices are on USB. A new one gets the port forwarded, is woken up and
    shows its deck; one that left loses its second screen."""

    def __init__(self, port: int, on_leave=None, interval: float = 4) -> None:
        self.port, self.on_leave, self.interval = port, on_leave, interval
        self.lock = threading.Lock()
        self.state: dict[str, dict] = {}            # serial → {"status", "info"}
        self.stop = threading.Event()

    def snapshot(self) -> dict[str, dict]:
        with self.lock:
            return {k: dict(v) for k, v in self.state.items()}

    def tick(self) -> None:
        found = adb.devices()
        with self.lock:
            old = dict(self.state)
        new: dict[str, dict] = {}
        for serial, st in found.items():
            if not SERIAL.match(serial):
                continue
            if st != "device":
                new[serial] = {"status": st, "info": old.get(serial, {}).get("info") or {"serial": serial}}
                continue
            adb.reverse(serial, self.port)                # a quick USB reconnect drops the forward
            if serial in old and old[serial]["status"] == "device":
                new[serial] = old[serial]
                continue
            info = adb.info(serial)
            d = load(serial)
            d["info"] = info
            save(serial, d)
            new[serial] = {"status": "device", "info": info}
            if info.get("app"):
                update_app(serial, d)
            if d["autostart"]:
                adb.wake(serial)
                adb.open_deck(serial, self.port, d["orientation"])
            print(f"deckforge: {info.get('model', serial)} ({serial}) connected", flush=True)
        for serial in set(old) - set(new):
            print(f"deckforge: {serial} left", flush=True)
            if self.on_leave:
                self.on_leave(serial)
        with self.lock:
            self.state = new

    def refresh(self, serial: str) -> None:
        """Read the device again (after setup installed the app, for example)."""
        with self.lock:
            if serial in self.state and self.state[serial]["status"] == "device":
                self.state[serial]["info"] = adb.info(serial)

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception as e:                       # noqa: BLE001 – the loop must go on
                print(f"deckforge: device loop: {type(e).__name__}: {e}", flush=True)
            self.stop.wait(self.interval)
