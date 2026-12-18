"""The pages in a real browser (headless Chrome): the deck on a device, the editor, the PC app.
Skipped without playwright + Chrome (CI has both)."""
import json
import os
import shutil
import subprocess
import threading
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, Fake, fresh_home

CHROME = os.environ.get("DECKFORGE_CHROME") or shutil.which("google-chrome") or shutil.which("chromium") or ""
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Grid(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_grid_maths(self):
        js = f"""
const G = require({json.dumps(str(ROOT / 'deckforge/web/grid.js'))});
const a = {{id: "a", x: 0, y: 0, w: 2, h: 2}}, b = {{id: "b", x: 2, y: 0, w: 1, h: 1}};
const out = {{
  fits: [G.fits([a, b], {{id: "c", x: 1, y: 1, w: 1, h: 1}}, 4, 3), G.fits([a, b], {{id: "a", x: 1, y: 0, w: 2, h: 2}}, 4, 3),
         G.fits([a], {{id: "c", x: 3, y: 2, w: 2, h: 1}}, 4, 3)],
  free: G.findFree([a, b], 2, 1, 4, 3),
  regrid: G.regrid([a, b], 2, 2), shrink: G.regrid([{{id: "a", x: 0, y: 0, w: 4, h: 3}}], 2, 2),
  cell: G.cellAt(150, 10, 400, 300, 4, 3, 0),
}};
console.log(JSON.stringify(out));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["fits"], [False, False, False])
        self.assertEqual(out["free"], {"x": 2, "y": 1, "w": 2, "h": 1})
        self.assertIsNone(out["regrid"])                         # b can't stay without overlapping a
        self.assertEqual(out["shrink"], [{"id": "a", "x": 0, "y": 0, "w": 2, "h": 2}])
        self.assertEqual(out["cell"], {"x": 1, "y": 0})


@unittest.skipUnless(sync_playwright and CHROME and Path(CHROME).exists(), "playwright/Chrome not available")
class Pages(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        from deckforge import actions, layouts, paths, server
        self.layouts, self.paths = layouts, paths
        self.fake = Fake([(r"fc-match", ""), (r"fc-list", "DejaVu Sans Mono\nNoto Sans")]).install()
        from deckforge import audio
        self.played = []
        mock.patch.object(audio, "have", lambda x: x in ("pw-play", "wpctl")).start()
        mock.patch.object(audio, "POPEN", side_effect=lambda argv, **kw: self.played.append(argv) or mock.Mock(poll=lambda: 0)).start()
        self.started = []
        mock.patch.object(actions.compositor, "exec_cmd", side_effect=lambda c: self.started.append(c) or True).start()
        self.addCleanup(mock.patch.stopall)
        self.port, self.pc_port = free_port(), free_port()
        self.df = server.Deckforge(self.port, self.pc_port)
        for h, p in ((server.DeckHandler, self.port), (server.PcHandler, self.pc_port)):
            s = server.make(h, self.df, p)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        self.addCleanup(self.pw.stop)
        self.addCleanup(self.browser.close)
        self.errors = []

    def page(self, w, h):
        p = self.browser.new_page(viewport={"width": w, "height": h})
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        return p

    def test_deck(self):
        p = self.page(1280, 600)
        p.add_init_script("delete AbortSignal.timeout")          # like an older Android WebView (Chrome < 103)
        p.goto(f"http://localhost:{self.port}/?device=*")
        p.wait_for_selector("#grid .tile.btn")
        css = p.evaluate("""() => [getComputedStyle(document.documentElement).getPropertyValue('--mx-accent-clear-12').trim(),
                                   document.querySelector('#grid .tile').style.getPropertyValue('--cw')]""")
        self.assertRegex(css[0], r"^rgba\(\d+,\d+,\d+,0\.12\)$")
        self.assertRegex(css[1], r"^\d+(\.\d+)?px$")
        self.assertEqual(p.locator("#nav button:not(.tool)").count(), 6)
        self.assertGreater(p.locator("#grid .tile.btn .ic svg").count(), 5)     # line icons, not emoji
        p.locator("#grid .tile.btn").first.click()
        p.wait_for_timeout(300)
        self.assertEqual(self.started, ["librewolf"])
        p.locator("#nav button", has_text="Monitor").click()
        p.wait_for_selector("#grid .w.cpu .big")
        p.wait_for_timeout(2500)                                  # one stats round
        self.assertRegex(p.locator("#grid .w.cpu .big").inner_text(), r"\d+ %")
        p.set_viewport_size({"width": 600, "height": 1100})        # turned: the portrait layout
        p.wait_for_timeout(800)
        self.assertEqual(p.locator("#grid").evaluate("g => getComputedStyle(g).gridTemplateColumns.split(' ').length"), 4)
        # editing on the device: PIN, editor, save
        p.locator("#nav .tool[title=Edit]").click()
        for k in "4711":
            p.locator(".ed-pad button", has_text=k).click()
        p.locator(".ed-pad button", has_text="OK").click()
        p.wait_for_selector(".ed-grid .tile")
        p.locator(".ed-primary", has_text="Save").click()
        p.wait_for_selector("#editor", state="hidden")
        self.assertEqual(self.errors, [])

    def test_soundboard_slider_and_wallpaper(self):
        from deckforge import look
        pic = self.home / "Pictures/Wallpapers/sky.svg"
        pic.parent.mkdir(parents=True)
        pic.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="9"><rect width="16" height="9" fill="#357"/></svg>')
        look.save({"wallpaper": {"source": "file", "file": str(pic), "dim": 20}})
        p = self.page(1280, 600)
        p.goto(f"http://localhost:{self.port}/?device=*")
        p.wait_for_selector("#grid .tile.btn")
        self.assertFalse(p.locator("#wall").is_hidden())                       # Deck: with wallpaper
        p.locator("#nav button", has_text="Matrix").click()
        p.wait_for_timeout(200)
        self.assertTrue(p.locator("#wall").is_hidden())                        # Matrix: without
        p.locator("#nav button", has_text="Soundboard").click()
        p.wait_for_selector(".w.sounds .pad")
        self.assertEqual(p.locator(".w.sounds .pad").count(), 4)              # the example sounds
        p.locator(".w.sounds .pad", has_text="Tada").click()
        p.wait_for_timeout(400)
        self.assertEqual(len(self.played), 1)
        self.assertTrue(self.played[0][0] == "pw-play" and self.played[0][-1].endswith("Tada.wav"), self.played)
        box = p.locator(".w.slider").bounding_box()                             # drag the soundboard volume to ~25 %
        p.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] / 2)
        p.mouse.down()
        p.mouse.move(box["x"] + box["width"] * 0.25, box["y"] + box["height"] / 2, steps=5)
        p.mouse.up()
        p.wait_for_timeout(400)
        from deckforge import prefs
        self.assertAlmostEqual(prefs.load()["soundboard_volume"], 25, delta=4)
        self.assertEqual(p.locator("#nav button.on").inner_text(), "Soundboard")   # no page swipe
        self.assertEqual(self.errors, [])

    def test_pc_app_editor_and_look(self):
        p = self.page(1400, 900)
        p.goto(f"http://127.0.0.1:{self.pc_port}/#{self.df.token}")
        p.wait_for_selector("text=No device yet")
        p.locator("#nav button", has_text="Layout").click()
        p.wait_for_selector(".ed-grid .ed-cell")
        # add a button in an empty cell and give it a command
        p.locator(".ed-grid .ed-cell").first.click()
        p.locator(".ed-side button", has_text="+ Button").click()
        p.locator(".ed-side textarea").fill("obs --startrecording")
        p.locator(".ed-side textarea").dispatch_event("change")
        p.locator(".ed-side input").first.fill("Record")
        p.locator(".ed-side input").first.dispatch_event("change")
        p.wait_for_timeout(300)
        self.assertEqual(p.locator(".ed-icon-now svg").count(), 1)          # picked by itself: circle-dot
        p.locator(".ed-icon-q").fill("rocket")
        p.wait_for_selector(".ed-icons button[title=rocket]")
        p.locator(".ed-icons button[title=rocket]").click()
        # drag the first tile onto the last free cell
        tile = p.locator(".ed-grid .tile[data-id]").first
        tid = tile.get_attribute("data-id")
        cell = p.locator(".ed-grid .ed-cell").last.bounding_box()
        box = tile.bounding_box()
        p.mouse.move(box["x"] + 20, box["y"] + 20)
        p.mouse.down()
        p.mouse.move(cell["x"] + 20, cell["y"] + 20, steps=6)
        p.mouse.up()
        p.locator(".ed-top button", has_text="Save").click()
        p.wait_for_timeout(300)
        p.wait_for_selector(".ed-msg:has-text('Saved – the devices')")
        doc = json.loads(self.paths.LAYOUT.read_text())
        tiles = doc["profiles"]["*|landscape"]["pages"][0]["tiles"]
        rec = [t for t in tiles if t["kind"] == "button" and t["label"] == "Record"]
        self.assertEqual(rec[0]["action"], {"type": "cmd", "value": "obs --startrecording"})
        self.assertEqual(rec[0]["icon"], "lucide:rocket")
        moved = next(t for t in tiles if t["id"] == tid)
        self.assertNotEqual((moved["x"], moved["y"]), (0, 0))
        # look: pick the Classic 98 style
        p.locator("#nav button", has_text="Look").click()
        p.locator(".style", has_text="Classic 98").click()
        p.wait_for_timeout(600)
        self.assertEqual(json.loads(self.paths.LOOK.read_text())["style"], "bevel")
        p.locator(".kv select").filter(has_text="Beside the icon").select_option("right")
        p.wait_for_timeout(600)
        self.assertEqual(json.loads(self.paths.LOOK.read_text())["tiles"]["label"], "right")
        # sounds: the examples are there, an upload adds one
        p.locator("#nav button", has_text="Sounds").click()
        p.wait_for_selector(".snd")
        self.assertEqual(p.locator(".snd").count(), 4)
        mp3 = self.home / "Airhorn.mp3"
        mp3.write_bytes(b"ID3" + b"\0" * 2000)
        p.locator("input[type=file]").set_input_files(str(mp3))
        p.wait_for_function("document.querySelectorAll('.snd').length === 5")
        self.assertTrue((self.paths.SOUNDS / "Airhorn.mp3").is_file())
        p.locator("#nav button", has_text="Settings").click()
        p.wait_for_selector("text=Screensaver")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
