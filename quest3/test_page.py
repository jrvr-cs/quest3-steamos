import importlib.machinery
import importlib.util
import io
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("page", str(HERE / "steamos-page"))
page = importlib.util.module_from_spec(importlib.util.spec_from_loader("page", loader))
loader.exec_module(page)
BASH = shutil.which("bash", path=r"C:\Program Files\Git\bin") or "bash"


def png(size, colour=(240, 120, 40)):
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress((b"\0" + bytes(colour) * size) * size)) + part(b"IEND", b"")


class Plain:
    def __init__(self):
        self.words, self.boxes = [], []

    def box(self, x, y, wide, high, colour, round_by=0):
        assert x >= 0 and y >= 0 and x + wide <= page.W and y + high <= page.H, (x, y, wide, high)
        self.boxes.append(colour)

    def width(self, text, size, bold=False):
        return len(text) * size * .55

    def text(self, x, y, text, size, colour, bold=False):
        assert x >= 0 and x + self.width(text, size) <= page.W, text
        self.words.append(text)

    def picture(self, data, x, y, size):
        return True


class Drawn(Plain):
    def __init__(self):
        from PIL import Image, ImageDraw
        super().__init__()
        self.image = Image.new("RGB", (page.W, page.H))
        self.pen = ImageDraw.Draw(self.image)

    def font(self, size, bold):
        from PIL import ImageFont
        return ImageFont.truetype("seguisb.ttf" if bold else "segoeui.ttf", size)

    def box(self, x, y, wide, high, colour, round_by=0):
        super().box(x, y, wide, high, colour)
        self.pen.rounded_rectangle((x, y, x + wide - 1, y + high - 1), round_by, "#" + colour)

    def width(self, text, size, bold=False):
        return self.pen.textlength(text, self.font(size, bold))

    def text(self, x, y, text, size, colour, bold=False):
        super().text(x, y, text, size, colour)
        self.pen.text((x, y), text, "#" + colour, self.font(size, bold), "ls")

    def picture(self, data, x, y, size):
        from PIL import Image
        self.image.paste(Image.open(io.BytesIO(data)).convert("RGB").resize((size, size)), (x, y))
        return True


class Menu(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.at = pathlib.Path(self.folder.name)
        self.home, self.units = self.at / "home", self.at / "units"
        self.units.mkdir()
        self.said, self.asked = self.at / "said", self.at / "asked"
        for name in ("Downloads/2021Tag-Quest (1).apk", "Downloads/b_game.APK", "Downloads/sub/c.apk", "Downloads/sub/deep/d.apk", "Applications/q3s-1/game.apk", ".local/x.apk", "Downloads/a.txt"):
            (self.home / name).parent.mkdir(parents=True, exist_ok=True)
            (self.home / name).touch()
        self.page = page.Page(self.home, self.asked, self.said, self.units)

    def tearDown(self):
        self.folder.cleanup()

    def words(self):
        board = Plain()
        self.page.draw(board)
        return board.words

    def press(self, what, now, which=0):
        left, top, wide, high, _ = [x for x in self.page.places() if x[4][0] == what][which]
        self.page.press(left + wide / 2, top + high / 2, now)

    def test_the_list_is_the_one_of_the_command(self):
        self.assertEqual([x.name for x in page.apps(self.home)], ["2021Tag-Quest (1).apk", "b_game.APK", "c.apk"])
        self.page.look(10)
        words = self.words()
        for word in ("2021Tag-Quest (1)", "b game", "c", "Choose an app."):
            self.assertIn(word, words)

    def test_icons(self):
        file = self.home / "Downloads/i.apk"
        with zipfile.ZipFile(file, "w") as apk:
            apk.writestr("res/mipmap-mdpi-v4/app_icon.png", png(16))
            apk.writestr("res/mipmap-xxxhdpi-v4/app_icon.png", png(192))
            apk.writestr("res/mipmap-xxxhdpi-v4/app_icon_foreground.png", png(900))
        self.assertEqual(page.icon_of(file), png(192))
        with zipfile.ZipFile(file, "w") as apk:
            apk.writestr("res/icon.png", png(2000))
        self.assertIsNone(page.icon_of(file))
        self.assertIsNone(page.icon_of(self.home / "Downloads/b_game.APK"))

    def test_start_and_stop(self):
        self.page.look(10)
        self.press("start", 10, 1)
        self.assertEqual(self.asked.read_text().splitlines(), ["start", str(self.home / "Downloads/b_game.APK")])
        self.page.look(11)
        self.assertEqual((self.page.text, self.page.on), ("b game starts.", True))
        self.asked.unlink()
        self.press("start", 12, 0)
        self.assertFalse(self.asked.exists())
        (self.units / "quest3-page-start.service").mkdir()
        self.said.write_text("Lepton, Valve's Android: there\nstarting b_game.APK, the first time takes up to 5 minutes\n")
        self.assertFalse(self.page.look(13))
        self.assertEqual(self.page.text, "b game starts. The first time takes up to 5 minutes.")
        (self.units / "q3s-apk-game.service").mkdir()
        with self.said.open("a") as out:
            out.write("Android starts\nthe app opened, waiting for VR\nthe app is in VR after 25 s\nhands in com.a.b: up -12\n")
        self.assertTrue(self.page.look(40))
        self.assertFalse(self.page.look(41))
        self.assertEqual((self.page.text, self.page.active), ("b game runs.", "b_game.APK"))
        board = Plain()
        self.page.draw(board)
        self.assertEqual(board.boxes.count(page.BLUE), 1)
        self.press("stop", 50)
        self.assertEqual(self.asked.read_text().splitlines()[0], "stop")
        self.page.look(51)
        self.assertEqual(self.page.text, "The app is being closed.")
        for unit in list(self.units.iterdir()):
            unit.rmdir()
        self.said.write_text("stopped\n")
        self.page.look(60)
        self.assertEqual((self.page.text, self.page.on), ("Choose an app.", False))

    def test_problems_are_told(self):
        begin = "starting My_Game.apk, the first time takes up to 5 minutes\n"
        for said, text in ((begin + "it ended after 25 s", "My Game ended after 25 s"), (begin + "it did not start: Steam is not running", "My Game did not start: Steam is not running"),
                           ("Lepton is missing: install 'Lepton Development' from the Steam library (Tools)\nSteam: runs\nSomething is missing, see above.", "Lepton is missing: install 'Lepton Development' from the Steam library (Tools)"),
                           ("the link to SteamVR is off\nSomething is missing, see above.", "The link to SteamVR is off"), (begin + "the app is in VR after 25 s\nit runs, 'apk stop' ends it", "Choose an app.")):
            self.assertEqual(page.status(said.splitlines(), False, False)[0], text)
        self.assertEqual(page.status((begin + "it runs, but it did not go into VR. 'apk stop' ends it").splitlines(), True, False)[0], "My Game runs, but did not go into VR.")
        self.assertEqual(page.status([], True, False)[0], "An app runs.")
        script = (HERE / "steamos-apps").read_text(encoding="utf-8")
        for line in ("starting ${app##*/}, the first time", "Android starts", "the app opened", "the app is in VR after", "it runs, but", "it runs, 'apk stop'", "it ended after", "it did not start: ", "Something is missing", "No app called"):
            self.assertIn(line, script)

    def test_more_apps_than_fit(self):
        for n in range(17):
            (self.home / f"Downloads/game {n:02} {'long name ' * 6}.apk").touch()
        self.page.look(10)
        self.assertIn("1 of 3", self.words())
        self.press("turn", 11, 1)
        self.press("turn", 11, 1)
        self.assertIn("3 of 3", self.words())
        self.press("turn", 11, 1)
        self.assertIn("1 of 3", self.words())
        self.press("turn", 11, 0)
        self.assertEqual(len([x for x in self.page.places() if x[4][0] == "start"]), 4)

    def test_no_apps(self):
        empty = page.Page(self.at / "none", self.asked, self.said, self.units)
        empty.look(1)
        board = Plain()
        empty.draw(board)
        self.assertIn("No apps found.", board.words)

    def test_what_the_page_asks_is_done(self):
        body = re.search(r"^ask\(\) \{.*?^\}\n", (HERE / "steamos-apps").read_text(encoding="utf-8"), re.M | re.S)[0].replace("/run/quest3-page\n", "$PLACE\n")
        tools = 'home=/home/steamos; say() { echo "$*"; }; as_user() { "$@"; }; systemctl() { :; }; systemd-run() { printf "<%s>" "$@"; }\n'
        def ask(text):
            self.asked.write_text(text, encoding="utf-8", newline="\n")
            out = subprocess.run([BASH, "-c", tools + body + "ask"], capture_output=True, text=True, timeout=60, env={**os.environ, "APPS_ASK": self.asked.as_posix(), "PLACE": self.at.as_posix()})
            self.assertFalse(self.asked.exists())
            return out
        self.assertIn("</usr/bin/apk><start></home/steamos/Downloads/a (1) $(x); b.apk>", ask("start\n/home/steamos/Downloads/a (1) $(x); b.apk\n").stdout)
        self.assertTrue(ask("stop\n\n").stdout.endswith("</usr/bin/apk><stop>"))
        for wrong in ("", "start\n/etc/passwd\n", "start\n", "other\n"):
            out = ask(wrong)
            self.assertEqual(out.returncode, 1, wrong)
            self.assertNotIn("/usr/bin/apk", out.stdout)

    def test_it_is_installed(self):
        root = (HERE / "steamos-root").read_text(encoding="utf-8")
        for part in ("cp /etc/quest3-page $NR/opt/quest3/page", "DefaultDependencies=no\\nAfter=user-runtime-dir@1000.service\\nWants=user-runtime-dir@1000.service\\nConflicts=shutdown.target\\nBefore=shutdown.target\\n\\n[Path]\\nPathExists=/run/user/1000/quest3-page\\n", "ExecStart=/usr/bin/apk ask", "for name in quest3-page.service quest3-page-ask.path;"):
            self.assertIn(part, root)
        self.assertIn('"etc/quest3-page": (text("steamos-page"), 0o100755)', (HERE / "image.py").read_text(encoding="utf-8"))
        line = next(x for x in root.splitlines() if "/quest3-page.service" in x and x.startswith("printf"))
        unit = subprocess.run([BASH, "-c", line.replace("> $W/quest3-page.service", "")], capture_output=True, text=True, timeout=60).stdout
        self.assertIn('\nExecStart=/bin/sh -c "until pgrep -x vrcompositor > /dev/null && test -e /tmp/q3svr/pid; do sleep 3; done; exec /usr/bin/python3 -B -u /opt/quest3/page"\n', unit)
        self.assertIn("\nUser=steamos\n", unit)


if __name__ == "__main__":
    unittest.main()
