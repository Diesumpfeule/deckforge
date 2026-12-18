"""Line icons (Lucide, ISC licence – data/icons.json, built by tools/make_icons.py) in the theme's colours.

A tile's icon is "lucide:<name>", or any short text/emoji. With the look's icon style "line", emojis that
have a matching line icon are drawn as that icon – old layouts look new without touching them.
`guess()` picks an icon by itself: from the command, its .desktop file (name, categories) and the label.
"""
from __future__ import annotations

import configparser
import functools
import json
import os
import re
import shlex
from pathlib import Path

from . import paths

PREFIX = "lucide:"
NAME = re.compile(r"^[a-z0-9-]{1,48}$")

# emoji (without U+FE0F) → icon
EMOJI = {
    "🌐": "globe", "🦊": "globe", "🎮": "gamepad-2", "🕹": "gamepad-2", "💬": "message-circle", "🗨": "message-circle",
    "⛏": "pickaxe", "🦸": "swords", "⚔": "swords", "📝": "code", "💻": "laptop", "⌨": "terminal", "📁": "folder",
    "📂": "folder", "🗒": "notebook-pen", "📓": "notebook-pen", "🎵": "eighth-note", "🎶": "eighth-notes",
    "🎧": "headphones", "🎙": "mic", "🎤": "mic", "🔊": "volume-2", "🔉": "volume-1", "🔈": "volume", "🔇": "volume-x",
    "⏯": "play", "▶": "play", "⏸": "pause", "⏭": "skip-forward", "⏮": "skip-back", "⏹": "square", "📷": "camera",
    "📸": "camera", "🎬": "clapperboard", "📺": "tv", "🖥": "monitor", "🖱": "mouse", "⚙": "settings", "🔧": "wrench",
    "🛠": "wrench", "🔒": "lock", "🔓": "lock-open", "☕": "coffee", "⭐": "star", "❤": "heart", "🔥": "flame",
    "⚡": "zap", "☀": "sun", "🌙": "moon", "⏻": "power", "↻": "refresh-cw", "🔄": "refresh-cw", "✉": "mail",
    "📧": "mail", "📅": "calendar", "🧮": "calculator", "🐧": "bird", "🚀": "rocket", "🏆": "trophy", "👑": "crown",
    "💀": "skull", "👻": "ghost", "🤖": "bot", "🐱": "cat", "🐶": "dog", "✨": "sparkles", "⏱": "timer", "⏲": "timer",
    "⌛": "hourglass", "🔔": "bell", "📢": "megaphone", "🎉": "party-popper", "🥁": "drum", "🎸": "guitar",
    "🎹": "piano", "🤘": "hand-metal", "👍": "thumbs-up", "👎": "thumbs-down", "🖼": "image", "🎨": "palette",
    "📦": "box", "🔑": "key-round", "🛡": "shield-check", "🎓": "graduation-cap", "📡": "radio", "📻": "radio",
    "💡": "lightbulb", "✂": "scissors", "📋": "clipboard", "👁": "eye", "🏠": "house", "🔗": "link", "⬇": "download",
    "🎞": "film", "📹": "video", "🔴": "circle-dot", "⏺": "circle-dot", "🚫": "mic-off", "📱": "smartphone",
    "🗑": "trash", "😀": "face-grinning", "😂": "face-grinning", "🙂": "face-slightly-smiling", "❓": "circle-question-mark",
    "⚠": "triangle-exclamation-point", "📊": "chart-column", "📈": "chart-line", "🧪": "flask-conical", "🎲": "dices",
}

# words in a command, .desktop name/keywords or label → icon (first match wins, checked in this order)
WORDS = [
    (("librewolf", "firefox", "chromium", "chrome", "brave", "vivaldi", "browser", "zen-browser", "epiphany", "web"), "globe"),
    (("steam", "gamescope", "lutris", "bottles", "retroarch", "game"), "gamepad-2"),
    (("heroic", "legendary"), "swords"),
    (("prism", "minecraft", "multimc"), "pickaxe"),
    (("discord", "vesktop", "webcord", "telegram", "signal", "element", "whatsapp", "slack", "teams", "chat"), "message-circle"),
    (("kitty", "alacritty", "foot", "wezterm", "konsole", "gnome-terminal", "ptyxis", "xterm", "terminal"), "terminal"),
    (("thunar", "nautilus", "dolphin", "nemo", "pcmanfm", "yazi", "ranger", "files"), "folder"),
    (("codium", "vscodium", "code", "zed", "nvim", "vim", "emacs", "kate", "gedit", "editor", "ide", "intellij", "pycharm"), "code"),
    (("obsidian", "logseq", "joplin", "notes", "notion", "journal"), "notebook-pen"),
    (("spotify", "rhythmbox", "lollypop", "amberol", "strawberry", "music", "tidal", "deezer", "ncspot"), "eighth-notes"),
    (("vlc", "mpv", "celluloid", "totem", "video", "jellyfin", "plex", "kodi", "youtube", "freetube"), "clapperboard"),
    (("obs", "record", "recorder"), "circle-dot"),
    (("grim", "slurp", "flameshot", "screenshot", "spectacle"), "camera"),
    (("gimp", "krita", "inkscape", "pinta", "paint", "draw"), "palette"),
    (("blender",), "box"),
    (("freecad", "cad", "openscad", "kicad"), "drafting-compass"),
    (("prusa", "slicer", "cura", "orca", "bambu"), "printer"),
    (("thunderbird", "evolution", "geary", "mail"), "mail"),
    (("calc", "calculator", "qalculate"), "calculator"),
    (("libreoffice", "writer", "onlyoffice", "office", "document"), "file-text"),
    (("pavucontrol", "pwvucontrol", "easyeffects", "helvum", "qpwgraph", "mixer", "audio"), "sliders-horizontal"),
    (("btop", "htop", "top", "monitor", "resources"), "activity"),
    (("keepass", "keepassxc", "bitwarden", "password", "1password"), "key-round"),
    (("swaylock", "hyprlock", "lock", "loginctl"), "lock"),
    (("poweroff", "shutdown"), "power"),
    (("reboot", "restart", "reload"), "refresh-cw"),
    (("suspend", "sleep", "hibernate"), "moon"),
    (("logout", "exit"), "log-out"),
    (("settings", "control", "config", "swayforge", "hyprforge", "nwg"), "settings"),
    (("wallpaper",), "image"),
    (("transmission", "qbittorrent", "download"), "download"),
    (("claude", "chatgpt", "ollama", "ai"), "sparkles"),
    (("wifi", "network", "nm-connection-editor"), "wifi"),
    (("bluetooth", "blueman"), "bluetooth"),
    (("camera", "cheese", "snapshot", "webcam"), "camera"),
    (("weather",), "cloud-sun"),
    (("clock", "alarm", "timer"), "timer"),
]
CATEGORIES = [("WebBrowser", "globe"), ("Game", "gamepad-2"), ("InstantMessaging", "message-circle"),
              ("Chat", "message-circle"), ("TerminalEmulator", "terminal"), ("FileManager", "folder"),
              ("TextEditor", "file-pen"), ("IDE", "code"), ("Development", "code"), ("Email", "mail"),
              ("Player", "play"), ("Music", "eighth-notes"), ("Audio", "eighth-notes"), ("Video", "clapperboard"),
              ("Recorder", "circle-dot"), ("Graphics", "palette"), ("Photography", "camera"), ("Office", "file-text"),
              ("Calculator", "calculator"), ("Settings", "settings"), ("Monitor", "activity"), ("Security", "key-round"),
              ("Network", "wifi"), ("Education", "graduation-cap"), ("Science", "flask-conical"),
              ("System", "monitor-cog"), ("Utility", "wrench")]
BY_ACTION = {"cmd": "app-window", "wm": "layout-grid", "keys": "keyboard", "page": "panels-top-left",
             "display": "monitor-smartphone", "screensaver": "moon-star", "sound": "audio-lines"}
BY_MEDIA = {"prev": "skip-back", "play": "play", "next": "skip-forward", "vol_down": "volume-1", "vol_up": "volume-2",
            "mute": "volume-x", "mic": "mic-off"}
# icons the pages themselves use (media buttons, volume, editor tools …)
UI = {"volume-2", "volume-x", "mic", "mic-off", "skip-back", "play", "pause", "skip-forward", "pencil", "maximize",
      "audio-lines", "square", "upload", "trash", "eighth-note", "sliders-horizontal"}


@functools.lru_cache(maxsize=1)
def _all() -> dict:
    try:
        return json.loads((paths.PKG / "data/icons.json").read_text())["icons"]
    except (OSError, ValueError, KeyError):
        return {}


def exists(name: str) -> bool:
    return name in _all()


def catalog() -> dict:
    """name → [drawing, tags, categories] – for the editors' icon picker."""
    return _all()


def emoji_key(text: str) -> str:
    return text.replace("\ufe0f", "").strip()


def name_of(icon: str, style: str = "line") -> str:
    """The line icon a tile shows ('' = show the text as it is)."""
    if icon.startswith(PREFIX):
        return icon[len(PREFIX):] if exists(icon[len(PREFIX):]) else ""
    return EMOJI.get(emoji_key(icon), "") if style == "line" else ""


def drawings(names) -> dict:
    """name → SVG drawing, for the icons a page needs."""
    icons = _all()
    return {n: icons[n][0] for n in set(names) | UI if n in icons}


def used(profile: dict, style: str = "line") -> set[str]:
    out = set()
    for page in profile.get("pages", []):
        for t in page.get("tiles", []):
            n = name_of(t.get("icon", ""), style)
            if n:
                out.add(n)
    return out


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def _match_words(words: list[str]) -> str:
    joined = " ".join(words)
    for keys, icon in WORDS:
        for k in keys:
            if k in words or ("-" in k and k in joined) or (len(k) > 4 and any(w.startswith(k) for w in words)):
                return icon
    return ""


def _program(command: str) -> str:
    """'flatpak run com.discordapp.Discord --x' → 'com.discordapp.discord'; 'env A=1 steam' → 'steam'."""
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    parts = [p for p in parts if "=" not in p.split("/")[-1] and p not in ("env", "exec", "sh", "-c", "nohup", "setsid")]
    if parts[:2] == ["flatpak", "run"]:
        parts = [p for p in parts[2:] if not p.startswith("-")]
    return os.path.basename(parts[0]).lower() if parts else ""


def _desktop_dirs() -> list[Path]:
    data = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")]
    data += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    data += [str(Path.home() / ".local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share"]
    return [Path(d) / "applications" for d in data]


def _desktop(program: str) -> dict:
    """Name, keywords and categories of the program's .desktop file ({} if none)."""
    if not program:
        return {}
    for d in _desktop_dirs():
        try:
            files = list(d.glob("*.desktop"))
        except OSError:
            continue
        for f in files:
            if f.stem.lower() != program and not f.stem.lower().endswith("." + program):
                try:
                    text = f.read_text(errors="ignore")
                except OSError:
                    continue
                m = re.search(r"^Exec=(\S+)", text, re.M)
                if not m or os.path.basename(m[1]).lower() != program:
                    continue
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except (configparser.Error, KeyError, OSError, UnicodeDecodeError):
                continue
            return {"name": e.get("Name", ""), "keywords": e.get("Keywords", ""), "categories": e.get("Categories", "")}
    return {}


def guess(typ: str = "cmd", value: str = "", label: str = "") -> str:
    """An icon for a button, without asking: 'lucide:<name>'."""
    if typ == "media":
        return PREFIX + BY_MEDIA.get(value, "volume-2")
    if typ == "cmd":
        prog = _program(value)
        icon = _match_words(_words(prog.split(".")[-1]) + _words(label))
        if not icon:
            desk = _desktop(prog)
            icon = _match_words(_words(desk.get("name", "")) + _words(desk.get("keywords", "")))
            cats = desk.get("categories", "").split(";")
            icon = icon or next((i for c, i in CATEGORIES if c in cats), "")
        if not icon:
            icon = _match_words(_words(value))
        if not icon:                                   # a Lucide icon named like the label ("Calculator")
            icon = next((w for w in _words(label) if exists(w) and len(w) > 2), "")
        if icon:
            return PREFIX + icon
    elif typ in ("wm", "keys"):
        icon = _match_words(_words(label))
        if icon:
            return PREFIX + icon
    return PREFIX + BY_ACTION.get(typ, "app-window")
