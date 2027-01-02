import importlib.machinery
import importlib.util
import io
import os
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
        (self.at / "script").write_text(script, encoding="utf-8", newline="\n")
        return subprocess.run([BASH, "script", *what], cwd=self.at, env={**__import__("os").environ, "APPS_HOME": "home"}, capture_output=True, text=True, timeout=30)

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

    @unittest.skipUnless(BASH, "needs bash")
    def test_the_trial_reaches_androids_graphics_driver(self):
        patch = (HERE.parent / "tools/q2apps/lepton-patch.sh").read_text(encoding="utf-8")
        parts = [re.search(start + r".*?\n    fi\n", patch, re.S)[0] for start in (r"    if grep -q 'props_echo \"ro.product.model=Lepton\"", r"    if ! grep -q 'q2: quest layer'")]
        with tempfile.TemporaryDirectory() as folder:
            place = pathlib.Path(folder)
            (place / "mounting.sh").write_bytes(b'f() {\n        podman_mount_entry "/dev/kgsl-3d0" "/dev/kgsl-3d0" rw\n}\n')
            (place / "properties.sh").write_bytes(b'g() {\n  props_echo "ro.product.model=Lepton"\n  props_echo "ro.product.manufacturer=Valve"\n}\n')
            for _ in range(2):
                subprocess.run([BASH, "-c", f'LL="{place.as_posix()}"; LP=""\n' + "".join(parts)], check=True)
            code = f'podman_mount_entry() {{ echo "mount $*"; }}; props_echo() {{ echo "$*"; }}; . "{place.as_posix()}/mounting.sh"; . "{place.as_posix()}/properties.sh"; f; g'
            with_it = subprocess.run([BASH, "-c", "export LEPTON_Q2_TURNIP=sysmem LEPTON_Q2_SWITCH=/run/android-switch; " + code], check=True, capture_output=True, text=True).stdout
            without = subprocess.run([BASH, "-c", "unset LEPTON_Q2_SWITCH LEPTON_Q2_TURNIP; " + code], check=True, capture_output=True, text=True).stdout
            usual = subprocess.run([BASH, "-c", "export LEPTON_Q2_TURNIP=sysmem LEPTON_Q2_SWITCH=; " + code], check=True, capture_output=True, text=True).stdout
            old = subprocess.run([BASH, "-c", "export LEPTON_Q2_OLDVR=ab12; " + code], check=True, capture_output=True, text=True).stdout
        self.assertEqual(with_it.count("mount /run/android-switch /vendor/etc/turnip ro\n"), 1)
        self.assertEqual(with_it.count("debug.mesa.tu.debug.file=/vendor/etc/turnip/switch\n"), 1)
        self.assertNotIn("turnip", without)
        self.assertNotIn("mesa", without)
        self.assertNotIn("sysmem", with_it)
        self.assertEqual(usual.count("debug.mesa.tu.debug=sysmem\n"), 1)
        self.assertNotIn("vrapi", usual + without + with_it)
        self.assertEqual(old.count("mount /opt/quest3/oldvr.so /data/quest3/libvrapi.so ro\n"), 1)
        self.assertIn("[[ -e /opt/quest3/systemactivities.apk ]]; then podman_mount_entry /opt/quest3/systemactivities.apk /vendor/app/Q3OldVr/Q3OldVr.apk ro; fi; fi", patch)
        self.assertEqual(old.count("ro.lepton.soreplace.ab12=/data/quest3/libvrapi.so\n"), 1)
        self.assertNotIn("turnip", usual)

    @unittest.skipUnless(BASH, "needs bash")
    def test_the_trial_goes_through_all_settings(self):
        script = (HERE / "steamos-apps").read_text(encoding="utf-8")
        body = re.search(r"^settings=.*?\n", script, re.M)[0] + re.search(r"^trial\(\) \{.*?^\}\n", script, re.M | re.S)[0]
        with tempfile.TemporaryDirectory() as folder:
            tools = f'switch="{pathlib.Path(folder).as_posix()}"; unit=x; APPS_PART=0; systemctl() {{ :; }}; say() {{ echo "$*"; }}; beeps() {{ echo "$1:$(cat "$switch/switch")"; }}\n'
            out = subprocess.run([BASH, "-c", tools + body + 'trial; echo "end:$(cat "$switch/switch")"'], check=True, capture_output=True, text=True).stdout.splitlines()
        for line in ("1:", "2:flushall", "3:sysmem", "4:nolrz", "5:noconcurrentresolves,noconcurrentunresolves", "end:sysmem"):
            self.assertIn(line, out)

    @unittest.skipUnless(BASH, "needs bash")
    def test_waiting_for_vr_ends(self):
        script = (HERE / "steamos-apps").read_text(encoding="utf-8")
        body = re.search(r"^start\(\) \{.*?^\}\n", script, re.M | re.S)[0]
        for log, said, never in (("I ActivityManager: Start proc 1185:com.a.b/u0a1 for", "it did not go into VR", "the app is in VR"), ("Start proc 1:com.a.b/u0 x\nxrBeginSession", "the app is in VR", "did not go into VR"), ("Start proc 1:com.a.b/u0 x\nI q3oldvr : eye 0: picture of 1, part", "the app is in VR", "did not go into VR"), ("Start proc 1:com.a.b/u0 x\nI q3oldvr : session runs", "did not go into VR", "the app is in VR"), ("Start proc 1:com.a.b/u0 x\nI q3oldvr : session waits", "did not go into VR", "the app is in VR"), ("nothing", "it did not go into VR", "the app opened")):
            with tempfile.TemporaryDirectory() as folder:
                place = pathlib.Path(folder).as_posix()
                tools = (f'logs="{place}"; unit=x; APPS_STEP=0; switch="{place}/s"; starter=x; pick() {{ echo /a/b.apk; }}; check() {{ :; }}; tell() {{ :; }}; note() {{ cat > /dev/null; }}; say() {{ echo "$*"; }}; systemctl() {{ :; }}; hands() {{ :; }}; '
                         f'pgrep() {{ :; }}; python3() {{ echo "extra data: 0 files, 0 MB, for com.a.b"; printf "%s\\n" "$LOG" > "{place}/c-logcat.log"; }}\n')
                out = subprocess.run([BASH, "-c", tools + body.replace("/tmp/quest3-apps.start", place + "/start") + 'start b ""'], capture_output=True, text=True, env={**os.environ, "LOG": log}, timeout=60).stdout
                self.assertIn(said, out)
                self.assertNotIn(never, out)

    @unittest.skipUnless(BASH, "needs bash")
    def test_the_hands_can_be_turned(self):
        body = re.search(r"^hands\(\) \{.*?^\}\n", (HERE / "steamos-apps").read_text(encoding="utf-8"), re.M | re.S)[0]
        with tempfile.TemporaryDirectory() as folder:
            place = pathlib.Path(folder).as_posix()
            tools = 'note() { cat; }; say() { echo "$*"; }; as_user() { case "$*" in *"podman ps"*) echo lepton-5;; *setprop*) echo "set<${*: -1}>";; esac; }\n'
            run = lambda words, name="com.a.b": subprocess.run([BASH, "-c", tools + body + f"package={name}; hands " + words], capture_output=True, text=True, env={**os.environ, "APPS_HANDS": place + "/new/hands"}, timeout=60)
            self.assertIn("set<-12 17 8 52 29 2>", run("").stdout)
            self.assertIn("set<-20 17 8 52 29 2>", run("up -20").stdout)
            self.assertIn("set<-20 17 8 52 29 35>", run("inward 35").stdout)
            for wrong in ("up", "up 181", "up 08", "side 5", "inward 201", "'up; x' 1", "up 1.5"):
                out = run(wrong)
                self.assertEqual(out.returncode, 1, wrong)
                self.assertNotIn("set<", out.stdout)
            self.assertIn("up -20, roll 17, turn 8 degrees, forward 52, raise 29, inward 35 mm", run("").stdout)
            self.assertIn("set<-12 17 8 52 29 2>", run("", "com.c.d").stdout)
            self.assertIn("set<-12 17 8 52 29 2>", run("reset").stdout)
            self.assertIn("set<-12 17 8 52 29 2>", run("").stdout)
            self.assertEqual(run("", "'../x'").returncode, 1)

    @unittest.skipUnless(BASH, "needs bash")
    def test_the_report_says_what_the_game_loaded(self):
        script = (HERE / "steamos-apps").read_text(encoding="utf-8")
        body = re.search(r"^inside\(\) \{.*?^\}\n", script, re.M | re.S)[0]
        with tempfile.TemporaryDirectory() as folder:
            place = pathlib.Path(folder)
            lines = ["01-01 23:06:45.865   205   232 I ActivityManager: Start proc 942:com.a.b/u0a14 for top-activity", "01-01 23:06:46.100   942   995 W Unity   : Oculus Plugin could not be loaded.", "01-01 23:06:46.200   205   995 I Other   : not from the game at all"]
            lines += [f"01-01 23:06:47.{n:03}   942   995 I Unity   : line number {n} of the game" for n in range(150)]
            lines += ["01-01 23:06:48.000   942   995 I q3oldvr : session state 5 of the game"]
            (place / "c-logcat.log").write_text("\n".join(lines) + "\n", newline="\n")
            for name, command in (("7", b"com.a.b\0"), ("8", b"other\0")):
                (place / "proc" / name).mkdir(parents=True)
                (place / "proc" / name / "cmdline").write_bytes(command)
                (place / "proc" / name / "maps").write_text(f"7a-7b r-xp 00000000 00:2a 99 /data/quest3/libvrapi{name}.so\n", newline="\n")
                (place / "proc" / name / "mountinfo").write_text("", newline="\n")
            tools = (f'logs="{place.as_posix()}"; package=com.a.b; APPS_PROC="{place.as_posix()}/proc"; note() {{ cat; }}; as_user() {{ case "$*" in *"podman ps"*) echo lepton-5;; *"pm path com.oculus.systemactivities"*) echo package:/vendor/app/x.apk;; *getprop*) echo "[ro.lepton.soreplace.ab]: [/data/x]"; echo "[other]: [1]";; esac; }}\n')
            out = subprocess.run([BASH, "-c", tools + body.replace("/tmp/quest3-apps.game", place.as_posix() + "/game") + "inside"], capture_output=True, text=True, timeout=60).stdout
        for line in ("number 942", "Oculus Plugin could not be loaded", "session state 5", "r-xp 00000000 /data/quest3/libvrapi7.so", "ro.lepton.soreplace.ab", "stand-in for Meta's system app: package:/vendor/app/x.apk"):
            self.assertIn(line, out)
        for line in ("not from the game", "libvrapi8", "line number 140 ", "[other]"):
            self.assertNotIn(line, out)

    def test_the_image_has_all_parts(self):
        import pack_ramtest as port
        root = (HERE / "steamos-root").read_text(encoding="utf-8")
        self.assertIn("cp /etc/quest3-apps $NR/usr/bin/apk", root)
        self.assertIn("cp /etc/quest3-oldvr.so $NR/opt/quest3/oldvr.so", root)
        self.assertIn("! systemctl is-active -q $unit || tell; systemctl stop $unit", (HERE / "steamos-apps").read_text(encoding="utf-8"))
        self.assertIn("cp /etc/quest3-systemactivities.apk $NR/opt/quest3/systemactivities.apk", root)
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
