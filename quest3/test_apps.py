import importlib.machinery
import importlib.util
import io
import re
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "quest3s"))
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("crash", str(HERE / "steamos-crash"))
crash = importlib.util.module_from_spec(importlib.util.spec_from_loader("crash", loader))
loader.exec_module(crash)
BASH = shutil.which("bash", path=r"C:\Program Files\Git\bin") or "bash"


class Apps(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.at = pathlib.Path(self.folder.name)
        self.home = self.at / "home"
        for name in ("Downloads/hello_xr-Vulkan.apk", "Downloads/OpenBrush Quest.APK", "Applications/q3s-1/game.apk", ".local/x.apk", "Downloads/a.txt"):
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.script = (HERE / "steamos-apps").read_text(encoding="utf-8").replace("/dev/kmsg", "said")

    def tearDown(self):
        self.folder.cleanup()

    def run_it(self, *what, before=""):
        script = self.script.replace("case ${1:-} in", before + "\ncase ${1:-} in", 1)
        return subprocess.run([BASH, "-c", script, "apk", *what], cwd=self.at, env={**__import__("os").environ, "APPS_HOME": "home"}, capture_output=True, text=True, timeout=30)

    def test_only_the_users_own_apps_are_listed(self):
        out = self.run_it().stdout
        self.assertIn("  hello_xr-Vulkan.apk\n", out)
        self.assertIn("  OpenBrush Quest.APK\n", out)
        self.assertNotIn("game.apk", out)
        self.assertNotIn("x.apk\n  ", out.split("Downloads:")[1].replace("hello_xr-Vulkan.apk", ""))

    def test_a_part_of_the_name_is_enough(self):
        chosen = 'start() { pick "$1"; }'
        self.assertEqual(self.run_it("start", "openbrush", before=chosen).stdout.strip(), "home/Downloads/OpenBrush Quest.APK")
        for name in ("nothing", "apk"):
            self.assertNotEqual(self.run_it("start", name, before=chosen).returncode, 0)

    def test_nothing_starts_while_something_is_missing(self):
        done = self.run_it("start", "hello", before="check() { return 1; }; python3() { echo STARTED; }; tee() { cat; }")
        self.assertEqual(done.returncode, 1)
        self.assertNotIn("STARTED", done.stdout)
        self.assertIn("missing", done.stdout)

    def test_the_beginning_of_a_crash_is_passed_on(self):
        at = "01-01 20:59:37.971 "
        lines = ["junk", at + "  207   210 I SystemServer: starting power", at + "   99    99 E Other: bad 12", at + "   99    99 E Other: bad 13", at + "  849   849 F DEBUG   : *** *** ***",
                 at + "  849   849 F DEBUG   : pid: 207, tid: 838, name: RenderThread  >>> system_server <<<", at + "  849   849 F DEBUG   : signal 6 (SIGABRT)", at + "  849   849 F DEBUG   : Abort message: 'why'",
                 at + "  849   849 F DEBUG   :     x0  b400007e38cffb4c  x1  0000000000000089", at + "  849   849 F DEBUG   :       #00 pc 00000000000868cc  libc.so (abort)"]
        for tid in range(839, 900):
            lines += [at + f"  849   849 F DEBUG   : pid: 207, tid: {tid}, name: other  >>> system_server <<<", at + "  849   849 F DEBUG   :       #00 pc 0  libc.so (syscall)"]
        out = "\n".join(crash.report(lines))
        for part in ("process 207", "RenderThread", "SIGABRT", "'why'", "(abort)", "starting power", "bad 12"):
            self.assertIn(part, out)
        for part in ("(syscall)", "b400007e38cffb4c", "bad 13", "tid: 839"):
            self.assertNotIn(part, out)
        self.assertEqual(crash.report([]), ["== different errors before it: 0"])

    def test_every_crashed_program_is_told_once(self):
        lines = []
        for number, name in enumerate(["settings", "systemui", "settings", "settings", "system_server"]):
            lines += [f"01-01 20:59:37.971   {800 + number}   {800 + number} F DEBUG   : {text}" for text in ("*** ***", f"pid: {200 + number}, tid: 1, name: R  >>> {name} <<<", "signal 6")]
        out = crash.report(lines)
        self.assertEqual([line.split()[-1] for line in out if line.startswith("== crash")], ["200", "201", "204"])

    @unittest.skipUnless(BASH, "needs bash")
    def test_android_gets_graphics_memory(self):
        patch = (HERE.parent / "tools/q2apps/lepton-patch.sh").read_text(encoding="utf-8")
        part = re.search(r"    if ! grep -q 'q2: ashmem'.*?\n    fi\n", patch, re.S)[0]
        with tempfile.TemporaryDirectory() as folder:
            mounts = pathlib.Path(folder) / "mounting.sh"
            mounts.write_bytes(b'f() {\n        podman_mount_entry "/dev/kgsl-3d0" "/dev/kgsl-3d0" rw\n}\n')
            for _ in range(2):
                subprocess.run([BASH, "-c", f'LL="{pathlib.Path(folder).as_posix()}"; LP=""\n{part}'], check=True)
            text = mounts.read_text()
            subprocess.run([BASH, "-n", mounts.as_posix()], check=True)
        self.assertEqual(text.count('[[ -e /dev/dma_heap/system ]] && podman_mount_entry "/dev/dma_heap/system" "/dev/dma_heap/system" rw\n'), 1)
        self.assertEqual(text.count('podman_mount_entry "/dev/ion" "/dev/ion" rw'), 1)

    @unittest.skipUnless(BASH, "needs bash")
    def test_steamvr_knows_when_an_android_app_runs(self):
        init = (HERE.parent / "image/src/init/init").read_text(encoding="utf-8")
        line = re.search(r'  if \[ -n "\$RUNNING" \].*', init)[0]
        layer = (HERE.parent / "image/src/layer/q2vrdisplay.c").read_text(encoding="utf-8")
        self.assertIn('#define ANDROID_APP "/run/android-app"', layer)
        with tempfile.TemporaryDirectory() as folder:
            mark = pathlib.Path(folder) / "android-app"
            for running, there in (("", False), ("lepton-a", True), ("lepton-a", True), ("", False)):
                subprocess.run([BASH, "-c", f"RUNNING={running}\n" + line.replace("/run/android-app", mark.as_posix())], check=True)
                self.assertEqual(mark.exists(), there)

    def test_the_image_has_all_parts(self):
        import pack_ramtest as port
        root = (HERE / "steamos-root").read_text(encoding="utf-8")
        self.assertIn("cp /etc/quest3-apps $NR/usr/bin/apk", root)
        self.assertIn("cp /etc/quest3-crash $NR/opt/quest3/crash", root)
        self.assertNotIn("leptonlog;", root.split("for name in hardware", 1)[1].split("\n", 1)[0])
        with tarfile.open(fileobj=io.BytesIO(port.apps())) as files:
            starter = files.extractfile("q3sapps/apk.py").read().decode()
        self.assertIn("UNIT = 'q3s-apk-game'", starter)
        self.assertIn("MODEL = 'Quest 3' if", starter)
        init = port.rename((HERE.parent / "image/src/init/init").read_bytes().replace(b"\r\n", b"\n")).decode()
        for part in ("head -c 200000000 ", "$D/$c-relay.log", "/usr/bin/q3sleptonlog", "q3sgpu-android.tar.gz", "q3s-leptonlog.service", '$GV/.q2gpu"', "/var/lib/q3s/lepton_nopc"):
            self.assertIn(part, init, part)


if __name__ == "__main__":
    unittest.main()
