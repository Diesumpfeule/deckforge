"""Who may change things.

- The PC app gets a random token at every start (in $XDG_RUNTIME_DIR, readable only by you); its port
  is never forwarded to the device.
- Editing on the device itself needs a PIN, because a button can run any command on this PC.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time

from . import paths
from .store import write_json


def new_pc_token() -> str:
    token = secrets.token_urlsafe(24)
    paths.RUNTIME.mkdir(parents=True, exist_ok=True)
    paths.TOKEN.write_text(token)
    os.chmod(paths.TOKEN, 0o600)
    return token


def session_token() -> str:
    """The token of this login session: kept when the server restarts (after an update, say), so an
    open deckforge window goes on working. $XDG_RUNTIME_DIR is emptied at logout."""
    try:
        st = paths.TOKEN.stat()
        tok = paths.TOKEN.read_text().strip()
        if st.st_uid == os.getuid() and not st.st_mode & 0o077 and len(tok) >= 24:
            return tok
    except OSError:
        pass
    return new_pc_token()


def pc_token() -> str:
    try:
        return paths.TOKEN.read_text().strip()
    except OSError:
        return ""


class Pin:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.tokens: dict[str, float] = {}
        self.fails, self.locked_until = 0, 0.0

    def is_set(self) -> bool:
        return paths.PIN.exists()

    @staticmethod
    def digest(pin: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 200_000).hex()

    def login(self, pin) -> tuple[str | None, str]:
        with self.lock:
            if time.monotonic() < self.locked_until:
                return None, "wait"
            if not isinstance(pin, str) or not (pin.isdigit() and 4 <= len(pin) <= 8):
                return None, "format"
            if not self.is_set():                          # the first one to ask sets it
                salt = secrets.token_hex(16)
                write_json(paths.PIN, {"salt": salt, "hash": self.digest(pin, salt)})
            else:
                try:
                    saved = json.loads(paths.PIN.read_text())
                    good = secrets.compare_digest(self.digest(pin, saved["salt"]), saved["hash"])
                except (OSError, ValueError, KeyError):
                    good = False
                if not good:
                    self.fails += 1
                    if self.fails >= 5:
                        self.fails, self.locked_until = 0, time.monotonic() + 60
                    return None, "wrong"
            self.fails = 0
            token = secrets.token_hex(16)
            now = time.monotonic()
            self.tokens = {t: e for t, e in self.tokens.items() if e > now}
            self.tokens[token] = now + 600
            return token, "ok"

    def valid(self, token) -> bool:
        with self.lock:
            return isinstance(token, str) and self.tokens.get(token, 0) > time.monotonic()

    def reset(self) -> None:
        """From the PC app: forget the PIN (the next one typed on the device is the new one)."""
        try:
            paths.PIN.unlink()
        except OSError:
            pass
        with self.lock:
            self.tokens.clear()
