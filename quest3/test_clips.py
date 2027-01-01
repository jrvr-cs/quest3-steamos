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


def video(full, named=True):
    def number(value):
        bits = f"{value + 1:b}"
        return "0" * (len(bits) - 1) + bits

    bits = f"{100:08b}{0:08b}{51:08b}" + number(0) + number(1) + number(0) + number(0) + "00"
    bits += number(0) + number(2) + number(1) + "0" + number(239) + number(134) + "1" + "1" + "1" + number(0) + number(0) + number(0) + number(4)
    if named:
        bits += "1" + "0" + "0" + "1" + f"{5:03b}" + str(int(full)) + "1" + f"{1:08b}" * 3 + "0000"
    else:
        bits += "0"
    bits += "1"
    bits += "0" * (-len(bits) % 8)
    plain = b"\x67" + bytes(int(bits[n:n + 8], 2) for n in range(0, len(bits), 8))
    return b"ftyp....avcC\1\x64\0\x33\xff\xe1" + len(plain).to_bytes(2, "big") + plain + b"\1\0\4\x68"


class Clips(unittest.TestCase):
    def test_the_range_is_read_out_of_the_video(self):
        self.assertEqual(clips.colours(video(True)), "full range, primaries 1, curve 1, matrix 1")
        self.assertEqual(clips.colours(video(False)), "narrow range, primaries 1, curve 1, matrix 1")
        self.assertIn("not named", clips.colours(video(True, False)))
        self.assertEqual(clips.colours(b"ftyp"), "not told")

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

    def test_the_length_of_each_picture(self):
        def box(kind, data):
            return (len(data) + 8).to_bytes(4, "big") + kind + data

        def words(*numbers):
            return b"".join(n.to_bytes(4, "big") for n in numbers)

        start = box(b"ftyp", b"iso5") + box(b"moov", box(b"mvhd", bytes(20)) + box(b"trak", box(b"mdia", box(b"mdhd", words(0, 0, 0, 60000, 0)))))
        own = box(b"moof", box(b"mfhd", bytes(8)) + box(b"traf", box(b"tfhd", words(0x020038, 1, 1000, 5, 0)) + box(b"trun", words(0x000305, 3, 99, 7, 1000, 4, 3000, 4, 200, 4)))) + box(b"mdat", bytes(50))
        usual = box(b"moof", box(b"traf", box(b"tfhd", words(0x020038, 1, 1000, 5, 0)) + box(b"trun", words(0x000201, 2, 99, 4, 4)))) + words(9999) + b"mdat"
        self.assertEqual(clips.lengths(own), [1000, 3000, 200])
        with tempfile.TemporaryDirectory() as root:
            folder = pathlib.Path(root)
            (folder / "chunk-stream0-00001.m4s").write_bytes(own)
            (folder / "chunk-stream0-00002.m4s").write_bytes(usual)
            self.assertEqual(clips.steadiness(folder, start), "5 in 0.1 s, each 3 to 50 ms, 1 longer than 25 ms, 1 shorter than 10 ms")
            self.assertEqual(clips.steadiness(folder, b"nothing"), "not told")

    def test_it_is_called_where_it_is_installed(self):
        self.assertIn("cp /etc/quest3-clips $NR/opt/quest3/quest3-clips", (HERE / "steamos-root").read_text(encoding="utf-8"))
        self.assertIn("python3 /opt/quest3/quest3-clips", (HERE / "steamos-status").read_text(encoding="utf-8"))

    def test_nothing_recorded_yet(self):
        with tempfile.TemporaryDirectory() as root, contextlib.redirect_stdout(io.StringIO()) as said:
            clips.main(root)
        self.assertEqual(said.getvalue(), "recordings kept: 0\n")


if __name__ == "__main__":
    unittest.main()
