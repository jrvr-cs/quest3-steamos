import json
import re
import sys

import probe
from paths import DATA
import tracking

TARGET = DATA / "sound"
LIBRARIES = ["/vendor/lib64", "/apex/com.android.vndk.v34/lib64", "/apex/com.android.runtime/lib64/bionic", "/system/lib64"]
PROGRAMS = ["/vendor/bin/pd-mapper", "/vendor/bin/audioadsprpcd libadsp_default_listener.so", "/system/bin/tinymix libagm_mixer_plugin.so", "/vendor/lib64/libagm.so libar-acdb.so libar-gsl.so libar-gpr.so"]
TREES = ["/system/bin/linker64", "/system/bin/bootstrap/linker64", "/apex/com.android.runtime/bin/linker64", "/system/build.prop", "/vendor/build.prop", "/vendor/etc/acdbdata", "/vendor/dsp/adsp",
         "/vendor/lib/rfsa/adsp/xra_render_capi.so", "/vendor/lib/rfsa/adsp/xra_capture_capi.so", "/vendor/lib/rfsa/adsp/xra_resources", "/vendor/etc/card-defs.xml", "/vendor/etc/usecaseKvManager.xml",
         "/vendor/etc/resourcemanager_anorak_max98388.xml", "/vendor/etc/mixer_paths_anorak_max98388.xml", "/vendor/etc/init/vendor.qti.audio-adsprpc-service.rc"]
FIRMWARE = re.compile(r"adsp\w*\.(mdt|mbn|elf|b\d\d|jsn)|battmgr\.jsn")
LOOK = ["cat /proc/asound/cards", "cat /proc/asound/pcm", "ls -l /dev/snd"]


def firmware(headset):
    copied = []
    for name in headset.shell("ls /vendor/firmware").split():
        if FIRMWARE.fullmatch(name):
            size = headset.shell(f"stat -L -c %s /vendor/firmware/{name}").strip()
            if size.isdigit() and headset.fetch(f"/vendor/firmware/{name}", TARGET / "firmware" / name, int(size)):
                copied.append(name)
    return copied


def main():
    adb = probe.locate("adb")
    if not adb:
        return "adb was not found."
    ready = probe.attached(adb, "device")
    if len(ready) != 1:
        return f"{len(ready)} headsets in Quest OS, exactly one is needed."
    headset = tracking.Headset(adb, ready[0], TARGET)
    if headset.shell("getprop ro.product.device").strip() != "eureka":
        return "This is not a Quest 3."
    print("Looking at the headset's files (this only reads) ...")
    headset.look()
    print(f"  {len(headset.files)} files listed. Copying what the sound needs ...")
    tracking.collect(headset, {"DENY": tracking.port()["DENY"], "LINKS": {}, "PROGRAMS": [(LIBRARIES, line) for line in PROGRAMS], "TREES": TREES, "MODELS": []})
    chips = firmware(headset)
    TARGET.mkdir(exist_ok=True)
    build = headset.shell("getprop ro.build.version.incremental").strip()
    (TARGET / "inventory.json").write_text(json.dumps({"build": build, "files": {path: headset.files[path] for path in sorted(headset.taken)}, "taken": sorted(headset.taken)}, indent=0), encoding="utf-8")
    report = [f"Quest OS build {build}", f"{len(headset.taken)} files, {headset.bytes >> 20} MB", f"audio processor: {len(chips)} files"]
    print("\n".join(report))
    report += ["", *(headset.problems or ["no problems"])]
    for line in LOOK:
        report += ["", f"== {line}", headset.shell(line).rstrip()]
    (TARGET / "report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"{len(headset.problems)} things were not found or not readable, they are in {TARGET / 'report.txt'}." if headset.problems else "Everything was found.")
    print("The files belong to Meta and Qualcomm: keep the folder to yourself.")
    return 0 if chips else "The audio processor's firmware could not be read."


if __name__ == "__main__":
    sys.exit(main())
