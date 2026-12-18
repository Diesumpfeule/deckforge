"""Layouts: defaults, checks, deckforge 1 buttons, what the device may see."""
import copy
import json
import unittest

from helpers import fresh_home


class Layouts(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        from deckforge import layouts, paths
        self.L, self.paths = layouts, paths

    def test_defaults_are_valid_and_saved(self):
        doc = self.L.load()
        self.assertEqual(set(doc["profiles"]), {"*|landscape", "*|portrait"})
        self.assertEqual(self.L.clean_doc(doc), doc)
        land = doc["profiles"]["*|landscape"]
        self.assertEqual([p["name"] for p in land["pages"]], ["Deck", "Monitor", "btop", "Matrix", "Visualizer", "Soundboard"])
        self.assertTrue(self.paths.LAYOUT.exists())
        self.assertIn("LibreWolf", json.dumps(doc))

    def test_v1_buttons_become_tiles(self):
        self.paths.CONF.mkdir(parents=True)
        self.paths.OLD_BUTTONS.write_text(json.dumps([
            {"label": "Steam", "icon": "🎮", "type": "cmd", "value": "steam"},
            {"label": "WS 3", "icon": "3", "type": "sway", "value": "workspace 3"},
            {"label": "Mon", "icon": "📈", "type": "view", "value": "mon"},
            {"label": "Play", "icon": "⏯", "type": "media", "value": "play"}]))
        deck = self.L.load()["profiles"]["*|landscape"]["pages"][0]["tiles"]
        buttons = [t for t in deck if t["kind"] == "button"]
        self.assertEqual([(b["label"], b["action"]["type"], b["action"]["value"]) for b in buttons],
                         [("Steam", "cmd", "steam"), ("WS 3", "wm", "workspace 3"), ("Mon", "page", "1"), ("Play", "media", "play")])

    def bad(self, mutate, word):
        doc = self.L.load()
        mutate(doc["profiles"]["*|landscape"])
        with self.assertRaises(self.L.Invalid) as e:
            self.L.clean_doc(doc)
        self.assertIn(word, str(e.exception))

    def test_checks(self):
        tiles = lambda p: p["pages"][0]["tiles"]
        self.bad(lambda p: tiles(p)[1].update(x=0, y=0), "overlap")
        self.bad(lambda p: tiles(p)[0].update(x=5, w=2), "outside")
        self.bad(lambda p: tiles(p)[0]["action"].update(type="rm"), "pick what it does")
        self.bad(lambda p: tiles(p)[0]["action"].update(value=""), "needs a command")
        self.bad(lambda p: tiles(p)[0]["action"].update(type="page", value="9"), "page doesn't exist")
        self.bad(lambda p: tiles(p)[0]["action"].update(type="keys", value="ctrl+$(rm)"), "keys like")
        self.bad(lambda p: tiles(p)[0]["action"].update(type="media", value="shutdown"), "media")
        self.bad(lambda p: p.update(cols=13), "cols")
        self.bad(lambda p: tiles(p)[0].update(color="url(x)"), "colour")
        self.bad(lambda p: tiles(p)[0].update(kind="widget", widget="shell"), "widget")
        doc = self.L.load()
        doc["profiles"]["bad key|landscape"] = doc["profiles"]["*|landscape"]
        with self.assertRaises(self.L.Invalid):
            self.L.clean_doc(doc)

    def test_widget_options_are_cleaned(self):
        doc = self.L.load()
        w = next(t for t in doc["profiles"]["*|landscape"]["pages"][0]["tiles"] if t.get("widget") == "clock")
        w["opts"] = {"seconds": 1, "evil": "x"}
        clean = self.L.clean_doc(doc)
        w2 = next(t for t in clean["profiles"]["*|landscape"]["pages"][0]["tiles"] if t.get("widget") == "clock")
        self.assertEqual(w2["opts"], {"seconds": True, "date": True})

    def test_device_sees_no_commands_and_presses_by_id(self):
        doc = self.L.load()
        pub = self.L.public(doc["profiles"]["*|landscape"])
        self.assertNotIn("librewolf", json.dumps(pub))
        tid = doc["profiles"]["*|landscape"]["pages"][0]["tiles"][0]["id"]
        self.assertEqual(self.L.find_tile(doc, "*|landscape", 0, tid)["action"]["value"], "librewolf")
        self.assertIsNone(self.L.find_tile(doc, "*|landscape", 7, tid))

    def test_own_layout_per_device(self):
        doc = self.L.load()
        self.assertEqual(self.L.resolve(doc, "R58N", "portrait"), "*|portrait")
        doc["profiles"]["R58N|portrait"] = copy.deepcopy(doc["profiles"]["*|portrait"])
        doc = self.L.save(doc)
        self.assertEqual(self.L.resolve(doc, "R58N", "portrait"), "R58N|portrait")
        self.assertEqual(self.L.resolve(doc, "other", "sideways"), "*|landscape")
        self.assertEqual(self.L.resolve(doc, "192.168.1.5:5555", "landscape"), "*|landscape")

    def test_broken_file_falls_back_and_stays(self):
        self.paths.CONF.mkdir(parents=True)
        self.paths.LAYOUT.write_text('{"profiles": {"*|landscape": {"cols": 99}}}')
        self.assertEqual(self.L.load()["profiles"]["*|landscape"]["cols"], 6)
        self.assertIn("99", self.paths.LAYOUT.read_text())


if __name__ == "__main__":
    unittest.main()
