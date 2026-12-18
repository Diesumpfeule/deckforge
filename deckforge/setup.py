"""Setting a device up over adb – each part can be picked on its own, and everything can be undone.

  app      install the deckforge app; it opens whenever the device is plugged in
  debloat  turn off apps (`pm disable-user` – nothing is uninstalled)
  power    airplane mode, Wi-Fi, Bluetooth, location and NFC off, battery protection (Samsung)
  display  lock screen off, screen timeout, brightness, animations off, dark mode, staying awake

What a step changes is written to the device's file first (old value included), so `restore` puts it
back the way it was – also after many setups.
"""
from __future__ import annotations

import time
from pathlib import Path

from . import adb, devices, net, paths
from .store import read_json

STEPS = {
    "app": "Install the deckforge app (opens when plugged in)",
    "debloat": "Turn off apps the deck doesn't need",
    "power": "Save power",
    "display": "Screen settings",
}
POWER = {
    "airplane": "Airplane mode on",
    "wifi": "Wi-Fi off",
    "bluetooth": "Bluetooth off",
    "location": "Location off",
    "nfc": "NFC off",
    "battery_protect": "Battery protection (Samsung: charge to 85 %)",
}
DISPLAY = {
    "lock": "No lock screen (only works without PIN/pattern)",
    "timeout": "Screen timeout",
    "brightness": "Brightness",
    "animations": "Animations off",
    "dark": "Dark mode",
    "stay_on": "While plugged in",
}
TIMEOUTS = (15, 30, 60, 120, 300, 600)                   # seconds
STAY_ON = {"deckforge": "deckforge decides (screen off when the PC is off)", "always": "Always on"}


def debloat_groups() -> list[dict]:
    return (read_json(paths.DEBLOAT, {}) or {}).get("groups", [])


def debloat_plan(serial: str) -> dict:
    """What can be turned off on this device: the known apps that are installed and on, by group,
    plus every other app (to pick by hand)."""
    enabled = adb.packages(serial, "-e")
    disabled = adb.packages(serial, "-d")
    groups, listed = [], set()
    for g in debloat_groups():
        items = [{"pkg": p, "label": lbl, "on": p in enabled} for p, lbl in g["packages"].items()
                 if p in enabled or p in disabled]
        listed |= set(g["packages"])
        if items:
            groups.append({"id": g["id"], "label": g["label"], "default": g["default"], "items": items})
    own = adb.packages(serial, "-3")
    keep = {adb.APP_ID, "com.gaurav.avnc"}
    other = sorted(p for p in enabled - listed - keep)
    return {"groups": groups, "other": [{"pkg": p, "user": p in own} for p in other], "disabled": sorted(disabled)}


class Journal:
    """The device's undo list. The first old value of a setting is kept (that's the original)."""

    def __init__(self, serial: str) -> None:
        self.serial = serial
        self.d = devices.load(serial)
        self.entries: list = self.d["setup"].get("journal") or []

    def has(self, kind: str, what) -> bool:
        return any(e.get("kind") == kind and e.get("what") == what for e in self.entries)

    def add(self, kind: str, what, old=None) -> None:
        if not self.has(kind, what):
            self.entries.append({"kind": kind, "what": what, "old": old})
            self.save()

    def save(self, done: bool | None = None) -> None:
        self.d["setup"]["journal"] = self.entries
        if done is not None:
            self.d["setup"]["done"] = done
            self.d["setup"]["when"] = int(time.time())
        devices.save(self.serial, self.d)


def _get(serial: str, ns: str, key: str) -> str | None:
    v = adb.shell(serial, "settings", "get", ns, key).out
    return None if v in ("", "null") else v


def _put(j: Journal, ns: str, key: str, value: str) -> bool:
    j.add("setting", [ns, key], _get(j.serial, ns, key))
    return adb.shell(j.serial, "settings", "put", ns, key, value).ok


class Runner:
    def __init__(self, serial: str, log) -> None:
        self.serial, self.log = serial, log
        self.j = Journal(serial)

    def sh(self, *args: str) -> bool:
        return adb.shell(self.serial, *args).ok

    # ── app ──
    def app(self, _opts) -> None:
        apk = paths.APK
        if not apk.is_file():
            self.log("Downloading the deckforge app …")
            try:
                net.download(paths.APK_URL, apk)
            except OSError as e:
                self.log(f"✗ Download failed ({e}) – build it yourself: android/build.sh")
                return
        r = adb.install(self.serial, apk, adb.APP_ID)
        self.log("✓ deckforge app installed" if r.ok else f"✗ Installing failed: {(r.err or r.out)[-300:]}")
        if r.ok:
            d = devices.load(self.serial)
            d["autostart"] = True
            d["app_sha"] = devices.apk_sha()
            devices.save(self.serial, d)

    # ── debloat ──
    def debloat(self, opts) -> None:
        pkgs = [p for p in (opts or {}).get("packages", []) if isinstance(p, str) and p not in (adb.APP_ID,)]
        on = adb.packages(self.serial, "-e")
        done = 0
        for p in pkgs:
            if p not in on:
                continue
            self.j.add("package", p)
            if self.sh("pm", "disable-user", "--user", "0", p):
                done += 1
            else:
                self.log(f"  {p}: can't be turned off on this device")
        self.log(f"✓ {done} app(s) turned off")

    # ── power ──
    def power(self, opts) -> None:
        o = opts or {}
        s = self.serial
        if o.get("airplane"):
            self.j.add("airplane", "airplane", _get(s, "global", "airplane_mode_on"))
            ok = self.sh("cmd", "connectivity", "airplane-mode", "enable")
            self.log("✓ Airplane mode on" if ok else "✗ Airplane mode: not possible over adb here")
        if o.get("wifi"):
            self.j.add("wifi", "wifi", _get(s, "global", "wifi_on"))
            self.log("✓ Wi-Fi off" if self.sh("svc", "wifi", "disable") else "✗ Wi-Fi: not possible")
        if o.get("bluetooth"):
            self.j.add("bluetooth", "bluetooth", _get(s, "global", "bluetooth_on"))
            ok = self.sh("cmd", "bluetooth_manager", "disable") or self.sh("svc", "bluetooth", "disable")
            self.log("✓ Bluetooth off" if ok else "✗ Bluetooth: not possible")
        if o.get("location"):
            was = adb.shell(s, "cmd", "location", "is-location-enabled").out
            self.j.add("location", "location", was or None)
            ok = self.sh("cmd", "location", "set-location-enabled", "false") or \
                _put(self.j, "secure", "location_mode", "0")
            self.log("✓ Location off" if ok else "✗ Location: not possible")
        if o.get("nfc"):
            state = adb.shell(s, "dumpsys", "nfc").out
            was = "true" if "mState=on" in state else "false" if "mState=off" in state else None
            self.j.add("nfc", "nfc", was)
            self.log("✓ NFC off" if self.sh("svc", "nfc", "disable") else "  NFC: this device has none")
        if o.get("battery_protect"):
            if _get(s, "global", "protect_battery") is None:
                self.log("  Battery protection: not on this device/One UI – Settings → Battery → Protect battery")
            else:
                _put(self.j, "global", "protect_battery", "1")
                self.log("✓ Battery protection on")

    # ── display ──
    def display(self, opts) -> None:
        o = opts or {}
        s = self.serial
        if o.get("lock"):
            was = adb.shell(s, "locksettings", "get-disabled").out
            self.j.add("lock", "lock", was or None)
            r = adb.shell(s, "locksettings", "set-disabled", "true")
            self.log("✓ No lock screen" if r.ok and "error" not in r.out.lower() else
                     "✗ Lock screen: remove the PIN/pattern on the device first")
        t = o.get("timeout")
        if isinstance(t, int) and t in TIMEOUTS:
            _put(self.j, "system", "screen_off_timeout", str(t * 1000))
            self.log(f"✓ Screen timeout {t} s")
        b = o.get("brightness")
        if isinstance(b, int) and 1 <= b <= 100:
            _put(self.j, "system", "screen_brightness_mode", "0")
            _put(self.j, "system", "screen_brightness", str(round(b * 255 / 100)))
            self.log(f"✓ Brightness {b} %")
        if o.get("animations"):
            for k in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
                _put(self.j, "global", k, "0")
            self.log("✓ Animations off")
        if o.get("dark"):
            was = adb.shell(s, "cmd", "uimode", "night").out
            self.j.add("night", "night", "yes" if "yes" in was else "no")
            self.log("✓ Dark mode" if self.sh("cmd", "uimode", "night", "yes") else "✗ Dark mode: not possible")
        so = o.get("stay_on")
        if so in STAY_ON:
            _put(self.j, "global", "stay_on_while_plugged_in", "0" if so == "deckforge" else "7")
            self.log("✓ " + STAY_ON[so])


def run(serial: str, choices: dict, log) -> bool:
    """Do the picked steps in a sensible order; `log` gets one line per thing done."""
    r = Runner(serial, log)
    for step in ("debloat", "power", "display", "app"):        # app last: it opens the deck
        if choices.get(step):
            log(f"── {STEPS[step]}")
            getattr(r, step)(choices.get(step) if isinstance(choices.get(step), dict) else {})
    r.j.save(done=True)
    log("Done.")
    return True


def restore(serial: str, log, everything_disabled: bool = False) -> bool:
    """Undo what setup changed, newest first. `everything_disabled` also turns on the listed apps that
    were off before (e.g. by deckforge 1's list)."""
    j = Journal(serial)
    s = serial
    for e in reversed(j.entries):
        kind, what, old = e.get("kind"), e.get("what"), e.get("old")
        if kind == "package":
            adb.shell(s, "pm", "enable", what)
        elif kind == "setting":
            ns, key = what
            adb.shell(s, "settings", *(["delete", ns, key] if old is None else ["put", ns, key, old]))
        elif kind == "airplane" and old in ("0", None):
            adb.shell(s, "cmd", "connectivity", "airplane-mode", "disable")
        elif kind == "wifi" and old not in ("0", None):
            adb.shell(s, "svc", "wifi", "enable")
        elif kind == "bluetooth" and old not in ("0", None):
            if not adb.shell(s, "cmd", "bluetooth_manager", "enable").ok:
                adb.shell(s, "svc", "bluetooth", "enable")
        elif kind == "location" and old == "true":
            adb.shell(s, "cmd", "location", "set-location-enabled", "true")
        elif kind == "nfc" and old == "true":
            adb.shell(s, "svc", "nfc", "enable")
        elif kind == "lock" and old == "false":
            adb.shell(s, "locksettings", "set-disabled", "false")
        elif kind == "night" and old == "no":
            adb.shell(s, "cmd", "uimode", "night", "no")
    n = len(j.entries)
    if everything_disabled:                         # only apps from the lists – never ones the maker turned off
        listed = {p for g in debloat_groups() for p in g["packages"]}
        off = adb.packages(s, "-d") & listed
        for p in sorted(off):
            adb.shell(s, "pm", "enable", p)
        log(f"✓ {len(off)} turned-off app(s) back on")
    j.entries = []
    j.save(done=False)
    log(f"✓ {n} change(s) undone")
    return True


def avnc_apk() -> Path:
    """AVNC (open-source VNC viewer) for the second screen, downloaded once from its GitHub releases."""
    dest = paths.CACHE / "avnc.apk"
    if not dest.is_file():
        url = net.latest_asset("gujjwal00/avnc", ".apk")
        net.download(url, dest)
    return dest
