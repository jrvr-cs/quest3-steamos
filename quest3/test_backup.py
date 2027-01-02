import json
import os
import pathlib
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import backup

MB = 1 << 20


@unittest.skipUnless(sys.platform == "linux" and shutil.which("gcc"), "needs Linux and gcc")
class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = tempfile.TemporaryDirectory()
        cls.program = f"{cls.tools.name}/q3keep"
        if "Q3KEEP" in os.environ:
            shutil.copy(os.environ["Q3KEEP"], cls.program)
            return
        subprocess.run(["gcc", "-O2", "-D_GNU_SOURCE", "-pthread", "-w", "-o", cls.program, HERE / "src" / "keep.c"], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tools.cleanup()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        rng = random.Random(3)
        self.disks = {name: rng.randbytes(3 * 4096) + bytes(5 * 4096) for name in backup.NEEDED if name != backup.APPS}
        self.disks["super"] = b"text " * MB + bytes(3 * MB) + b"\xff" * MB
        self.disks["super"] += bytes(-len(self.disks["super"]) % 4096)
        self.disks[backup.APPS] = bytes(70 * MB) + rng.randbytes(5 * MB) + bytes(4096) + b"\xff" * 4096 + rng.randbytes(8192) + bytes(130 * MB) + rng.randbytes(4096)
        (self.folder / "dev").mkdir()
        whole = b"disk" * 1024 * 512
        self.add("sda", "", whole)
        for at, (name, data) in enumerate(self.disks.items(), 1):
            self.add(f"sda{at}", name, data)
        self.add("loop0", "", b"x" * 4096)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(backup, "FOLDER", self.folder / "backups").start()

    def add(self, device, name, data, ro="1"):
        place = self.folder / "sys" / device
        place.mkdir(parents=True)
        (place / "uevent").write_text(f"MAJOR=8\nDEVNAME={device}\n" + (f"PARTN=1\nPARTNAME={name}\n" if name else ""))
        (place / "size").write_text(f"{len(data) // 512}\n")
        (place / "ro").write_text(f"{ro}\n")
        (self.folder / "dev" / device).write_bytes(data)

    def serve(self):
        server = subprocess.Popen([self.program, "-", "0", self.folder / "sys", self.folder / "dev"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(lambda: (server.kill(), server.wait(), server.stdout.close()))
        port = int(server.stdout.readline())
        return server, lambda: socket.create_connection(("127.0.0.1", port), 5)

    def make(self, connect, **more):
        said = []
        result = backup.make(connect, "SERIAL123", {"build": "1"}, said.append, lambda done, total: None, **more)
        return *result, said

    def whole(self, folder, entry):
        return b"".join(data if data is not None else bytes(size) for _, size, data in backup.contents(folder / entry["file"]))

    def test_everything_is_kept(self):
        before = {path: path.stat().st_mtime_ns for path in (self.folder / "dev").iterdir()}
        server, connect = self.serve()
        folder, about, said = self.make(connect)
        self.assertEqual({entry["name"] for entry in about["partitions"]}, set(self.disks))
        for entry in about["partitions"]:
            self.assertEqual(self.whole(folder, entry), self.disks[entry["name"]], entry["name"])
        self.assertLess(sum(entry["bytes"] for entry in about["partitions"]), 7 * MB)
        self.assertEqual((folder / "sda-begin.bin").read_bytes(), b"disk" * 1024 * 256)
        self.assertEqual(before, {path: path.stat().st_mtime_ns for path in (self.folder / "dev").iterdir()})
        self.assertNotIn("SERIAL123", (folder / "backup.json").read_text())
        self.assertEqual([item[0] for item in backup.ready("SERIAL123")], [folder])
        self.assertEqual(backup.ready("OTHER"), [])
        about = json.loads((folder / "backup.json").read_text())
        (folder / "backup.json").write_text(json.dumps(about | {"device": "panther"}))
        self.assertEqual(backup.ready("SERIAL123"), [])
        self.assertEqual(len(backup.ready("SERIAL123", device=None)), 1)
        backup.ask(connect, backup.END).close()
        self.assertEqual(server.wait(10), 0)

    def test_a_cut_cable_is_no_problem(self):
        _, connect = self.serve()
        cuts = []

        class Cut:
            def __init__(self, link):
                self.link, self.left = link, 2 * MB + 12345

            def __getattr__(self, name):
                return getattr(self.link, name)

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.link.close()

            def recv_into(self, view):
                if self.left <= 0:
                    cuts.append(1)
                    raise ConnectionResetError("cut")
                count = self.link.recv_into(view[:self.left])
                self.left -= count
                return count
        with mock.patch.object(backup.time, "sleep"):
            apps = next(item for item in backup.partitions(connect) if item["name"] == backup.APPS)
            found = b"".join(data if data is not None else bytes(size) for _, size, data in backup.pieces(lambda: Cut(connect()), apps["device"], 0, apps["size"], wait=lambda _: None))
        self.assertEqual(found, self.disks[backup.APPS])
        self.assertGreaterEqual(len(cuts), 2)

    def test_a_partition_that_can_be_written_stops_it(self):
        (self.folder / "sys" / "sda3" / "ro").write_text("0\n")
        _, connect = self.serve()
        with self.assertRaisesRegex(backup.Broken, "could still be written"):
            self.make(connect)
        self.assertFalse((self.folder / "backups").exists())
        with self.assertRaises(backup.Lost):
            list(backup.pieces(connect, "sda1", 0, 4096, tries=1, wait=lambda _: None))

    def test_other_storage_is_refused(self):
        shutil.rmtree(self.folder / "sys" / "sda1")
        _, connect = self.serve()
        with self.assertRaisesRegex(backup.Broken, "not the storage"):
            self.make(connect)
        self.assertIn("did not start", backup.wrong_with([]))

    def test_strange_requests(self):
        _, connect = self.serve()
        for device, start, count in (("../sda1", 0, 4096), ("loop0", 0, 4096), ("sda1", 1, 4096), ("sda1", 0, 1 << 60), ("sda99", 0, 4096)):
            with self.assertRaises(backup.Broken):
                list(backup.pieces(connect, device, start, start + count))

    def test_no_room(self):
        _, connect = self.serve()
        folder, about, said = self.make(connect, room=lambda path: 0 if backup.APPS in path.name else 1 << 40)
        self.assertFalse(about["apps"])
        self.assertTrue(about["whole"])
        self.assertEqual(backup.ready(), [])
        self.assertEqual(len(backup.known()), 1)
        self.assertFalse([path for path in folder.iterdir() if backup.APPS in path.name])

    def test_stop_leaves_nothing_half(self):
        _, connect = self.serve()
        count = iter(range(1000))
        with self.assertRaises(backup.Stopped):
            self.make(connect, stop=lambda: next(count) > 12)
        self.assertEqual(list((self.folder / "backups").iterdir()), [])

    def test_damage_is_found(self):
        _, connect = self.serve()
        folder, about, _ = self.make(connect)
        for entry in about["partitions"]:
            path = folder / entry["file"]
            data = bytearray(path.read_bytes())
            data[len(data) // 2] ^= 1
            path.write_bytes(data)
            with self.assertRaises(backup.Broken):
                backup.verify(folder)
            data[len(data) // 2] ^= 1
            path.write_bytes(data[:-1])
            with self.assertRaises(backup.Broken):
                backup.verify(folder)
            path.write_bytes(data)
        backup.verify(folder)

    def test_the_programs_cannot_write_to_the_headset(self):
        program = (HERE / "src" / "keep.c").read_text()
        self.assertFalse(re.search(r"\bwrite\(|pwrite|O_RDWR|O_WRONLY|BLKDISCARD|BLKZEROOUT|fopen|SG_IO|UFS", program))
        self.assertFalse(re.search(r"fastboot[\"' ,]+(flash|erase|format)|[\"'](flash|erase|format|flashing|set_active|oem)[\"' ]", (HERE / "backup.py").read_text()))
        begin = (HERE / "init").read_text()
        part = begin[begin.index("quest3_keep=1"):]
        part = part[:part.index("\nfi\n")]
        self.assertFalse(re.search(r"\bdd\b|\bmount\b|mkfs|blkdiscard|of=", part))
        self.assertLess(part.index("q3keep usb0"), part.index("reboot -f"))


if __name__ == "__main__":
    unittest.main()
