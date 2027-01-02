import pathlib
import re
import subprocess
import sys

import probe
from paths import DATA

SOURCES = [
    ("/vendor/firmware", "", re.compile(r"a740v3_(sqe\.fw|zap\.(b\d\d|mdt|mbn|elf))|gmu_gen70200\.bin")),
    ("/vendor/firmware/qca6490", "qca6490", re.compile(r"(amss|amss20|m3|regdb)\.bin|bdwlang?\.elf|eureka_pvt1\.\d_bdwlang?\.elf")),
    ("/vendor/firmware/wlan/qca_cld", "wlan/qca_cld", re.compile(r"WCNSS_qcom_cfg\.ini|[\w.-]+\.(bin|dat|ini)")),
    ("/vendor/bt_firmware/image", "qca", re.compile(r"hp(btfw|nv)21g?\.(tlv|bin)")),
]
NEEDED = {"a740v3_sqe.fw", "a740v3_zap.mdt", "gmu_gen70200.bin", "qca6490/amss20.bin", "qca6490/m3.bin", "qca6490/regdb.bin", "qca6490/eureka_pvt1.1_bdwlan.elf",
          "qca6490/eureka_pvt1.1_bdwlang.elf", "wlan/qca_cld/WCNSS_qcom_cfg.ini"}
PRIVATE = "wlan_mac.bin"


def main():
    adb = probe.locate("adb")
    if not adb:
        return "adb was not found."
    ready = probe.attached(adb, "device")
    if len(ready) != 1:
        return f"{len(ready)} headsets in Quest OS, exactly one is needed."
    shell = lambda line: probe.ask(adb, "-s", ready[0], "shell", line)
    if shell("getprop ro.product.device").strip() != "eureka":
        return "This is not a Quest 3."
    copied = set()
    for source, folder, wanted in SOURCES:
        target = DATA / "firmware" / folder
        target.mkdir(parents=True, exist_ok=True)
        for name in shell(f"ls {source}").split():
            if name == PRIVATE or not wanted.fullmatch(name):
                continue
            data = subprocess.run([adb, "-s", ready[0], "exec-out", f"cat {source}/{name}"], capture_output=True, timeout=120, **probe.QUIET).stdout
            size = shell(f"stat -L -c %s {source}/{name}").strip()
            path = str(pathlib.PurePosixPath(folder) / name)
            if str(len(data)) != size:
                if path in NEEDED:
                    return f"{path} was not copied completely ({len(data)} of {size} bytes), please try again."
                continue
            (target / name).write_bytes(data)
            copied.add(path)
    missing = NEEDED - copied
    if missing:
        return f"Not on this headset: {', '.join(sorted(missing))}\nWhat is there: {shell('ls -L /vendor/firmware/qca6490 /vendor/firmware/wlan/qca_cld')}"
    print(f"{len(copied)} files for graphics, Wi-Fi and Bluetooth copied to {DATA / 'firmware'}. They belong to Qualcomm and Meta: keep the folder to yourself.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
