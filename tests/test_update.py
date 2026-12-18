"""Updates (like swayforge's), a newer app on the devices, and device pages that work in older WebViews."""
import json
import re
import shutil
import subprocess
import time
import unittest

from helpers import ROOT, Fake, device_rules, fresh_home


def git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args],
                   cwd=cwd, check=True, capture_output=True)


class Update(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        from deckforge import paths, system, update
        self.paths, self.update, self.Out = paths, update, system.Out
        paths.APP.mkdir(parents=True)

    def installed(self, **info):
        (self.paths.APP / "version.json").write_text(json.dumps({"commit": "e224bf9", "date": "2026-12-18", "source": "", **info}))

    def test_verdict_and_names(self):
        self.installed()
        self.assertEqual(self.update.status()["verdict"], "unchecked")
        Fake([(r"git ls-remote", "e224bf9d1c0ffee\tHEAD")]).install()
        s = self.update.status(check=True)
        self.assertEqual((s["verdict"], s["installed"]["name"]), ("current", self.update.codename("e224bf9")))
        Fake([(r"git ls-remote", "0a1b2c3d4e5f\tHEAD")]).install()
        s = self.update.status(check=True)
        self.assertEqual((s["verdict"], s["remote_name"]), ("update", self.update.codename("0a1b2c3d4e5f")))
        Fake([(r"git ls-remote", self.Out(128, "", "Could not resolve host"))]).install()
        self.assertEqual(self.update.status(check=True)["verdict"], "unknown")
        self.assertEqual(self.update.build(), "e224bf9")

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_update_keeps_own_changes(self):
        origin, work, src = self.home / "origin.git", self.home / "work", self.home / "deckforge"
        git("init", "--bare", "-q", str(origin), cwd=self.home)
        git("clone", "-q", str(origin), str(work), cwd=self.home)
        (work / "install.sh").write_text('echo "installed $(git -C "$(dirname "$0")" rev-parse --short HEAD) $*"\n')
        (work / "deck.js").write_text("old\n")
        git("add", ".", cwd=work); git("commit", "-qm", "one", cwd=work); git("push", "-q", "origin", "HEAD", cwd=work)
        git("clone", "-q", str(origin), str(src), cwd=self.home)
        (src / "deck.js").write_text("my own fix\n")                    # like the local fix on the user's PC
        (work / "deck.js").write_text("new\n")
        git("commit", "-qam", "two", cwd=work); git("push", "-q", "origin", "HEAD", cwd=work)
        self.installed(source=str(src))

        self.assertEqual(self.update.start(), "")
        for _ in range(100):
            if self.update.result() is not None:
                break
            time.sleep(0.1)
        log = self.paths.UPDATE_LOG.read_text()
        self.assertEqual(self.update.result(), 0, log)
        self.assertFalse(self.update.running())
        self.assertIn("git stash", log)
        self.assertRegex(log, r"installed [0-9a-f]{7} --update")
        self.assertEqual((src / "deck.js").read_text(), "new\n")
        stash = subprocess.run(["git", "-C", str(src), "stash", "list"], capture_output=True, text=True).stdout
        self.assertIn("before update", stash)
        s = self.update.status()
        self.assertEqual((s["result"], s["running"]), (0, False))

    def test_not_installed(self):
        shutil.rmtree(self.paths.APP)
        self.assertIn("isn't installed", self.update.start())


class DeviceApp(unittest.TestCase):
    def test_newer_app_goes_on_the_device_once(self):
        fresh_home()
        from deckforge import devices, paths
        paths.APK.parent.mkdir(parents=True, exist_ok=True)
        paths.APK.write_bytes(b"apk v1" * 2000)
        fake = Fake([(r"pm list packages local\.deckforge", "package:local.deckforge"), (r" install ", "Success")]
                    + device_rules("R58N")[0]).install()
        devices.Manager(8765).tick()
        self.assertEqual(sum(" install " in c for c in fake.calls), 1)
        devices.Manager(8765).tick()                                     # server restart: same app, nothing to do
        self.assertEqual(sum(" install " in c for c in fake.calls), 1)
        paths.APK.write_bytes(b"apk v2" * 2000)                          # an update downloaded a newer one
        devices.Manager(8765).tick()
        self.assertEqual(sum(" install " in c for c in fake.calls), 2)
        self.assertEqual(devices.load("R58N")["app_sha"], devices.apk_sha())


class OldWebView(unittest.TestCase):
    """What the device runs must work in older Android WebViews (a Galaxy Tab A7 had Chrome 99)."""
    FILES = ["deck.html", "deck.js", "widgets.js", "grid.js", "editor.js", "common.css", "editor.css"]
    TOO_NEW = {r"AbortSignal\.(timeout|any)": "Chrome 103", r"color-mix\(": "Chrome 111",
               r"\d(cqw|cqh|cqi|cqb|cqmin|cqmax)\b|container-type|@container": "Chrome 105", r":has\(": "Chrome 105",
               r"structuredClone": "Chrome 98", r"\.at\(": "Chrome 92", r"Object\.hasOwn": "Chrome 93",
               r"\.(toSorted|toReversed|toSpliced|findLast|findLastIndex)\(": "Chrome 97+", r"\d(dvh|svh|lvh|dvw|svw)\b": "Chrome 108",
               r"okl(ch|ab)\(": "Chrome 111", r"\.inert\b|\binert=": "Chrome 102", r"popover": "Chrome 114",
               r"(Object|Map)\.groupBy|Promise\.withResolvers": "Chrome 117+", r"text-wrap|^\s*(translate|scale|rotate):": "Chrome 104+"}

    def test_no_too_new_features(self):
        found = []
        for f in self.FILES:
            text = (ROOT / "deckforge/web" / f).read_text()
            for pat, since in self.TOO_NEW.items():
                for m in re.finditer(pat, text, re.M):
                    found.append(f"{f}:{text[:m.start()].count(chr(10)) + 1}: {m[0]!r} needs {since}")
        self.assertEqual(found, [])

    def test_colour_mixes_name_real_colours(self):
        from deckforge import look
        ok = set(look.COLOR_KEYS) | {"black", "white", "clear"}
        for f in ("common.css", "editor.css", "pc.css"):
            for a, b, p in re.findall(r"--mx-([a-z0-9]+)-([a-z0-9]+)-(\d+)", (ROOT / "deckforge/web" / f).read_text()):
                self.assertIn(a, look.COLOR_KEYS, f)
                self.assertIn(b, ok, f)
                self.assertTrue(0 < int(p) < 100)


if __name__ == "__main__":
    unittest.main()
