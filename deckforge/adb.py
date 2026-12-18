"""Talking to the phone/tablet over USB (adb). No root, no Shizuku."""
from __future__ import annotations

import re
from pathlib import Path

from .system import Out, run

APP_ID = "local.deckforge"
APP_ACTIVITY = f"{APP_ID}/.MainActivity"


def adb(serial: str | None, *args: str, timeout: float = 15) -> Out:
    return run(["adb", *(["-s", serial] if serial else []), *args], timeout=timeout)


def shell(serial: str, *args: str, timeout: float = 15) -> Out:
    return adb(serial, "shell", *args, timeout=timeout)


def devices() -> dict[str, str]:
    """serial → state ('device', 'unauthorized', 'offline')."""
    out = {}
    for line in adb(None, "devices").out.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) == 2:
            out[parts[0]] = parts[1]
    return out


def prop(serial: str, name: str) -> str:
    return shell(serial, "getprop", name).out


def screen(serial: str) -> tuple[int, int, int]:
    """(width, height, dpi) of the panel in its natural orientation (an override wins, like Android does)."""
    size = shell(serial, "wm", "size").out
    dens = shell(serial, "wm", "density").out
    w = h = 0
    for m in re.finditer(r"(Physical|Override) size: (\d+)x(\d+)", size):
        w, h = int(m[2]), int(m[3])
    d = [int(x) for x in re.findall(r"(?:Physical|Override) density: (\d+)", dens)]
    return w, h, (d[-1] if d else 160)


def info(serial: str) -> dict:
    w, h, dpi = screen(serial)
    bat = shell(serial, "dumpsys", "battery").out
    level = re.search(r"level: (\d+)", bat)
    small = min(w, h) / (dpi / 160) if dpi else 0           # smallest width in dp: ≥ 600 is a tablet
    return {
        "serial": serial,
        "model": prop(serial, "ro.product.model") or serial,
        "maker": prop(serial, "ro.product.manufacturer"),
        "android": prop(serial, "ro.build.version.release"),
        "sdk": int(prop(serial, "ro.build.version.sdk") or 0),
        "width": w, "height": h, "dpi": dpi,
        "kind": "tablet" if small >= 600 else "phone",
        "battery": int(level[1]) if level else None,
        "app": has_package(serial, APP_ID),
    }


def packages(serial: str, *flags: str) -> set[str]:
    """Installed packages (`-d` disabled, `-e` enabled, `-3` your own apps)."""
    out = shell(serial, "pm", "list", "packages", *flags, timeout=30).out
    return {l.removeprefix("package:").strip() for l in out.splitlines() if l.startswith("package:")}


def has_package(serial: str, pkg: str) -> bool:
    return f"package:{pkg}" in shell(serial, "pm", "list", "packages", pkg).out.split()


def install(serial: str, apk: Path, package: str = "") -> Out:
    """Install or update. An app signed with another key can't be updated: with `package` given it is
    removed and installed again (deckforge and AVNC keep nothing on the device that would be lost)."""
    r = adb(serial, "install", "-r", str(apk), timeout=180)
    text = r.out + r.err
    if r.ok and "Success" in text:
        return r
    if package and ("INSTALL_FAILED_UPDATE_INCOMPATIBLE" in text or "signatures do not match" in text):
        adb(serial, "uninstall", package, timeout=60)
        return adb(serial, "install", str(apk), timeout=180)
    return r


def reverse(serial: str, port: int) -> bool:
    return adb(serial, "reverse", f"tcp:{port}", f"tcp:{port}").ok


def reverse_remove(serial: str, port: int) -> None:
    adb(serial, "reverse", "--remove", f"tcp:{port}")


def wake(serial: str) -> None:
    shell(serial, "input", "keyevent", "KEYCODE_WAKEUP")


def open_deck(serial: str, port: int, orientation: str = "auto") -> None:
    """The deckforge app with this device's layout, or the browser if the app isn't there."""
    if has_package(serial, APP_ID):
        shell(serial, "am", "start", "-n", APP_ACTIVITY, "--es", "device", serial,
              "--es", "orientation", orientation, "--ei", "port", str(port))
    else:
        shell(serial, "am", "start", "-a", "android.intent.action.VIEW",
              "-d", f"http://localhost:{port}/?device={serial}")
