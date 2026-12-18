"""deckforge – an old phone or tablet as stream deck, monitor and second screen.

  deckforge                       the PC app (starts the server if it isn't running)
  deckforge serve                 the server (started with Sway/Hyprland by install.sh)
  deckforge devices               connected and known devices
  deckforge setup SERIAL [--app] [--debloat] [--power] [--display]
                                  set a device up (no option = all, with the recommended choices)
  deckforge restore SERIAL [--everything]
                                  undo what setup changed
  deckforge display on|off SERIAL second screen on the device
  deckforge version
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

from . import __version__, auth, paths


def api(method: str, path: str, data: dict | None = None):
    req = urllib.request.Request(f"http://127.0.0.1:{paths.PC_PORT}{path}", method=method,
                                 data=json.dumps(data or {}).encode() if method == "POST" else None,
                                 headers={"X-Deckforge-Token": auth.pc_token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:          # noqa: S310 – loopback
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except ValueError:
            return {"error": str(e)}
    except OSError:
        raise SystemExit("deckforge is not running – start it with `deckforge serve` (or log in again)")


def follow(job: str) -> int:
    seen = 0
    while True:
        j = api("GET", f"/api/job/{job}")
        for line in j.get("log", [])[seen:]:
            print(line, flush=True)
        seen = len(j.get("log", []))
        if j.get("done") or "error" in j:
            return 0 if j.get("ok") else 1
        time.sleep(0.5)


def recommended(plan: dict, steps: set[str]) -> dict:
    choices: dict = {}
    if "app" in steps:
        choices["app"] = True
    if "debloat" in steps:
        choices["debloat"] = {"packages": [i["pkg"] for g in plan["debloat"]["groups"] if g["default"]
                                           for i in g["items"] if i["on"]]}
    if "power" in steps:
        choices["power"] = {k: True for k in plan["power"]}
    if "display" in steps:
        choices["display"] = {"lock": True, "timeout": 30, "animations": True, "dark": True, "stay_on": "deckforge"}
    return choices


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="deckforge", description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("app", help="the PC app")
    p = sub.add_parser("serve", help="the server")
    p.add_argument("--no-phone", action="store_true", help="don't look for devices (testing)")
    sub.add_parser("devices", help="connected and known devices")
    p = sub.add_parser("setup", help="set a device up")
    p.add_argument("serial")
    for s in ("app", "debloat", "power", "display"):
        p.add_argument(f"--{s}", action="store_true")
    p = sub.add_parser("restore", help="undo the setup")
    p.add_argument("serial")
    p.add_argument("--everything", action="store_true", help="also turn on listed apps that were off before")
    p = sub.add_parser("display", help="second screen")
    p.add_argument("state", choices=("on", "off"))
    p.add_argument("serial")
    sub.add_parser("version")
    a = ap.parse_args(argv)

    if a.cmd in (None, "app"):
        from . import gui
        return gui.run()
    if a.cmd == "serve":
        from . import server
        server.serve(phone=not a.no_phone)
        return 0
    if a.cmd == "version":
        print(f"deckforge {__version__}")
        return 0
    if a.cmd == "devices":
        st = api("GET", "/api/state")
        for d in st.get("devices", []):
            i = d["info"]
            extra = " · second screen" if d["display_on"] else ""
            print(f"{d['serial']:<20} {d['status']:<12} {d['name'] or i.get('model', '')} "
                  f"{i.get('width', '?')}×{i.get('height', '?')}{extra}")
        if not st.get("devices"):
            print("No device yet – plug one in with USB debugging on and allow this PC.")
        return 0
    if a.cmd == "setup":
        plan = api("GET", f"/api/device/{a.serial}/setup-plan")
        if "error" in plan:
            print(plan["error"], file=sys.stderr)
            return 1
        steps = {s for s in ("app", "debloat", "power", "display") if getattr(a, s)} or \
            {"app", "debloat", "power", "display"}
        r = api("POST", f"/api/device/{a.serial}/setup", {"choices": recommended(plan, steps)})
        return follow(r["job"]) if "job" in r else (print(r.get("error"), file=sys.stderr) or 1)
    if a.cmd == "restore":
        r = api("POST", f"/api/device/{a.serial}/restore", {"everything": a.everything})
        return follow(r["job"]) if "job" in r else (print(r.get("error"), file=sys.stderr) or 1)
    if a.cmd == "display":
        r = api("POST", f"/api/device/{a.serial}/display", {"on": a.state == "on"})
        return follow(r["job"]) if "job" in r else (print(r.get("error"), file=sys.stderr) or 1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
