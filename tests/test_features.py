"""Line icons, the soundboard and its microphone, wallpaper, volume, new things in old layouts."""
import json
import unittest
from unittest import mock

from helpers import Fake, fresh_home


class Icons(unittest.TestCase):
    def setUp(self):
        fresh_home()
        from deckforge import icons
        self.icons = icons

    def test_every_named_icon_exists(self):
        i = self.icons
        names = set(i.EMOJI.values()) | {n for _, n in i.WORDS} | {n for _, n in i.CATEGORIES} | \
            set(i.BY_ACTION.values()) | set(i.BY_MEDIA.values()) | i.UI
        self.assertEqual(sorted(n for n in names if not i.exists(n)), [])
        self.assertGreater(len(i.catalog()), 1500)

    def test_guess_from_command_label_and_desktop_file(self):
        g = self.icons.guess
        self.assertEqual(g("cmd", "steam", "Steam"), "lucide:gamepad-2")
        self.assertEqual(g("cmd", "flatpak run com.discordapp.Discord", "Discord"), "lucide:message-circle")
        self.assertEqual(g("cmd", "flatpak run md.obsidian.Obsidian", "Obsidian"), "lucide:notebook-pen")
        self.assertEqual(g("media", "next"), "lucide:skip-forward")
        self.assertEqual(g("cmd", "zzz", "Calculator"), "lucide:calculator")      # a Lucide icon named like it
        self.assertEqual(g("cmd", "zzz", "Zzz"), "lucide:app-window")
        app = self.icons.Path.home() / ".local/share/applications/org.example.Viewer.desktop"
        app.parent.mkdir(parents=True)
        app.write_text("[Desktop Entry]\nName=Viewer\nExec=xyzview %U\nCategories=Graphics;Viewer;\n")
        self.assertEqual(g("cmd", "xyzview --new", "XV"), "lucide:palette")

    def test_emojis_drawn_as_line_icons(self):
        self.assertEqual(self.icons.name_of("🎮"), "gamepad-2")
        self.assertEqual(self.icons.name_of("🎮\ufe0f"), "gamepad-2")
        self.assertEqual(self.icons.name_of("🎮", "emoji"), "")
        self.assertEqual(self.icons.name_of("lucide:rocket"), "rocket")
        self.assertEqual(self.icons.name_of("lucide:no-such-icon"), "")


class Layouts(unittest.TestCase):
    def setUp(self):
        fresh_home()
        from deckforge import layouts, paths
        self.layouts, self.paths = layouts, paths

    def test_old_layout_gets_the_soundboard_page_once(self):
        doc = self.layouts.load()
        for p in doc["profiles"].values():
            p["pages"] = [pg for pg in p["pages"] if pg["name"] != "Soundboard"]
        doc.pop("added")
        self.paths.LAYOUT.write_text(json.dumps(doc))                 # like a layout from before
        names = [pg["name"] for pg in self.layouts.load()["profiles"]["*|landscape"]["pages"]]
        self.assertEqual(names[-1], "Soundboard")
        doc = self.layouts.load()
        doc["profiles"]["*|landscape"]["pages"].pop()                    # you deleted it: it stays deleted
        self.layouts.save(doc)
        self.assertNotIn("Soundboard", [pg["name"] for pg in self.layouts.load()["profiles"]["*|landscape"]["pages"]])

    def test_icons_sounds_wallpaper_flags(self):
        p = self.layouts.default_profile("landscape")
        self.assertEqual([pg["wallpaper"] for pg in p["pages"]], [True, True, True, False, True, True])
        t = p["pages"][0]["tiles"][0]
        for icon, ok in (("lucide:rocket", True), ("🚀", True), ("lucide:nope", False), ("x" * 9, False)):
            t["icon"] = icon
            if ok:
                self.layouts.clean_profile(p)
            else:
                self.assertRaises(self.layouts.Invalid, self.layouts.clean_profile, p)
        t["icon"] = ""
        t["action"] = {"type": "sound", "value": "../../etc/passwd"}
        self.assertRaises(self.layouts.Invalid, self.layouts.clean_profile, p)
        t["action"] = {"type": "sound", "value": "Air horn.mp3"}
        self.layouts.clean_profile(p)
        s = next(x for x in p["pages"][5]["tiles"] if x.get("widget") == "slider")
        s["opts"]["target"] = "rm -rf"
        self.assertEqual(next(x for x in self.layouts.clean_profile(p)["pages"][5]["tiles"]
                              if x.get("widget") == "slider")["opts"]["target"], "output")


class Soundboard(unittest.TestCase):
    def setUp(self):
        fresh_home()
        from deckforge import audio, paths, prefs
        self.audio, self.paths, self.prefs = audio, paths, prefs
        self.mods: dict[str, str] = {}
        self.default = {"source": "alsa_input.usb-mic", "sink": "alsa_output.headphones"}

        def load(line):
            mid = str(500 + len(self.mods))
            self.mods[mid] = line
            return mid

        def unload(line):
            self.mods.pop(line.split()[-1], None)
            return ""

        def sources(_):
            out = ["1\talsa_input.usb-mic\tPipeWire\ts16le", "2\talsa_output.headphones.monitor\tPipeWire\ts16le"]
            if any("remap-source" in m for m in self.mods.values()):
                out.append(f"9\t{audio.SOURCE}\tPipeWire\tfloat32le")
            return "\n".join(out)

        def set_default(line):
            kind = "source" if "default-source" in line else "sink"
            self.default[kind] = line.split()[-1]
            return ""
        self.fake = Fake([
            (r"pactl load-module", load), (r"pactl unload-module", unload),
            (r"pactl list short modules", lambda _: "\n".join(f"{k}\t{v.split()[2]}\t{' '.join(v.split()[3:])}"
                                                              for k, v in self.mods.items())),
            (r"pactl list short sources", sources),
            (r"pactl get-default-source", lambda _: self.default["source"]),
            (r"pactl get-default-sink", lambda _: self.default["sink"]),
            (r"pactl set-default-", set_default),
            (r"pactl get-source-volume", "Volume: front-left: 26214 /  40% / -23.88 dB"),
            (r"pactl get-source-mute", "Mute: yes"),
        ]).install()
        self.have = mock.patch.object(audio, "have", lambda x: x in ("pactl", "pw-play")).start()
        self.addCleanup(mock.patch.stopall)

    def test_microphone_on_and_off(self):
        a = self.audio
        self.assertTrue(a.enable(log=lambda *_: None))
        kinds = [m.split()[2] for m in self.mods.values()]
        self.assertEqual(kinds, ["module-null-sink", "module-loopback", "module-remap-source"])
        self.assertIn("source=alsa_input.usb-mic", self.mods["501"])
        self.assertEqual(self.default["source"], a.SOURCE)                     # Discord on "Default" takes it
        self.assertEqual(self.default["sink"], "alsa_output.headphones")
        self.assertEqual(a.mic_text(), "Volume: 0.40 [MUTED]")                 # your real mic, not the mix
        self.assertTrue(a.enable(log=lambda *_: None))                         # again: nothing new
        self.assertEqual(len(self.mods), 3)
        a.disable(log=lambda *_: None)
        self.assertEqual((self.mods, self.default["source"]), ({}, "alsa_input.usb-mic"))

    def test_play_into_mic_and_headphones(self):
        a = self.audio
        a.enable(log=lambda *_: None)
        started = []
        with mock.patch.object(a, "POPEN", side_effect=lambda argv, **kw: started.append(argv) or mock.Mock(poll=lambda: None)):
            self.assertTrue(a.play("Ding.wav").ok)
            self.assertFalse(a.play("../secret.wav").ok)
            self.assertFalse(a.play("nope.mp3").ok)
            self.prefs.save({"soundboard_hear": False, "soundboard_volume": 50})
            a.play("Tada.wav")
        self.assertEqual([x[:3] for x in started], [["pw-play", "--target", a.SINK], ["pw-play", "--volume", "1.00"],
                                                    ["pw-play", "--target", a.SINK]])
        self.assertEqual(started[2][3:5], ["--volume", "0.50"])
        self.assertTrue(started[0][-1].endswith("/sounds/Ding.wav"))
        self.assertEqual(a.safe_name("../../x/Air horn!.MP3"), "Air horn!.MP3")
        self.assertEqual(a.safe_name("evil.sh"), "")

    def test_volume(self):
        a = self.audio
        a.set_volume("output", 180)
        self.assertTrue(self.fake.has(r"wpctl set-volume -l 1.5 @DEFAULT_AUDIO_SINK@ 150%"))
        a.set_volume("soundboard", 70)
        self.assertEqual(self.prefs.load()["soundboard_volume"], 70)
        self.assertFalse(a.set_volume("output", "loud").ok)


class Wallpaper(unittest.TestCase):
    def test_follows_swayforge(self):
        home = fresh_home()
        from deckforge import look, paths
        pal = paths.PALETTES["swayforge"]
        pal.parent.mkdir(parents=True)
        pal.write_text(json.dumps({"theme": "nord", "colors": {"accent": "#88c0d0"}}))
        png = home / "Pictures/Wallpapers/swayforge-nord.png"
        png.parent.mkdir(parents=True)
        png.write_bytes(b"\x89PNG fake")
        look.save({"wallpaper": {"source": "desktop"}})
        self.assertEqual(look.wallpaper_file(), str(png))                      # the theme's picture
        own = home / "me.jpg"
        own.write_bytes(b"jpg")
        cfg = paths.XDG_CONFIG / "swayforge/settings.toml"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(f'[theme]\nwallpaper = "{own}"\n')
        self.assertEqual(look.wallpaper_file(), str(own))                      # your own picture there
        cfg.write_text('[theme]\nwallpaper = "solid"\n')
        self.assertEqual(look.wallpaper_file(), "")
        self.assertEqual(look.current()["wallpaper"]["key"], "")
        self.assertIn(str(png), look.wallpapers())


if __name__ == "__main__":
    unittest.main()
