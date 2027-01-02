import hashlib
import json
import pathlib
import tempfile
import unittest

import download_parts


class Download(unittest.TestCase):
    def run_with(self, files, have=()):
        saved = []
        with tempfile.TemporaryDirectory() as temp:
            folder = pathlib.Path(temp)
            for name, data in have:
                (folder / name).write_bytes(data)
            listed = json.dumps({"files": files}).encode()
            download_parts.download("Quest3S", "v1", folder, lambda address: listed, lambda address, target, checksum: saved.append(target.name))
        return saved

    def test_only_what_is_missing_or_different(self):
        right = hashlib.sha256(b"right").hexdigest()
        files = {"a-Quest3S": right, "b-Quest3S": right, "c-Quest3S": right}
        self.assertEqual(self.run_with(files, [("a-Quest3S", b"right"), ("b-Quest3S", b"old")]), ["b-Quest3S", "c-Quest3S"])

    def test_a_name_that_leaves_the_folder(self):
        for name in ("../x", "a/b", "a\\b"):
            with self.assertRaises(OSError):
                self.run_with({name: "0"})

    def test_no_release(self):
        with self.assertRaises(OSError):
            download_parts.download("Quest3", "v0", pathlib.Path("unused"), lambda address: None)


if __name__ == "__main__":
    unittest.main()
