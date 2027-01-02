import hashlib
import importlib.machinery
import importlib.util
import pathlib
import re
import shutil
import subprocess
import tempfile
import types
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = (HERE / "steamos-stream").read_text(encoding="utf-8")
BASH = next((path for path in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash")) if path and pathlib.Path(path).is_file()), None)
CLIENT = '#!/bin/bash\nSCRIPT_DIR="$(pwd)"\ncd "${SCRIPT_DIR}"\n./vrlink "$@" &\n'

INIT = (HERE.parent / "image/src/init/init").read_text(encoding="utf-8")
loader = importlib.machinery.SourceFileLoader("stream_watch", str(HERE / "stream-watch"))
watch = importlib.util.module_from_spec(importlib.util.spec_from_loader("stream_watch", loader))
loader.exec_module(watch)


class Stream(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def hook(self):
        parts = [re.search(r"^hook=.*$", SCRIPT, re.M)[0], 'say() { echo "$*"; }', "client=client.sh", re.search(r"^hooked\(\) \{.*?^\}", SCRIPT, re.M | re.S)[0], "hooked"]
        return subprocess.run([BASH, "-c", "\n".join(parts)], cwd=self.folder, capture_output=True, text=True)

    @unittest.skipUnless(BASH, "needs bash")
    def test_the_client_is_changed_once(self):
        client = self.folder / "client.sh"
        client.write_text(CLIENT, newline="\n")
        for _ in range(2):
            done = self.hook()
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
            self.assertEqual(client.read_text(), CLIENT.replace('cd "${SCRIPT_DIR}"\n', 'cd "${SCRIPT_DIR}"\n[ ! -e /dev/quest3-decoder ] || . /opt/quest3/stream-env\n'))
        self.assertEqual([path.name for path in self.folder.iterdir()], ["client.sh"])

    @unittest.skipUnless(BASH, "needs bash")
    def test_an_unknown_client_stays_as_it_is(self):
        client = self.folder / "client.sh"
        client.write_text("#!/bin/bash\n./vrlink\n", newline="\n")
        done = self.hook()
        self.assertEqual((done.returncode, client.read_text()), (1, "#!/bin/bash\n./vrlink\n"))
        self.assertIn("another start script", done.stdout)
        client.unlink()
        self.assertIn("is not on this disk", self.hook().stdout)

    def test_a_crash_does_not_start_quest_os(self):
        driver = (HERE / "steamos-video").read_text(encoding="utf-8")
        self.assertLess(driver.index("echo 0 > /proc/sys/kernel/panic"), driver.index("insmod"))
        self.assertLess(driver.index("/proc/sys/kernel/panic)\" = 0"), driver.index("insmod"))
        for name in ("steamos-record", "steamos-stream"):
            text = (HERE / name).read_text(encoding="utf-8")
            self.assertNotIn("insmod", text)
            self.assertIn("video_driver && video_node", text)

    def program(self, number, name, threads=(), state="S", command=""):
        for folder, title in ((self.folder / number, name), *((self.folder / number / "task" / thread, title) for thread, title in threads)):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "comm").write_text(title + "\n")
            (folder / "cmdline").write_text(f"{command}\0-c\0there\0")
            (folder / "stat").write_text(f"{folder.name} ({title}) {state} " + " ".join(["0"] * 10 + ["30", "12"] + ["0"] * 10))

    def test_the_client_goes_first_and_the_menu_is_told(self):
        calls, flag = [], self.folder / "on"

        def refuse(*_):
            raise PermissionError(1, "Operation not permitted")

        system = types.SimpleNamespace(PRIO_PROCESS=0, SCHED_RR=2, sched_param=lambda number: number, sched_setaffinity=lambda *what: calls.append(("cores", *what)),
                                       setpriority=lambda *what: calls.append(("nice", *what)), sched_setscheduler=lambda *what: calls.append(("first", *what)))
        flag.write_text("")
        client = watch.Client(str(self.folder), str(flag), system)
        self.assertFalse(flag.exists())
        self.program("70", "vrlinkquery", command="./vrlinkquery")
        self.program("69", "bash", command="/bin/bash")
        self.program("68", "vrlinkrunthread", command="")
        self.program("71", "vrlink", state="Z", command="./vrlink")
        self.assertIsNone(client.find())
        self.assertFalse(flag.exists())
        self.program("72", "vrlinkrunthread", (("72", "vrlinkrunthread"), ("73", "RXThread"), ("75", "RenderThread")), command="./vrlink")
        self.assertEqual(client.find(), "72")
        self.assertTrue(flag.exists())
        client.threads()
        client.threads()
        self.assertEqual(sorted(calls, key=str), sorted([("cores", 72, range(2, 6)), ("nice", 0, 72, -8), ("cores", 73, range(2, 6)), ("nice", 0, 73, -8), ("first", 73, 2, 15), ("first", 72, 2, 15), ("cores", 75, range(2, 6)), ("nice", 0, 75, -8)], key=str))
        system.sched_setscheduler = refuse
        self.program("72", "vrlinkrunthread", (("74", "RXThread"),), command="./vrlink")
        client.threads()
        self.assertEqual(client.refused, {"first: Operation not permitted"})
        self.assertIn("RXThread 21 %", client.busiest(2))
        shutil.rmtree(self.folder / "72")
        self.assertFalse(client.is_client("72"))
        client.threads()
        client.end()
        self.assertFalse(flag.exists())

    def test_which_way_the_stream_comes(self):
        table = self.folder / "dev"
        table.write_text("Inter-|   Receive\n face |bytes\n  usb0: 1000000 2 3\n wlan0: 500 1 1\n    lo: 9 9 9\n")
        before = watch.carried(str(table))
        self.assertEqual(before, {"usb0": 1000000, "wlan0": 500})
        self.assertEqual(watch.rates(before, {"usb0": 26000000, "wlan0": 500}, 1), "cable 200 Mbit/s, Wi-Fi 0 Mbit/s")
        self.assertEqual(watch.carried(str(self.folder / "none")), {})

    def test_how_fast_the_cable_is(self):
        self.assertEqual(watch.cable(str(self.folder / "none")), "unknown, plug direction set in the driver: unknown")
        speed = self.folder / "sys/class/udc/a600000.dwc3/current_speed"
        plug = self.folder / "sys/bus/platform/devices/a600000.ssusb/orientation"
        for file in (speed, plug):
            file.parent.mkdir(parents=True)
        plug.write_text("none\n")
        for text, name in (("super-speed\n", "USB 3"), ("high-speed\n", "USB 2"), ("UNKNOWN\n", "UNKNOWN")):
            speed.write_text(text)
            self.assertEqual(watch.cable(str(self.folder / "sys")), f"{name}, plug direction set in the driver: none")
        said = SCRIPT[SCRIPT.index("cable() {"):SCRIPT.index("watch() {")]
        self.assertIn("USB 3 port of the PC", said)
        self.assertLess(SCRIPT.index("decodes streams until"), SCRIPT.rindex("\n  cable\n"))

    def test_wifi_saves_power_again_afterwards(self):
        for before in ("on", "off"):
            state, sent = [before], []

            def ask(*command):
                if command[3] == "set":
                    sent.append(command[-1])
                    state[0] = command[-1]
                return f"Power save: {state[0]}\n"

            radio = watch.Radio(ask)
            self.assertIn("now: off", radio.awake())
            radio.back()
            self.assertEqual((state[0], sent), (before, ["off", "on"] if before == "on" else []))
        radio = watch.Radio(lambda *_: "")
        self.assertIn("unknown", radio.awake())
        self.assertEqual(radio.link(), "")

    def test_ten_bits_are_tried_in_the_headset(self):
        self.assertIn("decode ten $here/ten.h265 1280 736", SCRIPT)
        self.assertLess(SCRIPT.index("  ten_bits\n  rm -f /var/lib/q3s/gametune/plain\n  watch"), SCRIPT.index("decodes streams until"))
        self.assertIn("cp /etc/quest3-ten.h265 $NR/opt/quest3/ten.h265", (HERE / "steamos-root").read_text(encoding="utf-8"))
        self.assertIn('"ten.h265"', (HERE / "image.py").read_text(encoding="utf-8"))
        self.assertNotIn("QUEST3_STREAM_WAIT", (HERE / "stream-env").read_text(encoding="utf-8"))

    def test_the_headset_and_the_pc_share_one_menu(self):
        self.assertNotIn(watch.FLAG, (HERE.parent / "image/src/hmd/driver_q2hmd.cpp").read_text(encoding="utf-8"))
        self.assertNotIn("remote_dashboard_", INIT)
        self.assertIn('b"Steam Frame".ljust(17', (HERE / "image.py").read_text(encoding="utf-8"))
        self.assertIn(f"STREAM = '{watch.FLAG}'", INIT)
        self.assertIn(watch.FLAG, SCRIPT)

    @unittest.skipUnless(BASH, "needs bash")
    def test_only_known_shaders_are_replaced_and_they_come_back(self):
        body = INIT.split("pcshader() {", 1)[1].split("\n}\n", 1)[0].replace("/opt/steamvr/resources/shaders/vulkan/", "./").replace("/usr/share/q2pcvr/", "ours/")
        known = hashlib.sha256(b"valve").hexdigest()[:16]
        valve, ours = self.folder / "distort_ps_achromatic_x.spv", self.folder / "ours" / "q2pcvr_x.spv"
        ours.parent.mkdir()

        def start(on, text=None):
            if text:
                valve.write_text(text)
            done = subprocess.run([BASH, "-c", f'L() {{ echo "$*"; }}; PCSH={on}; pcshader() {{{body}\n}}\npcshader x {known}'], cwd=self.folder, capture_output=True, text=True)
            self.assertEqual(done.stderr, "")
            return valve.read_text(), (self.folder / (valve.name + ".q2orig")).exists(), done.stdout

        self.assertIn("not in this start image", start(1, "valve")[2])
        ours.write_text("q2rgb 1")
        self.assertEqual(start("")[:2], ("valve", False))
        self.assertEqual(start(1)[:2], ("q2rgb 1", True))
        ours.write_text("q2rgb 2")
        self.assertEqual(start(1)[:2], ("q2rgb 2", True))
        self.assertEqual(start("")[:2], ("valve", False))
        start(1)
        seen = start(1, "newer")
        self.assertEqual(seen[:2], ("newer", False))
        self.assertIn("another version", seen[2])


if __name__ == "__main__":
    unittest.main()
