import contextlib
import importlib.machinery
import importlib.util
import io
import pathlib
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("recording", str(HERE / "steamos-recording"))
recording = importlib.util.module_from_spec(importlib.util.spec_from_loader("recording", loader))
loader.exec_module(recording)
FILE = '"UserLocalConfigStore"\n{\n\t"friends"\n\t{\n\t\t"PersonaName"\t\t"A \\"{\\" \udcff"\n\t}\n\t"GameRecording"\n\t{\n\t\t"VideoMaxHeight"\t\t"1080"\n\t}\n\t"apps"\n\t{\n\t\t"GameStream"\n\t\t{\n\t\t}\n\t}\n}\n'


class Recording(unittest.TestCase):
    def test_the_missing_switch_is_added_and_the_rest_stays(self):
        new, told = recording.fitted(FILE)
        self.assertEqual(told, "VideoMaxHeight 1080, MaxFPS 30 now, EnableVideoH265 0 now")
        self.assertEqual(new, FILE.replace('"1080"\n', '"1080"\n\t\t"MaxFPS"\t\t"30"\n')[:-2] + '\t"GameStream"\n\t{\n\t\t"EnableVideoH265"\t\t"0"\n\t}\n}\n')
        self.assertEqual(recording.fitted(new), (new, "VideoMaxHeight 1080, MaxFPS 30, EnableVideoH265 0"))

    def test_an_own_choice_is_kept(self):
        own = FILE.replace('"1080"', '"720"\n\t\t"MaxFPS"\t\t"60"').replace('\t"apps"', '\t"gamestream"\n\t{\n\t\t"EnableVideoH265"\t\t"1"\n\t}\n\t"apps"')
        self.assertEqual(recording.fitted(own), (own, "VideoMaxHeight 720, MaxFPS 60, EnableVideoH265 1"))

    def test_an_unknown_file_is_left_alone(self):
        for text in ("", "garbage", FILE[:-3], FILE.replace("GameRecording", "Other"), FILE + "}\n", FILE.replace("UserLocal", "Install")):
            self.assertEqual(recording.fitted(text)[0], text)
            self.assertIn("left alone", recording.fitted(text)[1])

    def test_the_file_on_the_disk(self):
        with tempfile.TemporaryDirectory() as root, contextlib.redirect_stdout(io.StringIO()) as said:
            recording.main(root)
            file = pathlib.Path(root, "123456789/config/localconfig.vdf")
            file.parent.mkdir(parents=True)
            file.write_bytes(FILE.encode("utf-8", "surrogateescape"))
            recording.main(root)
            self.assertEqual(file.read_bytes(), recording.fitted(FILE)[0].encode("utf-8", "surrogateescape"))
            self.assertEqual([f.name for f in file.parent.iterdir()], ["localconfig.vdf"])
        self.assertEqual(said.getvalue(), "Steam has no settings yet\nrecordings: VideoMaxHeight 1080, MaxFPS 30 now, EnableVideoH265 0 now\n")

    def test_it_runs_before_steam_starts(self):
        self.assertIn("cp /etc/quest3-recording $NR/opt/quest3/quest3-recording", (HERE / "steamos-root").read_text(encoding="utf-8"))
        wifi = (HERE / "steamos-wifi").read_text(encoding="utf-8")
        self.assertLess(wifi.index("/opt/quest3/quest3-recording"), wifi.index("--unit quest3-steam"))


if __name__ == "__main__":
    unittest.main()
