import hashlib
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "app")]
import download_parts
import pack_installer
import package_backend
import paths
import setup_steps as setup

NAMES = {"Image-Quest3": "Image", "modules-Quest3.tar.gz": "modules.tar.gz", "q2gl-Quest3.tar.gz": "q2gl.tar.gz"}


class PathsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def test_old_names_still_work(self):
        for new, old in NAMES.items():
            self.assertEqual(paths.part(self.folder, new).name, new)
            (self.folder / old).write_bytes(b"old")
            self.assertEqual(paths.part(self.folder, new).name, old)
        with mock.patch.object(setup, "PARTS", self.folder), mock.patch.object(setup, "pins", lambda: {"address": "", "files": {}}):
            self.assertTrue(setup.have_parts())
            (self.folder / "Image").unlink()
            self.assertFalse(setup.have_parts())

    def test_new_names_come_first(self):
        for name in ("Image", "Image-Quest3"):
            (self.folder / name).write_bytes(name.encode())
        self.assertEqual(paths.part(self.folder, "Image-Quest3").name, "Image-Quest3")

    def test_a_right_old_file_is_not_downloaded_again(self):
        (self.folder / "Image").write_bytes(b"kernel")
        (self.folder / "modules.tar.gz").write_bytes(b"older drivers")
        listed = {"files": {name: hashlib.sha256(data).hexdigest() for name, data in (("Image-Quest3", b"kernel"), ("modules-Quest3.tar.gz", b"drivers"))}}
        saved = []
        download_parts.download("Quest3", "v1", self.folder, lambda address: json.dumps(listed).encode(), lambda address, target, checksum: saved.append(target.name))
        self.assertEqual(saved, ["modules-Quest3.tar.gz"])

    def test_the_app_has_every_file_of_the_start_image(self):
        source = (HERE / "image.py").read_text(encoding="utf-8")
        wanted = {f"quest3/{name}" for name in re.findall(r'\btext\("([^"]+)"\)', source)}
        self.assertGreater(len(wanted), 20)
        self.assertEqual(sorted(wanted - set(package_backend.resources())), [])

    def test_the_packed_installer_has_all_of_its_window(self):
        found = {f"tkinter.{name.strip()}" for path in HERE.glob("*.py") for line in re.findall(r"^from tkinter import (.+)$", path.read_text(encoding="utf-8"), re.M) for name in line.split(",")}
        self.assertIn("tkinter.simpledialog", found)
        self.assertEqual(found - set(pack_installer.imports([])), set())


if __name__ == "__main__":
    unittest.main()
