"""The PC app in its own window: GTK 4 + WebKitGTK when installed (Fedora: python3-gobject webkitgtk6.0),
else a browser in app mode, else the default browser."""
from __future__ import annotations

import shutil
import subprocess
import time
import urllib.request

from . import auth, paths

APP_ID = "deckforge"


def url() -> str:
    return f"http://127.0.0.1:{paths.PC_PORT}/#{auth.pc_token()}"


def server_up() -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{paths.PC_PORT}/static/pc.html", timeout=1).close()   # noqa: S310
        return True
    except OSError:
        return False


def ensure_server() -> bool:
    """The app needs the deckforge server (normally started with your session)."""
    if server_up():
        return True
    exe = shutil.which("deckforge") or str(paths.HOME / ".local/bin/deckforge")
    try:
        subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    for _ in range(40):
        time.sleep(0.25)
        if server_up():
            return True
    return False


def _dark() -> bool:
    """Is the current look dark? (by the brightness of its background colour)"""
    from . import look
    c = str(look.current().get("colors", {}).get("base", "#000000")).lstrip("#")
    try:
        r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return True
    return r * .299 + g * .587 + b * .114 < 128


def _webkit() -> bool:
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("WebKit", "6.0")
        from gi.repository import Gtk, WebKit
    except (ImportError, ValueError):
        return False
    app = Gtk.Application(application_id="local.deckforge.App")

    def activate(a):
        # drop-down lists and other native bits follow the GTK theme: dark when deckforge's look is dark
        gtk = Gtk.Settings.get_default()
        if gtk is not None:
            try:
                gtk.set_property("gtk-application-prefer-dark-theme", _dark())
            except TypeError:
                pass
        win = Gtk.ApplicationWindow(application=a, title="deckforge")
        win.set_default_size(1280, 820)
        view = WebKit.WebView()
        view.load_uri(url())
        win.set_child(view)
        win.present()
    app.connect("activate", activate)
    app.run([])
    return True


def run() -> int:
    if not ensure_server():
        print("deckforge: the server does not start – run `deckforge serve` to see why")
        return 1
    if _webkit():
        return 0
    for exe in ("chromium-browser", "chromium", "google-chrome", "brave-browser", "microsoft-edge"):
        if shutil.which(exe):
            subprocess.Popen([exe, f"--app={url()}", f"--class={APP_ID}", "--window-size=1280,820"],
                             start_new_session=True)
            return 0
    subprocess.Popen(["xdg-open", url()], start_new_session=True)
    return 0
