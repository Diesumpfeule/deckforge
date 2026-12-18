"""The two servers: what the device may do, what only the PC app may do."""
import json
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

from helpers import Fake, fresh_home


def free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Servers(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        from deckforge import actions, layouts, server
        self.layouts = layouts
        self.fake = Fake().install()
        self.started = []
        mock.patch.object(actions.compositor, "exec_cmd", side_effect=lambda c: self.started.append(c) or True).start()
        self.addCleanup(mock.patch.stopall)
        self.port = free_port()
        self.pc_port = free_port()
        self.df = server.Deckforge(self.port, self.pc_port)
        self.deck = server.make(server.DeckHandler, self.df, self.port)
        self.pc = server.make(server.PcHandler, self.df, self.pc_port)
        for s in (self.deck, self.pc):
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.shutdown)

    def call(self, port, path, data=None, headers=None, host=None):
        h = {"Host": host or f"127.0.0.1:{port}", "Content-Type": "application/json", **(headers or {})}
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if data is not None else "GET",
                                     data=json.dumps(data).encode() if data is not None else None, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def jcall(self, *a, **k):
        code, body = self.call(*a, **k)
        return code, json.loads(body)

    DECK = {"X-Deckforge": "1"}

    def raw(self, port, path, blob, headers):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST", data=blob,
                                     headers={"Host": f"127.0.0.1:{port}", **headers})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_sounds_icons_wallpaper(self):
        from deckforge import audio, look, paths
        tok = {"X-Deckforge-Token": self.df.token}
        played = []
        mock.patch.object(audio, "have", lambda x: x == "pw-play").start()
        mock.patch.object(audio, "POPEN", side_effect=lambda argv, **kw: played.append(argv) or mock.Mock(poll=lambda: 0)).start()
        # the device: the list, play by name only, volume
        code, d = self.jcall(self.port, "/api/sounds")
        self.assertEqual([s["name"] for s in d["sounds"]], ["Ba-dum-tss.wav", "Buzzer.wav", "Ding.wav", "Tada.wav"])
        self.assertEqual(self.jcall(self.port, "/api/sound", {"name": "Ding.wav"}, self.DECK)[0], 200)
        self.assertEqual(self.jcall(self.port, "/api/sound", {"name": "../../.bashrc"}, self.DECK)[0], 404)
        self.assertEqual(len(played), 1)
        self.assertEqual(self.jcall(self.port, "/api/volume", {"target": "output", "value": 40}, self.DECK)[0], 200)
        self.assertTrue(self.fake.has(r"wpctl set-volume -l 1.5 @DEFAULT_AUDIO_SINK@ 40%"))
        # the PC app: upload (only sounds, a harmless name), delete
        code, d = self.raw(self.pc_port, "/api/sounds/upload", b"ID3" + b"0" * 100, {**tok, "X-Filename": "..%2F..%2Fhorn.mp3"})
        self.assertEqual((code, d["name"]), (200, "horn.mp3"))
        self.assertTrue((paths.SOUNDS / "horn.mp3").is_file())
        self.assertEqual(self.raw(self.pc_port, "/api/sounds/upload", b"#!/bin/sh", {**tok, "X-Filename": "x.sh"})[0], 400)
        self.assertEqual(self.raw(self.pc_port, "/api/sounds/upload", b"x", {"X-Filename": "y.mp3"})[0], 403)
        self.assertEqual(self.jcall(self.pc_port, "/api/sounds/delete", {"name": "horn.mp3"}, tok)[1], {"ok": True})
        # icons for the pickers, line icons in the device's layout
        code, icons = self.jcall(self.port, "/api/icons")
        self.assertIn("gamepad-2", icons)
        code, d = self.jcall(self.port, "/api/deck?device=*")
        self.assertIn("gamepad-2", d["icons"])
        self.assertEqual(self.jcall(self.pc_port, "/api/icon-guess?type=cmd&value=steam", None, tok)[1]["icon"], "lucide:gamepad-2")
        # wallpaper: only the picked file; the picker's pictures only with the token and from the list
        pic = self.home / "Pictures/Wallpapers/a.png"
        pic.parent.mkdir(parents=True)
        pic.write_bytes(b"\x89PNG" + b"0" * 50)
        self.assertEqual(self.call(self.port, "/wallpaper")[0], 404)
        look.save({"wallpaper": {"source": "file", "file": str(pic)}})
        self.assertEqual(self.call(self.port, "/wallpaper"), (200, pic.read_bytes()))
        q = f"/api/image?path={urllib.parse.quote(str(pic))}"
        self.assertEqual(self.call(self.pc_port, q)[0], 403)
        self.assertEqual(self.call(self.pc_port, q + "&t=" + self.df.token)[0], 200)
        self.assertEqual(self.call(self.pc_port, f"/api/image?path=/etc/passwd&t={self.df.token}")[0], 403)

    def test_device_page_and_layout(self):
        code, body = self.call(self.port, "/")
        self.assertEqual(code, 200)
        self.assertIn(b"/static/deck.js", body)
        code, d = self.jcall(self.port, "/api/deck?device=R58N&o=portrait")
        self.assertEqual((code, d["key"]), (200, "*|portrait"))
        self.assertNotIn("librewolf", json.dumps(d["profile"]))                     # no commands for the device
        for f in ("deck.js", "widgets.js", "grid.js", "editor.js", "common.css", "editor.css"):
            self.assertEqual(self.call(self.port, f"/static/{f}")[0], 200, f)
        self.assertEqual(self.call(self.port, "/static/../server.py")[0], 404)

    def test_press_by_id_only(self):
        doc = self.layouts.load()
        tile = doc["profiles"]["*|landscape"]["pages"][0]["tiles"][0]
        code, r = self.jcall(self.port, "/api/press", {"key": "*|landscape", "page": 0, "id": tile["id"]}, self.DECK)
        self.assertEqual((code, r["ok"]), (200, True))
        self.assertEqual(self.started, ["librewolf"])
        code, _ = self.jcall(self.port, "/api/press", {"key": "*|landscape", "page": 0, "id": "nope", "value": "rm -rf ~"}, self.DECK)
        self.assertEqual(code, 404)
        self.assertEqual(self.call(self.port, "/api/press", {"key": "*|landscape", "page": 0, "id": tile["id"]})[0], 403)
        self.assertEqual(self.call(self.port, "/api/deck", host="evil.example:8765")[0], 403)
        code, _ = self.jcall(self.port, "/api/media/play", {}, self.DECK)
        self.assertTrue(self.fake.has(r"playerctl play-pause"))

    def test_device_cannot_use_the_pc_api(self):
        self.assertEqual(self.call(self.port, "/api/layout", {"doc": {}}, self.DECK)[0], 404)
        self.assertEqual(self.call(self.pc_port, "/api/state")[0], 403)
        self.assertEqual(self.call(self.pc_port, "/api/state", headers={"X-Deckforge-Token": "guess"})[0], 403)
        self.assertEqual(self.call(self.pc_port, "/")[0], 200)                       # the page itself has no secrets

    def test_pc_app(self):
        tok = {"X-Deckforge-Token": self.df.token}
        code, st = self.jcall(self.pc_port, "/api/state", headers=tok)
        self.assertEqual((code, st["devices"]), (200, []))
        code, lay = self.jcall(self.pc_port, "/api/layout", headers=tok)
        doc = lay["doc"]
        tiles = doc["profiles"]["*|landscape"]["pages"][0]["tiles"]
        tiles.append({"id": "tnew", "x": 0, "y": 2, "w": 2, "h": 1, "kind": "button", "label": "OBS", "icon": "🎬",
                      "color": "red", "action": {"type": "keys", "value": "ctrl+shift+r"}})
        code, r = self.jcall(self.pc_port, "/api/layout", {"doc": doc}, tok)
        self.assertEqual((code, r), (200, {"ok": True}))
        tiles.append({**tiles[-1], "id": "tdup"})
        code, r = self.jcall(self.pc_port, "/api/layout", {"doc": doc}, tok)
        self.assertEqual(code, 400)
        self.assertIn("overlap", r["error"])
        code, lk = self.jcall(self.pc_port, "/api/look", {"settings": {"source": "theme", "theme": "nord", "style": "glass"}}, tok)
        self.assertEqual((lk["current"]["style"], lk["current"]["label"]), ("glass", "Nord"))
        code, p = self.jcall(self.pc_port, "/api/prefs", {"prefs": {"saver_idle": 5, "saver": "clock"}}, tok)
        self.assertEqual((p["prefs"]["saver_idle"], p["prefs"]["saver"]), (5, "clock"))
        code, r = self.jcall(self.pc_port, "/api/device/R58N/setup", {"choices": {}}, tok)
        self.assertEqual(code, 409)                                                  # not connected

    def test_pin_editing_on_the_device(self):
        code, r = self.jcall(self.port, "/api/edit/login", {"pin": "12"}, self.DECK)
        self.assertEqual((code, r["why"]), (403, "format"))
        code, r = self.jcall(self.port, "/api/edit/login", {"pin": "4711"}, self.DECK)      # first one sets it
        token = r["token"]
        code, d = self.jcall(self.port, f"/api/edit/doc?token={token}")
        self.assertIn("librewolf", json.dumps(d["doc"]))
        self.assertEqual(self.jcall(self.port, "/api/edit/doc?token=x")[0], 403)
        code, r = self.jcall(self.port, "/api/edit/login", {"pin": "0000"}, self.DECK)
        self.assertEqual(r["why"], "wrong")
        code, r = self.jcall(self.port, "/api/edit/save", {"token": token, "doc": d["doc"]}, self.DECK)
        self.assertEqual(r, {"ok": True})


if __name__ == "__main__":
    unittest.main()
