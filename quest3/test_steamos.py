import hashlib
import os
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import image
import steamos


class SteamosTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def disk(self, blocks=20):
        path = self.folder / "rootfs.img"
        data = bytearray(b"".join(bytes([n]) * 4096 for n in range(blocks)))
        data[65600:65608] = b"_BHRfS_M"
        path.write_bytes(data)
        return path

    def test_disk_checks(self):
        path = self.disk()
        right = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertIn("not Valve's image yet", steamos.problem(path, 81920))
        self.assertFalse((self.folder / "rootfs.img.checked").exists())
        self.assertIsNone(steamos.problem(path, 81920, right))
        self.assertTrue((self.folder / "rootfs.img.checked").exists())
        self.assertIsNone(steamos.problem(path, 81920, right))
        data = bytearray(path.read_bytes())
        data[0] = 1
        path.write_bytes(data)
        os.utime(path, ns=(1, 1))
        self.assertIn("not Valve's image yet", steamos.problem(path, 81920, right))
        self.assertIn("not finished", steamos.problem(path, 81921))
        self.assertIn("missing", steamos.problem(self.folder / "other"))
        path.write_bytes(bytes(81920))
        self.assertIn("not SteamOS", steamos.problem(path, 81920))

    def test_changes_stay_beside_the_disk(self):
        path = self.disk()
        before = path.read_bytes()
        disk = steamos.storage.Disk(path)
        self.addCleanup(disk.close)
        ours, headset = socket.socketpair()
        ask = lambda kind, offset, size, data=b"": headset.sendall(struct.pack(">IIQQI", 0x25609513, kind, 7, offset, size) + data)

        def serve():
            while steamos.serve.answer(disk, ours):
                pass
            ours.close()
        worker = threading.Thread(target=serve)
        worker.start()
        get = lambda size: steamos.serve.receive(headset, size)
        ask(0, 4096 * 3, 8192)
        self.assertEqual(struct.unpack(">IIQ", get(16)), (0x67446698, 0, 7))
        self.assertEqual(get(8192), bytes([3]) * 4096 + bytes([4]) * 4096)
        ask(1, 0, 4096, b"x" * 4096)
        self.assertEqual(struct.unpack(">IIQ", get(16))[1], 0)
        ask(0, 0, 8192)
        self.assertEqual(struct.unpack(">IIQ", get(16))[1], 0)
        self.assertEqual(get(8192), b"x" * 4096 + bytes([1]) * 4096)
        ask(3, 0, 0)
        self.assertEqual(struct.unpack(">IIQ", get(16))[1], 0)
        ask(2, 0, 0)
        worker.join(5)
        headset.close()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(sorted(entry.name for entry in self.folder.iterdir()), ["rootfs.img", "rootfs.img.changes", "rootfs.img.index"])

    def test_log(self):
        ours, headset = socket.socketpair()
        headset.sendall(b"6,1,2500000,-;quest3-status: running SERIAL99 00:03:7f:12:Ab:cd SSID \"My Net\" is up\n6,2,2600000,-;usb: other\n")
        headset.close()
        said = []
        steamos.follow(ours, self.folder / "log", "SERIAL99", said.append)
        self.assertEqual(said, ["[    2.500000] quest3-status: running <hidden> <hidden> SSID \"<hidden>\" is up"])
        self.assertIn(b"usb: other", (self.folder / "log").read_bytes())

    def test_what_is_different_in_steamos(self):
        here, root = self.folder / "here", self.folder / "new"
        units = root / "etc/systemd/system"
        for folder in (here / "etc", here / "usr/share", here / "lib/modules", units / "multi-user.target.wants", root / "usr/bin", root / "var/lib/q3s", root / "opt"):
            folder.mkdir(parents=True)
        for name in ("q3s-desktop", "q3s-kmsd", "q3s-remote", "q3s-hardware", "q3s-adb", "q3s-vr", "q3s-wear"):
            (units / "multi-user.target.wants" / f"{name}.service").touch()
        (here / "etc/quest3").touch()
        for name in ("quest3-status", "quest3-clips", "quest3-recording", "quest3-settings", "quest3-wifi", "quest3-wifi-choose", "quest3-vr", "quest3-tracking", "quest3-receive", "quest3-tracking-load", "quest3-off", "quest3-motion", "quest3-sound", "quest3-bluetooth", "quest3-power", "quest3-auto", "quest3-bt", "quest3-floor", "quest3-jumps", "quest3-record", "quest3-apps", "quest3-crash", "quest3-page", "quest3-recorder.so", "quest3-recorder-check", "quest3-stream", "quest3-video", "quest3-stream-env", "quest3-stream-watch", "quest3-stream-device", "quest3-decoder.so", "quest3-decoder-check", "quest3-sticks", "quest3-translator", "quest3-pipe", "quest3-ear"):
            (here / "etc" / name).write_text("x")
        for name in ("wlan.ko", "quest3.wifi", "quest3.tracking", "quest3.sound", "quest3.video"):
            (here / "lib/modules" / name).write_text(name)
        (root / "var/lib/q3s/cefmode").write_text("cpu\n")
        (root / "etc/systemd/zram-generator.conf").write_text("[zram0]\ncompression-algorithm = zstd\n")
        (root / "var/lib/q3s/photonms").write_text("37\n")
        (root / "var/lib/q3s/nogamelinear").touch()
        (root / "etc/bluetooth").mkdir(parents=True, exist_ok=True)
        (root / "etc/bluetooth/main.conf").write_text("[General]\n#AlwaysPairable = false\n#Name = x\n")
        (root / "var/lib/q3s/ahead").write_text("40\n")
        archive = here / "usr/share/quest3gl.tar.gz"
        script = (HERE / "steamos-root").read_text().replace("cp /etc/", f"cp {here}/etc/").replace("-f /etc/", f"-f {here}/etc/").replace("/usr/share/", f"{here}/usr/share/").replace("/run/q3s-sound ]", f"{here}/q3s-sound ]").replace("/run/q3s-mic ]", f"{here}/q3s-mic ]").replace("666 /run/", f"666 {here}/").replace(" /lib/modules/", f" {here}/lib/modules/")

        def run(content):
            (self.folder / "lib").mkdir(exist_ok=True)
            (self.folder / "lib/a.so").write_text(content)
            subprocess.run(["tar", "-czf", archive, "-C", self.folder, "lib"], check=True)
            return subprocess.run(["sh", "-ec", f"NR={root} W={units}\nlog() {{ echo $*; }}\n" + script], check=True, capture_output=True, text=True).stdout
        (self.folder / "prox").mkdir()
        script = script.replace("/run/quest3-prox", f"{self.folder}/prox")
        first = run("one")
        self.assertFalse((root / "var/lib/q3s/sleepprox").exists())
        self.assertFalse((root / "var/lib/q3s/autosleep").exists())
        self.assertIn("META /dev/shm/q2pose", (units / "q3s-autosleep.service.d/quest3.conf").read_text())
        run_disk = first[:first.index("Mesa is in")]
        self.assertTrue(run_disk.startswith("disk: ") and run_disk.count("\n") == 1, run_disk)
        self.assertIn("Mesa is in", first)
        self.assertIn("Storage=none", (root / "etc/systemd/coredump.conf.d/quest3.conf").read_text())
        self.assertIn("DefaultTimeoutStopSec=8s", (root / "etc/systemd/system.conf.d/quest3-shutdown.conf").read_text())
        self.assertIn("TimeoutStopSec=4", (units / "quest3-sound.service").read_text())
        self.assertEqual((root / "opt/q2gl/lib/a.so").read_text(), "one")
        self.assertEqual(subprocess.run(["sh", "-ec", f"NR={root} W={units}\nlog() {{ echo $*; }}\n" + script], check=True, capture_output=True, text=True).stdout.replace(run_disk, ""), "")
        (root / "opt/q3s/firmware").mkdir(parents=True, exist_ok=True)
        (self.folder / "prox/PROX_PS_CANC").write_text("12\n")
        self.assertIn("Mesa is in", run("two"))
        self.assertEqual((root / "opt/q3s/firmware/PROX_PS_CANC").read_text(), "12\n")
        self.assertTrue((root / "var/lib/q3s/sleepprox").exists())
        self.assertEqual((root / "var/lib/q3s/autosleep").read_text(), "60\n")
        (root / "var/lib/q3s/autosleep").write_text("0\n")
        run("two")
        self.assertEqual((root / "var/lib/q3s/autosleep").read_text(), "0\n")
        self.assertEqual((root / "opt/q2gl/lib/a.so").read_text(), "two")
        self.assertEqual({path.name for path in (units / "multi-user.target.wants").iterdir()}, {"q3s-autosleep.service", "q3s-desktop.service", "q3s-kmsd.service", "q3s-remote.service", "q3s-vr.service", "q3s-vraffinity.service", "q3s-wear.service", "quest3-wifi.service", "quest3-tracking.service", "quest3-sound.service", "quest3-bluetooth.service", "quest3-power.service", "quest3-auto.service", "quest3-page.service", "quest3-page-ask.path", "quest3-record.service"})
        self.assertEqual({path.name for path in (root / "opt/quest3/modules").iterdir()}, {"wlan.ko", "quest3.wifi", "quest3.tracking", "quest3.sound", "quest3.video"})
        self.assertTrue(all((root / name).is_file() for name in ("usr/bin/record", "opt/quest3/quest3-clips", "opt/quest3/quest3-recording", "opt/quest3/stream-watch", "opt/quest3/recorder.so", "opt/quest3/recorder-check", "usr/bin/stream", "opt/quest3/video", "opt/quest3/stream-env", "opt/quest3/stream-bin/vrdevice_path", "opt/quest3/decoder.so", "opt/quest3/decoder-check")))
        self.assertEqual((root / "var/lib/q3s/cefmode").read_text(), "cpu\n")
        self.assertEqual((root / "var/lib/q3s/vrasync").read_text(), "1\n")
        self.assertEqual([(root / "var/lib/q3s" / name).read_text() for name in ("photonms", "predict", "meta_eye_offset")], ["25\n", "100\n", "0 0 0\n"])
        self.assertFalse((root / "var/lib/q3s/ahead").exists())
        self.assertEqual((root / "etc/bluetooth/main.conf").read_text(), "[General]\nAlwaysPairable = true\n#Name = x\n")
        self.assertIn("seat-monitoring = disabled", (root / "etc/wireplumber/wireplumber.conf.d/50-quest3-bluetooth.conf").read_text())
        self.assertIn("--use-angle=vulkan", (root / "var/lib/q3s/cefflags.ok9").read_text())
        self.assertEqual(str((units / "etc.mount").readlink()), "/dev/null")
        self.assertEqual(str((units / "man-db.timer").readlink()), "/dev/null")
        self.assertEqual((root / "etc/systemd/zram-generator.conf").read_text(), "[zram0]\ncompression-algorithm = zstd\n")
        self.assertEqual((root / "var/lib/q3s/gamescale").read_text(), "100\n")
        self.assertFalse((root / "var/lib/q3s/nogamelinear").exists())
        self.assertIn("mount -t tmpfs -o size=96m,mode=755 tmpfs /var/log/q3s", (units / "q3s-klog.service.d/quest3.conf").read_text())
        self.assertIn("MemoryMin=320M", (units / "system.slice.d/quest3.conf").read_text())
        self.assertTrue((root / "etc/q3s-nosteam").exists() and (root / "etc/quest3").exists())
        self.assertTrue(os.access(root / "usr/bin/q3sblit", os.X_OK))

    def test_start_from_the_headset(self):
        root = self.folder
        for name, label in (("sda11", "userdata"), ("sde9", "boot_a"), ("sde30", "boot_b"), ("sda", "")):
            (root / "sys" / name).mkdir(parents=True)
            (root / "sys" / name / "uevent").write_text(f"DEVNAME={name}\n" + (f"PARTNAME={label}\n" if label else ""))
        for folder in ("dev", "run", "storage", "tools"):
            (root / folder).mkdir()
        (root / "storage/order").write_text("phy.ko\nufs.ko\n")
        (root / "bootconfig").write_text('androidboot.hardware = "eureka"\nandroidboot.slot_suffix = "_a"\n')
        script = (HERE / "steamos-own").read_text()
        for old, new in (("/sys/class/block", f"{root}/sys"), ("/dev/$", f"{root}/dev/$"), ("/run/", f"{root}/run/"), ("/lib/storage", f"{root}/storage"), ("/proc/bootconfig", f"{root}/bootconfig")):
            script = script.replace(old, new)

        def start(only="echo sda11", more=""):
            tools = "insmod() { echo insmod ${1##*/}; }; sleep() { :; }; tell() { :; }; say() { echo \"$*\"; }; kill() { echo kill; }; q3nbd() { echo q3nbd $*; }; q3put() { [ \"$*\" = 'only userdata' ] && { " + only + "; }; }\n"
            return subprocess.run(["sh", "-c", tools + more + script + "own_disk && echo disk $disk"], capture_output=True, text=True).stdout
        (root / "dev/sda11").write_bytes(bytes(65600) + b"_BHRfS_M")
        (root / "dev/sde9").write_bytes(b"ANDROID!" + bytes(8192))
        said = start()
        self.assertIn("insmod phy.ko\ninsmod ufs.ko\n", said)
        self.assertTrue(said.endswith(f"kill\npersist did not open: not there\nthe wear sensor's numbers: \nSteamOS starts from the headset's storage, sda11, for good: no\nq3nbd log usb0 10810\ndisk {root}/dev/sda11\n"), said)
        self.assertEqual((root / "run/systemd/reboot-param").read_text(), "bootloader")
        (root / "sys/sda2").mkdir()
        (root / "sys/sda2/uevent").write_text("DEVNAME=sda2\nPARTNAME=persist\n")
        folder = "/tmp/persist/calibration/prox/min_ipd"
        files = {"CAL_VERSION_20mm": "3", "CAL_VERSION_30mm": "4", "CANC": "9", "POFFSETL": "111", "POFFSETH": "0", "THDH_20mm": "600", "THDH_30mm": "300", "THDL_20mm": "400", "THDL_30mm": "200"}

        def persist(**changed):
            shutil.rmtree(root / "run/quest3-prox", ignore_errors=True)
            written = "".join(f"printf '{value}' > {folder}/PROX_PS_{name}; " for name, value in {**files, **changed}.items())
            return f"mount() {{ echo \"mount $*\" >&2; mkdir -p {folder}; {written}echo x > /tmp/persist/keys; }}; umount() {{ rm -rf /tmp/persist; }}\n"
        self.assertIn("numbers: PROX_PS_CAL_VERSION PROX_PS_CANC PROX_PS_THDH PROX_PS_THDL\n", start(more=persist()))
        self.assertEqual({path.name: path.read_text() for path in (root / "run/quest3-prox").iterdir()}, {"PROX_PS_CAL_VERSION": "3", "PROX_PS_CANC": "111", "PROX_PS_THDL": "300", "PROX_PS_THDH": "600"})
        self.assertIn("numbers: \n", start(more=persist(POFFSETL="")))
        self.assertIn("numbers: \n", start(more=persist(THDH_30mm="1" * 16)))
        self.assertIn("persist did not open", start(more="mount() { false; }\n"))
        shutil.rmtree(root / "sys/sda2")
        (root / "run/systemd/reboot-param").unlink()
        (root / "dev/sde9").write_bytes(b"ANDROID!" + bytes(50) + b"q3s_storage=run" + bytes(8192))
        self.assertIn("for good: yes", start())
        self.assertFalse((root / "run/systemd/reboot-param").exists())
        self.assertNotIn("disk /", start("false"))
        (root / "dev/sda11").write_bytes(bytes(70000))
        self.assertNotIn("disk /", start())

    def test_switching_off(self):
        tools = self.folder / "tools"
        tools.mkdir()
        (tools / "sudo").write_text(
            '#!/bin/sh\nshift\necho "$*" >> ' + f"{self.folder}/asked\n"
            '[ "$FAIL_FIRST" != 1 ] || case "$*" in "systemctl reboot"*|"systemctl poweroff"*) exit 1 ;; esac\n'
            'case "$1" in sh) shift; exec /bin/sh "$@" ;; esac\n'
        )
        (tools / "sync").write_text("#!/bin/sh\n")
        for tool in tools.iterdir():
            tool.chmod(0o755)
        for line, kept, words, wanted in (("quest3", None, [], "systemctl reboot"), ("quest3", None, ["menu"], "systemctl reboot"), ("q3s_storage=run", "yes", [], "systemctl poweroff"), ("q3s_storage=run", "no", [], "systemctl reboot --reboot-argument=bootloader"),
                                          ("q3s_storage=run", "yes", ["menu"], "systemctl reboot --reboot-argument=bootloader"), ("q3s_storage=run", None, [], "systemctl reboot --reboot-argument=bootloader")):
            (self.folder / "asked").unlink(missing_ok=True)
            (self.folder / "cmdline").write_text(line)
            (self.folder / "kept").unlink(missing_ok=True)
            if kept:
                (self.folder / "kept").write_text(kept + "\n")
            script = (HERE / "steamos-off").read_text().replace("/proc/cmdline", f"{self.folder}/cmdline").replace("/run/quest3-kept", f"{self.folder}/kept").replace("/run/systemd", f"{self.folder}/systemd").replace("/usr/bin/q3svr stop", ":")
            subprocess.run(["bash", "-c", script, "off", *words], env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}, capture_output=True, check=True)
            self.assertEqual((self.folder / "asked").read_text().splitlines()[-1], wanted, (line, kept, words))
        for kept, words, target in (("yes", [], "poweroff.target"), ("yes", ["menu"], "reboot.target")):
            (self.folder / "asked").unlink(missing_ok=True)
            shutil.rmtree(self.folder / "systemd", ignore_errors=True)
            (self.folder / "cmdline").write_text("q3s_storage=run")
            (self.folder / "kept").write_text(kept + "\n")
            script = (HERE / "steamos-off").read_text().replace("/proc/cmdline", f"{self.folder}/cmdline").replace("/run/quest3-kept", f"{self.folder}/kept").replace("/run/systemd", f"{self.folder}/systemd").replace("/usr/bin/q3svr stop", ":")
            subprocess.run(["bash", "-c", script, "off", *words], env={**os.environ, "FAIL_FIRST": "1", "PATH": f"{tools}:{os.environ['PATH']}"}, capture_output=True, check=True)
            self.assertEqual((self.folder / "asked").read_text().splitlines()[-1], f"systemctl --no-block --job-mode=replace-irreversibly start {target}")
            if words == ["menu"]:
                self.assertEqual((self.folder / "systemd/reboot-param").read_text(), "bootloader")

    def test_steamvr_starts_by_itself(self):
        tools = self.folder / "tools"
        tools.mkdir()
        (tools / "sleep").write_text("#!/bin/sh\nexit 0\n")
        (tools / "vr").write_text(f"#!/bin/sh\necho $* >> {self.folder}/asked\necho going\n")
        for tool in tools.iterdir():
            tool.chmod(0o755)
        (self.folder / "glenv").touch()
        (self.folder / "steam/steamrtarm64").mkdir(parents=True)
        (self.folder / "steam/linuxarm64").mkdir(parents=True)
        (self.folder / "steam/steamrtarm64/steam").write_text("#!/bin/sh\n")
        (self.folder / "steam/steamrtarm64/steam").chmod(0o755)
        (self.folder / "steam/linuxarm64/steamclient.so").write_bytes(b"so")
        script = (HERE / "steamos-auto").read_text()
        for old, new in {"/dev/kmsg": "said", "/proc/cmdline": "cmdline", "/var/lib/quest3/noauto": "noauto", "/var/lib/quest3/nosteam": "nosteam", "/home/steamos/.local/share/Steam": "steam", "/tmp/q3sglenv.done": "glenv", "/tmp/q3svr/state": "state", "/usr/bin/vr": "tools/vr"}.items():
            self.assertIn(old, script)
            script = script.replace(old, f"{self.folder}/{new}")
        script = script.replace("> " + f"{self.folder}/said", ">> " + f"{self.folder}/said")

        def run(line, state="stopped", off=False):
            (self.folder / "cmdline").write_text(line)
            (self.folder / "state").write_text(state)
            (self.folder / "asked").unlink(missing_ok=True)
            (self.folder / "noauto").unlink(missing_ok=True)
            if off:
                (self.folder / "noauto").touch()
            subprocess.run(["bash", "-c", script], env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}, check=True, timeout=60)
            return (self.folder / "asked").read_text() if (self.folder / "asked").exists() else ""
        self.assertEqual(run("q3s_rootdev=userdata q3s_storage=run"), "start\n")
        self.assertIn("starting SteamVR", (self.folder / "said").read_text())
        self.assertEqual(run("q3s_rootdev=nbd0"), "")
        self.assertEqual(run("q3s_storage=run", state="running"), "")
        self.assertEqual(run("q3s_storage=run", off=True), "")

    def test_offline_wifi_starts_steam(self):
        tools = self.folder / "tools"
        for sub in ("tools", "own", "mods", "fw", "wlan0"):
            (self.folder / sub).mkdir(parents=True)
        (self.folder / "mods/quest3.wifi").write_text("")
        (self.folder / "glenv").touch()
        (self.folder / "own/caches.1").touch()
        (tools / "sleep").write_text("#!/bin/sh\nexit 0\n")
        (tools / "rfkill").write_text("#!/bin/sh\nexit 0\n")
        (tools / "pgrep").write_text("#!/bin/sh\nexit 1\n")
        (tools / "timeout").write_text("#!/bin/sh\nexit 0\n")
        (tools / "nmcli").write_text('#!/bin/sh\ncase "$*" in *"connection show"*) [ "$SAVED" = 1 ] && echo 802-11-wireless ;; *"device wifi list"*) echo Net1 ;; *"device") echo wlan0:disconnected ;; esac\n')
        (tools / "systemd-run").write_text(f'#!/bin/sh\necho "$*" > {self.folder}/started\n')
        for tool in tools.iterdir():
            tool.chmod(0o755)
        script = (HERE / "steamos-wifi").read_text()
        for old, new in {"/dev/kmsg": "said", "/var/lib/quest3": "own", "/opt/quest3/modules": "mods", "/opt/q3s/firmware/wlan/qca_cld/": "fw/", "/sys/class/net/wlan0": "wlan0", "/tmp/q3sglenv.done": "glenv"}.items():
            script = script.replace(old, f"{self.folder}/{new}")
        script = script.replace("> " + f"{self.folder}/said", ">> " + f"{self.folder}/said")
        for saved in ("0", "1"):
            (self.folder / "started").unlink(missing_ok=True)
            subprocess.run(["bash", "-c", script], env={**os.environ, "SAVED": saved, "PATH": f"{tools}:{os.environ['PATH']}"}, check=True, timeout=30)
            self.assertIn("/usr/bin/q3ssteam start", (self.folder / "started").read_text())
        self.assertIn("starting Steam offline", (self.folder / "said").read_text())

    def test_nothing_writes_to_the_headset(self):
        for name in ("init", "steamos-start", "steamos-root", "steamos-status", "steamos-wifi", "steamos-wifi-choose", "steamos-vr", "steamos-tracking", "steamos-receive", "steamos-tracking-load", "steamos-off", "steamos-motion", "steamos-sound", "steamos-bluetooth", "steamos-power", "steamos-auto", "steamos-bt", "steamos-floor", "steamos-jumps", "steamos-record", "steamos-apps", "steamos-crash", "steamos-page", "steamos-stream", "steamos-video", "stream-env", "stream-device", "steamos-sticks", "steamos-translator", "steamos-pipe", "steamos-ear", "steamos-settings"):
            text = (HERE / name).read_text()
            self.assertFalse(re.search(r"mkfs|\bdd\b.*\bof=|by-name|/dev/sd|userdata|/dev/block", text), name)
        start = (HERE / "steamos-start").read_text()
        self.assertEqual(set(re.findall(r"/dev/(?!null)\w+", start)), {"/dev/nbd0"})

    def test_choosing_a_network(self):
        tools = self.folder / "tools"
        tools.mkdir()
        (tools / "nmcli").write_text("#!/bin/bash\ncase \"$*\" in\n  *rescan) ;;\n  '-g SSID,SIGNAL device wifi list') printf 'Home: 5G\\n' | sed 's/:/\\\\:/; s/$/:80/'; echo Home2:70; echo :60; echo Home2:50; echo 'My Net:40' ;;\n  *) printf '<%s>' \"$@\" ;;\nesac\n")
        (tools / "sleep").write_text("#!/bin/sh\n")
        for tool in tools.iterdir():
            tool.chmod(0o755)
        script = (HERE / "steamos-wifi-choose").read_text().replace("/sys/class/net/wlan0", str(tools))
        choose = lambda answer: subprocess.run(["bash", "-c", script], input=answer, capture_output=True, text=True, env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        said = choose("1\n")
        self.assertIn("  1  Home: 5G\n  2  Home2\n  3  My Net\n", said.stdout)
        self.assertIn("<--ask><device><wifi><connect><Home: 5G>", said.stdout)
        self.assertIn("<connect><My Net>", choose("3\n").stdout)
        for wrong in ("0", "4", "x", ""):
            self.assertEqual(choose(wrong + "\n").returncode, 1)


if __name__ == "__main__":
    unittest.main()
