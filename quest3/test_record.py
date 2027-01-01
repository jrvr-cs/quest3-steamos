import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
BASH = shutil.which("bash")
TOOLS = {
    "id": "echo 0",
    "sync": "exit 0",
    "pgrep": "echo 7",
    "sleep": "[ ! -e stop ] || { : > stopped; kill -9 $PPID; exit; }; /usr/bin/sleep 0.05",
    "find": "[ ! -e recording ] || echo there",
}
VIDEO = """video_driver() { cp own/recorder.test seen 2>/dev/null; echo loaded >> calls; [ ! -e crash ] || kill -9 $$; [ ! -e broken ]; }
video_node() { touch "$2"; }
"""


@unittest.skipUnless(BASH, "needs bash")
class Record(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.at = pathlib.Path(folder.name)
        for name in ("tools", "own", "here/modules"):
            (self.at / name).mkdir(parents=True)
        for name, text in TOOLS.items():
            (self.at / "tools" / name).write_text(f"#!/bin/sh\n{text}\n", newline="\n")
            (self.at / "tools" / name).chmod(0o755)
        (self.at / "here/video").write_text(VIDEO, newline="\n")
        for name in ("recorder.so", "recorder-check", "modules/quest3.video"):
            (self.at / "here" / name).touch()
        for name in ("loaded", "log", "calls"):
            (self.at / name).touch()
        (self.at / "state").write_text("running\n", newline="\n")
        self.start("first")
        text = (HERE / "steamos-record").read_text(encoding="utf-8")
        for old, new in (("/dev/quest3-encoder", "node"), ("/opt/quest3", "./here"), ("/var/lib/quest3", "own"), ("/tmp/quest3-recorder.log", "log"), ("/proc/sys/kernel/random/boot_id", "boot"),
                         ("/dev/kmsg", "/dev/null"), ("/run/quest3-tracking.loaded", "loaded"), ("/tmp/q3svr/state", "state"), ("/tmp/quest3-recorder.h264", "out")):
            self.assertIn(old, text)
            text = text.replace(old, new)
        text = text.replace("case \"${1:-}\" in\n  chip", "try() { [ ! -e bad ]; }\ncase \"${1:-}\" in\n  chip", 1)
        self.script = 'export PATH="$PWD/tools:$PATH"\n' + text

    def start(self, name):
        (self.at / "boot").write_text(name + "\n", newline="\n")

    def has(self, *names):
        return [name for name in names if (self.at / name).exists()]

    def say(self, *what):
        return subprocess.run([BASH, "-c", self.script, "record", *what], cwd=self.at, capture_output=True, text=True, timeout=20)

    def auto(self):
        running = subprocess.Popen([BASH, "-c", self.script, "record", "auto"], cwd=self.at, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.end, running)
        return running

    def end(self, running):
        if running.poll() is None:
            (self.at / "stop").touch()
            self.assertTrue(self.until(lambda: self.has("stopped")))
            running.wait(10)
            (self.at / "stop").unlink()
            (self.at / "stopped").unlink()
            time.sleep(0.2)

    def until(self, check):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if check():
                return True
            time.sleep(0.05)
        return False

    def test_it_switches_on_by_itself(self):
        self.auto()
        self.assertTrue(self.until(lambda: self.has("node") and not self.has("own/recorder.test")))
        self.assertEqual((self.at / "seen").read_text(), "first\n")
        self.assertEqual(self.has("own/recorder.crashed", "own/recorder.busy"), [])

    def test_a_crash_in_the_test_keeps_it_off_until_asked(self):
        (self.at / "crash").touch()
        self.auto().wait(15)
        self.assertEqual(self.has("own/recorder.test", "node"), ["own/recorder.test"])
        (self.at / "crash").unlink()
        self.start("second")
        running = self.auto()
        self.assertTrue(self.until(lambda: self.has("own/recorder.crashed")))
        time.sleep(1)
        self.assertEqual((self.at / "calls").read_text(), "loaded\n")
        self.assertEqual(self.has("node", "own/recorder.test"), [])
        self.end(running)
        self.assertIn("stopped while the video chip", self.say().stdout)
        self.assertEqual(self.say("chip").returncode, 0)
        self.assertEqual(self.has("node", "own/recorder.crashed", "own/recorder.test"), ["node"])

    def test_a_crash_in_a_recording_is_noticed_and_an_empty_battery_otherwise_is_not(self):
        running = self.auto()
        self.assertTrue(self.until(lambda: self.has("node") and not self.has("own/recorder.test")))
        (self.at / "recording").touch()
        (self.at / "log").write_text("started")
        self.assertTrue(self.until(lambda: self.has("own/recorder.busy")))
        self.assertEqual(self.say("chip").returncode, 1)
        (self.at / "recording").unlink()
        self.assertTrue(self.until(lambda: not self.has("own/recorder.busy")))
        self.end(running)
        self.start("second")
        (self.at / "node").unlink()
        running = self.auto()
        self.assertTrue(self.until(lambda: self.has("node") and not self.has("own/recorder.test")))
        (self.at / "recording").touch()
        (self.at / "log").write_text("started again")
        self.assertTrue(self.until(lambda: self.has("own/recorder.busy")))
        self.end(running)
        (self.at / "recording").unlink()
        (self.at / "node").unlink()
        self.start("third")
        self.auto()
        self.assertTrue(self.until(lambda: self.has("own/recorder.crashed")))
        time.sleep(1)
        self.assertEqual(self.has("node", "own/recorder.busy"), [])

    def test_the_processor_stays_chosen(self):
        self.assertEqual(self.say("cpu").returncode, 0)
        self.start("second")
        self.auto()
        time.sleep(1.5)
        self.assertEqual(self.has("node"), [])
        self.assertEqual((self.at / "calls").read_text(), "")
        self.assertIn("as you chose", self.say().stdout)
        self.say("chip")
        self.assertEqual(self.has("node", "own/recorder.off"), ["node"])

    def test_a_failed_test_is_no_crash(self):
        for name in ("bad", "broken"):
            (self.at / name).touch()
            self.assertEqual(self.say("chip").returncode, 1)
            self.assertEqual(self.has("node", "own/recorder.test", "own/recorder.crashed"), [])
            (self.at / name).unlink()

    def test_it_is_started_with_steamos(self):
        root = (HERE / "steamos-root").read_text(encoding="utf-8")
        self.assertIn("ExecStart=/usr/bin/record auto", root)
        self.assertIn("ln -sf ../quest3-record.service $W/multi-user.target.wants/", root)


if __name__ == "__main__":
    unittest.main()
