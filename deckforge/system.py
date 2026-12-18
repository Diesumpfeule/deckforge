"""Running programs. Everything goes through `RUN`, so tests can swap in a fake."""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


@dataclass
class Out:
    code: int
    out: str = ""
    err: str = ""

    @property
    def ok(self) -> bool:
        return self.code == 0


def _run(cmd: list[str], timeout: float = 10, stdin: str | None = None) -> Out:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=stdin)
        return Out(p.returncode, p.stdout.strip(), p.stderr.strip())
    except FileNotFoundError:
        return Out(127, "", f"{cmd[0]}: not installed")
    except subprocess.TimeoutExpired:
        return Out(124, "", f"{cmd[0]}: timed out")
    except OSError as e:
        return Out(126, "", str(e))


RUN = _run


def run(cmd: list[str], timeout: float = 10, stdin: str | None = None) -> Out:
    return RUN(cmd, timeout=timeout, stdin=stdin)


def have(program: str) -> bool:
    return shutil.which(program) is not None


def spawn(cmd: list[str] | str) -> subprocess.Popen | None:
    """Start a program that outlives the request (an app from a button, wayvnc)."""
    argv = ["sh", "-c", cmd] if isinstance(cmd, str) else cmd
    try:
        return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return None
