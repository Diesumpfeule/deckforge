"""Downloads (the deckforge app, AVNC). Only on request, never in the background."""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

UA = {"User-Agent": "deckforge"}


def download(url: str, dest: Path, timeout: float = 60) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:   # noqa: S310 – https only
        while chunk := r.read(1 << 16):
            f.write(chunk)
    if tmp.stat().st_size < 10_000:                       # an error page, not an APK
        tmp.unlink()
        raise OSError(f"{url}: download too small")
    tmp.replace(dest)
    return dest


def latest_asset(repo: str, suffix: str) -> str:
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                 headers={**UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:      # noqa: S310
        data = json.load(r)
    for a in data.get("assets", []):
        if a.get("name", "").endswith(suffix):
            return a["browser_download_url"]
    raise OSError(f"{repo}: no {suffix} in the latest release")
