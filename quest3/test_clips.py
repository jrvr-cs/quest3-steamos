import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("clips", str(HERE / "steamos-clips"))
clips = importlib.util.module_from_spec(importlib.util.spec_from_loader("clips", loader))
loader.exec_module(clips)
LIST = """<MPD minBufferTime="PT6.0S" type="static"><Period id="0"><AdaptationSet title="Secret Player"><Representation id="0" mimeType="video/mp4" codecs="avc1.640033" bandwidth="19000000" width="3840" height="2160" frameRate="60/1">
<SegmentTemplate timescale="1000000" duration="3000000" media="chunk-stream0-$Number$.m4s" startNumber="1"/></Representation></AdaptationSet></Period></MPD>"""


class Clips(unittest.TestCase):
    def test_it_tells_what_the_player_reads_and_nothing_private(self):
        with tempfile.TemporaryDirectory() as root:
            folder = pathlib.Path(root, "123456789/gamerecordings/video/fg_480_1")
            folder.mkdir(parents=True)
            (folder / "session.mpd").write_text(LIST)
            for number, when in ((1, 100), (2, 103), (4, 112)):
                file = folder / f"chunk-stream0-{number:05}.m4s"
                file.write_bytes(bytes(1000 * number))
                os.utime(file, (when, when))
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                clips.main(root)
        said = said.getvalue()
        self.assertIn("recordings kept: 1", said)
        self.assertIn("codecs=avc1.640033 bandwidth=19000000 width=3840 height=2160 frameRate=60/1 timescale=1000000 duration=3000000", said)
        self.assertIn("picture: 3 pieces, 7 kB, largest 4 kB, 1 missing, written every 6.0 s, 9.0 s at most", said)
        for private in ("123456789", "Secret", "fg_480"):
            self.assertNotIn(private, said)

    def test_it_is_called_where_it_is_installed(self):
        self.assertIn("cp /etc/quest3-clips $NR/opt/quest3/quest3-clips", (HERE / "steamos-root").read_text(encoding="utf-8"))
        self.assertIn("python3 /opt/quest3/quest3-clips", (HERE / "steamos-status").read_text(encoding="utf-8"))

    def test_nothing_recorded_yet(self):
        with tempfile.TemporaryDirectory() as root, contextlib.redirect_stdout(io.StringIO()) as said:
            clips.main(root)
        self.assertEqual(said.getvalue(), "recordings kept: 0\n")


if __name__ == "__main__":
    unittest.main()
