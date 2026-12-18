"""Setup over adb (with undo), second screen on Sway and Hyprland, key buttons, the look."""
import json
import os
import time
import unittest
from unittest import mock

from helpers import Fake, device_rules, fresh_home

SERIAL = "R58N"


class Setup(unittest.TestCase):
    def setUp(self):
        fresh_home()
        from deckforge import setup
        self.setup = setup
        rules, self.settings = device_rules(SERIAL, enabled=["com.facebook.katana", "com.android.vending", "com.example.mine"],
                                            disabled=["com.samsung.android.bixby.agent"],
                                            settings={"global/airplane_mode_on": "0", "system/screen_off_timeout": "60000",
                                                      "global/protect_battery": "0"})
        self.fake = Fake(rules + [(r"cmd uimode night$", "Night mode: no"),
                                  (r"locksettings get-disabled", "false"),
                                  (r"cmd location is-location-enabled", "true"),
                                  (r"dumpsys nfc", "mState=on")]).install()

    def test_plan_lists_installed_apps_by_group(self):
        plan = self.setup.debloat_plan(SERIAL)
        groups = {g["id"]: [i["pkg"] for i in g["items"]] for g in plan["groups"]}
        self.assertIn("com.facebook.katana", groups["thirdparty"])
        self.assertIn("com.samsung.android.bixby.agent", groups["samsung"])          # already off, shown as such
        self.assertEqual([o["pkg"] for o in plan["other"]], ["com.example.mine"])
        self.assertFalse(next(g for g in plan["groups"] if g["id"] == "google-core")["default"])

    def test_setup_and_undo(self):
        log = []
        self.setup.run(SERIAL, {"debloat": {"packages": ["com.facebook.katana", "com.samsung.android.bixby.agent"]},
                                "power": {"airplane": True, "location": True, "nfc": True, "battery_protect": True},
                                "display": {"timeout": 30, "animations": True, "dark": True, "lock": True, "stay_on": "deckforge"}},
                       log.append)
        f = self.fake
        self.assertTrue(f.has(r"pm disable-user --user 0 com.facebook.katana"))
        self.assertFalse(f.has(r"disable-user .*bixby"))                       # was off already
        self.assertTrue(f.has(r"cmd connectivity airplane-mode enable"))
        self.assertEqual(self.settings["system/screen_off_timeout"], "30000")
        self.assertEqual(self.settings["global/window_animation_scale"], "0")
        self.assertEqual(self.settings["global/protect_battery"], "1")
        self.assertIn("Done.", log)
        from deckforge import devices
        d = devices.load(SERIAL)
        self.assertTrue(d["setup"]["done"])
        # a second setup keeps the first (original) old value
        self.setup.run(SERIAL, {"display": {"timeout": 60}}, log.append)
        journal = devices.load(SERIAL)["setup"]["journal"]
        timeout = [e for e in journal if e["what"] == ["system", "screen_off_timeout"]]
        self.assertEqual([e["old"] for e in timeout], ["60000"])
        f.calls.clear()
        self.setup.restore(SERIAL, log.append)
        self.assertTrue(f.has(r"pm enable com.facebook.katana"))
        self.assertEqual(self.settings["system/screen_off_timeout"], "60000")
        self.assertTrue(f.has(r"settings delete global window_animation_scale"))   # it had no value before
        self.assertTrue(f.has(r"airplane-mode disable"))
        self.assertTrue(f.has(r"set-location-enabled true"))
        self.assertTrue(f.has(r"svc nfc enable"))
        self.assertTrue(f.has(r"cmd uimode night no"))
        self.assertTrue(f.has(r"locksettings set-disabled false"))
        self.assertFalse(devices.load(SERIAL)["setup"]["done"])

    def test_undo_everything_only_turns_on_listed_apps(self):
        rules, _ = device_rules(SERIAL, disabled=["com.facebook.katana", "com.vendor.secret.service"])
        f = Fake(rules).install()
        self.setup.restore(SERIAL, lambda *_: None, everything_disabled=True)
        self.assertTrue(f.has(r"pm enable com.facebook.katana"))
        self.assertFalse(f.has(r"pm enable com.vendor"))

    def test_app_install_falls_back_on_another_key(self):
        from deckforge import adb, paths
        paths.APK.parent.mkdir(parents=True, exist_ok=True)
        paths.APK.write_bytes(b"x" * 20000)
        state = {"n": 0}

        def install(line):
            from deckforge.system import Out
            state["n"] += 1
            return Out(1, "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]") if state["n"] == 1 else Out(0, "Success")
        f = Fake([(r"adb -s R58N install", install)]).install()
        self.assertTrue(adb.install(SERIAL, paths.APK, adb.APP_ID).ok)
        self.assertTrue(f.has(r"uninstall local.deckforge"))


class SecondScreen(unittest.TestCase):
    def setUp(self):
        fresh_home()
        from deckforge import devices, display
        self.display = display
        d = devices.load(SERIAL)
        d["info"] = {"serial": SERIAL, "width": 1080, "height": 2400, "dpi": 420}
        devices.save(SERIAL, d)
        self.proc = mock.Mock()
        self.proc.poll.return_value = None
        mock.patch.object(display, "spawn", return_value=self.proc).start()
        mock.patch.object(display, "_listening", return_value=True).start()
        mock.patch.object(display, "have", return_value=True).start()
        self.addCleanup(mock.patch.stopall)

    def test_geometry(self):
        info = {"width": 1080, "height": 2400, "dpi": 420}
        self.assertEqual(self.display.geometry(info, {"resolution": "native", "scale": 0}, "landscape"), (2400, 1080, 2.0))
        self.assertEqual(self.display.geometry(info, {"resolution": "half", "scale": 0}, "portrait"), (540, 1200, 1.0))
        self.assertEqual(self.display.auto_scale(240, False), 1.25)          # Galaxy Tab A7

    def test_sway(self):
        os.environ["SWAYSOCK"] = "/tmp/x"
        outs = [[{"name": "DP-1", "active": True, "rect": {"x": 0, "y": 0, "width": 2560, "height": 1440}}]]

        def get_outputs(_):
            return json.dumps(outs[-1])

        def create(_):
            outs.append(outs[-1] + [{"name": "HEADLESS-1", "active": True, "rect": {"x": 0, "y": 0, "width": 800, "height": 600}}])
            return ""
        rules, _ = device_rules(SERIAL, enabled=["com.gaurav.avnc"])
        f = Fake([(r"swaymsg -t get_outputs", get_outputs), (r"swaymsg create_output", create),
                  (r"localectl status", "X11 Layout: ch\nX11 Variant: de_nodeadkeys")] + rules).install()
        with mock.patch("shutil.which", return_value="/usr/bin/swaymsg"):
            log = []
            self.assertTrue(self.display.start(SERIAL, log.append), log)
            self.assertTrue(f.has(r"swaymsg output HEADLESS-1 mode --custom 2400x1080@60Hz pos 2560 0 scale 2.0"))
            argv = self.display.spawn.call_args[0][0]
            self.assertEqual(argv[:3], ["wayvnc", "-o", "HEADLESS-1"])
            self.assertIn("ch-de_nodeadkeys", argv)
            self.assertEqual(argv[-2], "127.0.0.1")
            self.assertTrue(f.has(r"adb -s R58N reverse tcp:5910 tcp:5910"))
            self.assertTrue(f.has(r"am start -a android.intent.action.VIEW -d vnc://127.0.0.1:5910 com.gaurav.avnc"))
            self.assertIn(SERIAL, self.display.active())
            # unplugged: the output goes away
            self.display.stop(SERIAL, log.append, back_to_deck=False)
            self.assertTrue(f.has(r"swaymsg output HEADLESS-1 unplug"))
            self.proc.terminate.assert_called()
            self.assertEqual(self.display.active(), {})
        del os.environ["SWAYSOCK"]

    def test_hyprland(self):
        os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = "x"
        rules, _ = device_rules(SERIAL, enabled=["com.gaurav.avnc"])
        f = Fake([(r"hyprctl -j monitors", json.dumps([{"name": "DP-1", "x": 0, "y": 0, "width": 3840, "height": 2160,
                                                          "scale": 2, "transform": 0}])),
                  (r"hyprctl output create headless", "ok"), (r"hyprctl eval", "ok")] + rules).install()
        with mock.patch("shutil.which", return_value="/usr/bin/hyprctl"):
            self.assertTrue(self.display.start(SERIAL, lambda *_: None))
            self.assertTrue(f.has(r"hyprctl output create headless deckforge-R58N"))
            self.assertTrue(f.has(r'hyprctl eval hl\.monitor\(\{ output = "deckforge-R58N", mode = "2400x1080@60", '
                                  r'position = "auto-right", scale = 2\.0 \}\)'))
            self.display.stop(SERIAL, lambda *_: None, back_to_deck=False)
            self.assertTrue(f.has(r"hyprctl output remove deckforge-R58N"))
        del os.environ["HYPRLAND_INSTANCE_SIGNATURE"]

    def test_needs_a_session(self):
        Fake().install()
        log = []
        self.assertFalse(self.display.start(SERIAL, log.append))
        self.assertIn("Sway or Hyprland", log[0])


class Buttons(unittest.TestCase):
    def test_keys(self):
        fresh_home()
        from deckforge.actions import wtype_args
        self.assertEqual(wtype_args("ctrl+shift+m"), ["wtype", "-M", "ctrl", "-M", "shift", "-k", "m", "-m", "shift", "-m", "ctrl"])
        self.assertEqual(wtype_args("super+Return"), ["wtype", "-M", "logo", "-k", "Return", "-m", "logo"])
        self.assertEqual(wtype_args("F13"), ["wtype", "-k", "F13"])


class Look(unittest.TestCase):
    def test_follows_the_newest_desktop_and_its_layout(self):
        fresh_home()
        from deckforge import look, paths
        for tool, layout, accent in (("swayforge", "win98", "#111111"), ("hyprforge", "metalheart", "#222222")):
            f = paths.PALETTES[tool]
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps({"label": tool, "colors": {"accent": accent, "surface": "#333333", "text": "#eeeeee",
                                                               "crust": "#000000"}, "layout": layout, "radius": 3}))
            time.sleep(0.02)
        cur = look.current()
        self.assertEqual((cur["source"], cur["style"], cur["colors"]["accent"], cur["radius"]), ("hyprforge", "chrome", "#222222", 3))
        os.utime(paths.PALETTES["swayforge"])
        self.assertEqual(look.current()["style"], "bevel")
        look.save({"source": "theme", "theme": "type-o", "style": "terminal", "colors": {"accent": "#ff0000", "bad": "#000000"},
                   "font": "x;}body{", "radius": 99})
        cur = look.current()
        self.assertEqual((cur["source"], cur["style"], cur["colors"]["accent"], cur["radius"]), ("theme", "terminal", "#ff0000", 32))
        self.assertEqual(look.settings()["font"], "")
        self.assertEqual(len(look.themes()), 26)


if __name__ == "__main__":
    unittest.main()
