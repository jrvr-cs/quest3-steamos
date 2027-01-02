import argparse
import datetime
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
PLATFORM_TOOLS = pathlib.Path.home() / "Downloads" / "platform-tools-latest-windows" / "platform-tools"
QUIET = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
MAC = re.compile(r"(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}", re.I)

PROPERTIES = """
ro.product.device ro.product.model ro.build.version.incremental ro.build.version.release ro.build.version.security_patch
ro.build.type ro.boot.slot_suffix ro.boot.flash.locked ro.boot.verifiedbootstate ro.boot.hardware.revision ro.boot.bootreason
ro.board.platform ro.iad.sysfs_nodes
""".split()

SHELL = [
    ("Board", "cat /proc/device-tree/model; echo; tr '\\0' ' ' < /proc/device-tree/compatible"),
    ("Kernel", "uname -r; cat /proc/version"),
    ("Panels", "dumpsys display | grep -oE '[0-9]+ x [0-9]+, modeId [0-9]+|fps=[0-9.]+' | sort -u"),
    ("Lens sensor", "ls /sys/bus/i2c/drivers/as5510 /sys/bus/i2c/drivers/ak09973"),
    ("Loaded drivers", "cut -d' ' -f1 /proc/modules | sort | tr '\\n' ' '"),
    ("GPU firmware", "ls -lL /vendor/firmware | grep -E 'a7|gmu|gen7'"),
    ("Wi-Fi and Bluetooth firmware", "ls -lL /vendor/firmware/qca6490 /vendor/firmware/wlan /vendor/bt_firmware/image"),
    ("Sound files", "ls -lL /vendor/firmware/adsp.mdt /vendor/bin/pd-mapper /vendor/bin/audioadsprpcd /vendor/lib64/libagm.so"),
    ("Sound cards", "cat /proc/asound/cards"),
    ("Tracking files", "ls -lL /odm/bin/trackingservice /odm/lib64/libtrackingengines.so /odm/lib64/libsyncboss.so $(find /system/lib64 /system_ext/lib64 /odm/lib64 /vendor/lib64 -name libripcclient.oculus.so) /system/etc/xrs-hmdconfig.capnp.bin"),
    ("Tracking checksums", "sha256sum /odm/bin/trackingservice /odm/lib64/libtrackingengines.so /odm/lib64/libsyncboss.so $(find /system/lib64 /system_ext/lib64 /odm/lib64 /vendor/lib64 -name libripcclient.oculus.so)"),
    ("Camera libraries", "ls /odm/lib64 /vendor/lib64 | grep 'com.qti.settings'"),
    ("Calibration", "ls -l /persist/calibration /mnt/vendor/persist/calibration"),
    ("Partitions", "ls /dev/block/by-name | tr '\\n' ' '"),
    ("Memory", "grep MemTotal /proc/meminfo; df -h /data"),
    ("Battery", "dumpsys battery | grep -E 'level|status|temperature'"),
]

BOOTLOADER = """
product unlocked current-slot slot-count max-download-size battery-voltage
slot-successful:a slot-successful:b slot-unbootable:a slot-unbootable:b slot-retry-count:a slot-retry-count:b
partition-size:boot_a partition-size:boot_b partition-size:vendor_boot_a partition-size:vendor_boot_b
""".split()


class Report:
    def __init__(self, folder):
        self.folder = folder
        self.sections = []
        self.hidden = set()

    def clean(self, text):
        for word in sorted(self.hidden, key=len, reverse=True):
            text = text.replace(word, "<hidden>")
        return MAC.sub("<hidden>", text).replace("\r", "").strip()

    def add(self, title, text):
        self.sections.append((title, self.clean(text) or "(nothing)"))

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / "report.txt"
        target.write_text("\n\n".join(f"## {title}\n{text}" for title, text in self.sections) + "\n", encoding="utf-8")
        return target


def locate(program):
    if program == "adb" and os.environ.get("Q3S_ADB"):
        return os.environ["Q3S_ADB"]
    if getattr(sys, "frozen", False):
        tools = pathlib.Path(sys.executable).resolve().parent / "platform-tools"
        bundled = tools / (program + (".exe" if sys.platform == "win32" else ""))
        if bundled.is_file():
            return str(bundled)
    for folder in (HERE / "platform-tools", PLATFORM_TOOLS):
        for name in (f"{program}.exe", program):
            if (folder / name).is_file():
                return str(folder / name)
    return shutil.which(program)


def python():
    return [sys.executable, "--run"] if getattr(sys, "frozen", False) else [sys.executable]


def ask(program, *words, seconds=45):
    try:
        answer = subprocess.run([program, *words], capture_output=True, timeout=seconds, **QUIET)
    except subprocess.TimeoutExpired:
        return "(no answer in time)"
    return (answer.stdout + answer.stderr).decode("utf-8", "replace")


def attached(program, state):
    pairs = (line.split()[:2] for line in ask(program, "devices").splitlines() if len(line.split()) >= 2)
    devices = [serial for serial, found in pairs if found == state]
    expected = os.environ.get("Q3S_SELECTED_SERIAL")
    if expected and state in ("device", "fastboot") and devices and devices != [expected]:
        raise ValueError("Connect only the selected headset and check its connection again.")
    return devices


def quest_os(adb, report):
    waiting = attached(adb, "unauthorized")
    ready = attached(adb, "device")
    if waiting:
        return "The headset has not allowed USB debugging yet: put it on and accept the prompt."
    if len(ready) != 1:
        return f"{len(ready)} headsets in Quest OS, exactly one is needed."
    report.hidden.update(ready)
    shell = lambda line: ask(adb, "-s", ready[0], "shell", line)
    device = shell("getprop ro.product.device").strip()
    if device != "eureka":
        return f"This is '{device}', not a Quest 3 (eureka). Nothing else was read."
    report.add("Properties", "\n".join(f"{name} = {shell('getprop ' + name).strip()}" for name in PROPERTIES))
    for title, line in SHELL:
        report.add(title, shell(line))
    report.folder.mkdir(parents=True, exist_ok=True)
    for title, source, name in (("Kernel configuration", "/proc/config.gz", "config.gz"), ("Lens numbers", "/system/etc/xrs-hmdconfig.capnp.bin", "lenses.bin")):
        ask(adb, "-s", ready[0], "pull", source, str(report.folder / name))
        report.add(title, f"saved as {name}" if (report.folder / name).is_file() else "not readable")
    return "Quest 3 in Quest OS: read."


def bootloader(fastboot, report):
    ready = attached(fastboot, "fastboot")
    if len(ready) != 1:
        return "No headset in the bootloader, that part is left out."
    report.hidden.update(ready)
    answers = (ask(fastboot, "-s", ready[0], "getvar", name, seconds=15).splitlines() for name in BOOTLOADER)
    report.add("Bootloader", "\n".join(lines[0] if lines else "(nothing)" for lines in answers))
    return "Quest 3 in the bootloader: read."


def main():
    options = argparse.ArgumentParser(description="Reads what the Quest 3 port needs to know. Changes nothing on the headset.")
    options.add_argument("--out", type=pathlib.Path, default=HERE / "logs" / datetime.datetime.now().strftime("probe-%Y%m%d-%H%M%S"))
    report = Report(options.parse_args().out)
    report.add("PC", f"{platform.platform()}, Python {platform.python_version()}, {shutil.disk_usage(HERE).free // 10**9} GB free")
    for program, read in (("adb", quest_os), ("fastboot", bootloader)):
        found = locate(program)
        result = read(found, report) if found else f"{program} was not found."
        report.add(program, result)
        print(result)
    print("Report:", report.save())


if __name__ == "__main__":
    sys.exit(main())
