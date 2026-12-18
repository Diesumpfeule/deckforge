"""Version info and one-click updates from GitHub – the same way swayforge does it: the source copy
is pulled (own changes go into `git stash`, never lost), then its install.sh runs without questions.
The update runs detached from the server, because install.sh restarts the server."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
import time

from . import __version__, paths, system

URL = f"https://github.com/{paths.REPO}"


# Every version gets a name instead of a number: two English words picked from its commit
# (same commit → same name everywhere: Settings, the app, the update check).
_ADJ = ("amber", "arctic", "ashen", "autumn", "azure", "bold", "brisk", "bronze", "calm", "cedar", "cobalt",
        "copper", "coral", "crimson", "crystal", "dawn", "dusky", "ember", "emerald", "feral", "frosty",
        "gentle", "gilded", "golden", "granite", "hidden", "hollow", "humble", "indigo", "iron", "ivory",
        "jade", "keen", "lunar", "maple", "marble", "midnight", "misty", "mossy", "nimble", "noble", "ochre",
        "onyx", "pale", "polar", "quiet", "rapid", "rustic", "sable", "scarlet", "silent", "silver", "solar",
        "stormy", "sunny", "swift", "tidal", "velvet", "violet", "wandering", "wild", "winter", "woven", "zesty")
_NOUN = ("badger", "beacon", "birch", "bison", "breeze", "brook", "canyon", "cinder", "comet", "condor",
         "cove", "crane", "creek", "dune", "falcon", "fern", "fjord", "forge", "fox", "glacier", "grove",
         "harbor", "hawk", "heron", "hollow", "ibis", "island", "jaguar", "kestrel", "lagoon", "lantern",
         "lark", "lynx", "marten", "meadow", "mesa", "moth", "nebula", "otter", "owl", "panther", "pine",
         "prairie", "quartz", "raven", "reef", "ridge", "river", "salmon", "sparrow", "spruce", "summit",
         "thistle", "thunder", "tundra", "valley", "viper", "walrus", "willow", "wolf", "wren", "yak",
         "zephyr", "orca")


def codename(commit: str) -> str:
    """'b248872…' → 'Silver Otter'. '' when the commit is unknown."""
    c = (commit or "").strip().lower()
    try:
        n = int(c[:8], 16)
    except ValueError:
        return ""
    return f"{_ADJ[n % len(_ADJ)].title()} {_NOUN[(n // len(_ADJ)) % len(_NOUN)].title()}"


def local() -> dict:
    """What's installed (version.json written by install.sh): version, commit, date, source folder."""
    info = {"version": __version__, "commit": "", "date": "", "source": ""}
    try:
        info.update({k: str(v) for k, v in json.loads((paths.APP / "version.json").read_text()).items()
                     if k in info and v and v != "unknown"})
    except (OSError, ValueError, AttributeError):
        pass
    info["version"] = __version__
    info["name"] = codename(info["commit"])
    return info


def build() -> str:
    """Changes with every installed version: the device pages and the PC app reload when it does."""
    return local()["commit"] or __version__


_cache = {"t": 0.0, "commit": ""}
_lock = threading.Lock()


def remote(force: bool = False) -> str:
    """Newest commit on GitHub ('' when offline or without git). Asked at most every 10 minutes."""
    with _lock:
        if not force and time.time() - _cache["t"] < 600:
            return _cache["commit"]
    r = system.run(["git", "ls-remote", URL, "HEAD"], timeout=12)
    commit = r.out.split()[0] if r.ok and r.out.strip() else ""
    with _lock:
        _cache.update(t=time.time(), commit=commit)
    return commit


def verdict(info: dict, rem: str) -> str:
    """current | update | unknown"""
    if not rem or not info["commit"]:
        return "unknown"
    return "current" if rem.startswith(info["commit"]) or info["commit"].startswith(rem) else "update"


def running() -> bool:
    if paths.UPDATE_RESULT.exists():
        return False
    try:
        os.kill(int(paths.UPDATE_PID.read_text()), 0)
        return True
    except (OSError, ValueError):
        return False


def result() -> int | None:
    try:
        return int(paths.UPDATE_RESULT.read_text().strip())
    except (OSError, ValueError):
        return None


def status(check: bool = False) -> dict:
    """Installed version, GitHub's newest (asked when `check`, else the last answer) and the last update."""
    info = local()
    rem = remote(force=True) if check else _cache["commit"]
    try:
        log = paths.UPDATE_LOG.read_text(errors="replace")[-12000:]
    except OSError:
        log = ""
    return {"installed": info, "remote": rem[:7], "remote_name": codename(rem),
            "verdict": verdict(info, rem) if (check or _cache["t"]) else "unchecked",
            "running": running(), "result": result(), "log": log}


def pull_cmd(q: str) -> str:
    """Bring the source copy to GitHub's version, whatever happened to it locally: own changes go into
    `git stash`, a copy that went its own way is kept as a backup branch before it is reset."""
    return (
        f"st=$(date +%Y%m%d-%H%M); git -C {q} pull --ff-only -q || {{ "
        "echo '! your copy has own changes – saving them with git stash, then updating'; "
        f"git -C {q} -c user.name=deckforge -c user.email=deckforge@localhost stash push --include-untracked -m \"before update $st\" >/dev/null 2>&1; "
        f"git -C {q} pull --ff-only -q || {{ "
        "echo \"! your copy went its own way – keeping it as branch local-backup-$st\"; "
        f"git -C {q} branch \"local-backup-$st\" >/dev/null 2>&1; "
        f"git -C {q} fetch -q origin && git -C {q} reset -q --hard \"origin/$(git -C {q} rev-parse --abbrev-ref HEAD)\"; }}; "
        f"git -C {q} stash list | grep -q 'before update' && "
        f"echo '  your changes: git -C {q.strip(chr(39))} stash list   (get them back: stash pop)'; }}"
    )


def script() -> str:
    src = local()["source"]
    if not src or not os.path.isdir(os.path.join(src, ".git")):
        src = str(paths.SRC)
    q = shlex.quote(src)
    return (f"set -o pipefail; echo \"── updating deckforge in {src} ──\"; "
            f"if [ -d {q}/.git ]; then {pull_cmd(q)}; "
            f"else mkdir -p {shlex.quote(os.path.dirname(src))} && git clone -q {URL}.git {q}; fi && "
            f"bash {q}/install.sh --update </dev/null")


def start() -> str:
    """Start the update ('' when it started, else why not)."""
    if running():
        return "An update is already running"
    if not paths.APP.is_dir():
        return "deckforge isn't installed with install.sh here – update your copy with git pull"
    for f in (paths.UPDATE_RESULT, paths.UPDATE_PID):
        f.unlink(missing_ok=True)
    paths.UPDATE_PID.parent.mkdir(parents=True, exist_ok=True)
    done = shlex.quote(str(paths.UPDATE_RESULT))
    with open(paths.UPDATE_LOG, "w") as log:
        p = subprocess.Popen(["bash", "-c", f"{script()}; echo $? > {done}"], stdin=subprocess.DEVNULL,
                             stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    paths.UPDATE_PID.write_text(str(p.pid))
    threading.Thread(target=p.wait, daemon=True).start()        # no zombie while this server lives
    return ""
