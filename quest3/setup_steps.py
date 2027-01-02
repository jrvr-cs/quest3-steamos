import contextlib
import hashlib
import json
import os
import pathlib
import shutil
import stat
import sys
import threading
import time
import zipfile

import backup
import boot
import firmware
import image
import install
import probe
from paths import DATA, part
import sound
import steamos
import tracking
import valve

HERE = pathlib.Path(__file__).resolve().parent
BUILD = "53145330037100520"
PARTS = DATA / "parts"
PARTS_3S = DATA.parent / "quest3s" / "parts"
FILES_3S = "Image-Quest3S", "q3smodules-Quest3S.tar.gz"
PINS = HERE / "parts.json"
TOOLS = {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")
TOOLS_ADDRESS = f"https://dl.google.com/android/repository/platform-tools-latest-{TOOLS}.zip"
LEAST_BATTERY = 40
ROOTED = set()
GIGABYTE = 1 << 30


class Problem(Exception):
    pass


class Phone:
    def __init__(self):
        self.stop = threading.Event()

    def say(self, text):
        print(text)

    def progress(self, done, total):
        pass

    def confirm(self, text):
        return False

    def spell(self, text, word):
        return False

    def running(self, link):
        pass


def headset(devices=("eureka",)):
    adb = probe.locate("adb")
    if not adb:
        return None, "The Android tools are not there yet."
    if probe.attached(adb, "unauthorized"):
        return None, "Put the headset on and allow USB debugging."
    ready = probe.attached(adb, "device")
    if not ready:
        return None, "No headset found. Connect it with the USB cable, switch it on, and allow USB debugging."
    if len(ready) > 1:
        return None, "More than one device is connected. Leave only the Quest 3."
    ask = lambda line: probe.ask(adb, "-s", ready[0], "shell", line).strip()
    device = ask("getprop ro.product.device")
    if device not in devices:
        return None, "This is not a Quest 3."
    return {"adb": adb, "serial": ready[0], "ask": ask, "device": device}, ""


def rooted(found):
    serial = found.get("serial")
    if serial not in ROOTED:
        if not found["ask"]("su -c id").startswith("uid=0"):
            return False
        ROOTED.add(serial)
    return True


def check(found):
    ask = found["ask"]
    build, locked = ask("getprop ro.build.version.incremental"), ask("getprop ro.boot.flash.locked")
    level = next((int(line.split(":")[1]) for line in ask("dumpsys battery").splitlines() if line.strip().startswith("level:")), 0)
    problems = []
    if locked != "0":
        problems.append("The bootloader is locked. SteamOS can only start on a headset with an unlocked bootloader.")
    if not rooted(found):
        problems.append("The headset has no root access. Root it first. If it is rooted, put it on and allow root for the shell.")
    # the build matters for head tracking, not for a Quest 3S's backup
    if build != BUILD and found.get("device") != "panther":
        problems.append(f"Quest OS is build {build}. Only {BUILD} is known to work, because the head tracking uses values of that build.")
    if level < LEAST_BATTERY:
        problems.append(f"The battery is at {level} %. Charge it to {LEAST_BATTERY} % first: SteamOS uses more than the USB cable gives.")
    return problems, build, level


def same(path, checksum):
    found = hashlib.sha256()
    with open(path, "rb") as file:
        while piece := file.read(1 << 20):
            found.update(piece)
    return found.hexdigest() == checksum


def pins():
    return json.loads(PINS.read_text(encoding="utf-8")) if PINS.is_file() else {"address": "", "files": {}}


def have_parts():
    wanted = pins()["files"] or dict.fromkeys(("Image-Quest3", "modules-Quest3.tar.gz", "q2gl-Quest3.tar.gz"))
    known = PARTS / "checked.json"
    before = json.loads(known.read_text()) if known.is_file() else {}
    state = {}
    for name, checksum in wanted.items():
        path = part(PARTS, name)
        if not path.is_file():
            return False
        state[name] = [checksum, path.stat().st_size, path.stat().st_mtime_ns]
        if checksum and before.get(name) != state[name] and not same(path, checksum):
            return False
    if state != before:
        known.write_text(json.dumps(state))
    return True


def copied(folder, needed):
    inventory = folder / "inventory.json"
    return inventory.is_file() and (folder / "firmware" / needed).is_file() and json.loads(inventory.read_text(encoding="utf-8"))["build"] == BUILD


def newest(paths):
    return max((path.stat().st_mtime for path in paths if path.is_file()), default=0)


def image_is_fresh(made=steamos.IMAGE):
    if not made.is_file():
        return False
    root = HERE.parent
    sources = [*HERE.glob("*"), *(HERE / "base").glob("*"), *(HERE / "prebuilt").rglob("*"), *PARTS.glob("*"), *(DATA / "firmware").rglob("*"), *(root / "quest3s").glob("*"), *(root / "tools" / "q2apps").glob("*"), root / "image" / "src" / "init" / "init"]
    skip = {steamos.IMAGE.name, backup.IMAGE.name, backup.IMAGE_3S.name, install.IMAGE.name, install.OWN.name, "ram-test.img", "checked.json"}
    return made.stat().st_mtime > newest(path for path in sources if path.name not in skip)


def small_image_is_fresh(made=backup.IMAGE):
    sources = [HERE / "init", HERE / "image.py", HERE / "prebuilt" / "q3keep", HERE / "prebuilt" / "q3put", HERE / "prebuilt" / "picture", *(HERE / "prebuilt" / "kernel" / "storage").glob("*.ko"), part(PARTS, "Image-Quest3"), part(PARTS, "modules-Quest3.tar.gz")]
    return made.is_file() and made.stat().st_mtime > newest(sources)


def image_3s_is_fresh():
    made = backup.IMAGE_3S
    sources = [HERE / "init", HERE / "image.py", HERE / "prebuilt" / "q3keep", HERE / "prebuilt" / "picture", *(part(PARTS_3S, name) for name in FILES_3S)]
    return made.is_file() and made.stat().st_mtime > newest(sources)


def result(code):
    if code:
        raise Problem(str(code))


def get_tools(phone):
    packed = DATA / "platform-tools.zip"
    valve.save(TOOLS_ADDRESS, packed, phone.progress, stop=phone.stop)
    with zipfile.ZipFile(packed) as archive:
        for item in archive.infolist():
            if not item.filename.startswith("platform-tools/") or ".." in item.filename:
                raise Problem("The Android tools have files that do not belong there.")
        archive.extractall(DATA)
    packed.unlink()
    for name in ("adb", "fastboot"):
        if (DATA / "platform-tools" / name).is_file():
            os.chmod(DATA / "platform-tools" / name, stat.S_IRWXU)


def get_parts(phone):
    known = pins()
    if not known["address"]:
        raise Problem(f"The kernel and the graphics driver are not in {PARTS}, and no release is known to this version.")
    for name, checksum in known["files"].items():
        if not part(PARTS, name).is_file() or not same(part(PARTS, name), checksum):
            phone.say(f"Downloading {name} ...")
            valve.save(f"{known['address']}/{name}", PARTS / name, phone.progress, checksum, phone.stop)


def get_disk(phone):
    if shutil.disk_usage(DATA).free < steamos.SIZE + steamos.ROOM + 2 * GIGABYTE:
        raise Problem(f"This drive needs {(steamos.SIZE + steamos.ROOM) // GIGABYTE + 2} GB of free space for SteamOS. {shutil.disk_usage(DATA).free // GIGABYTE} GB are free.")
    phone.say("Downloading SteamOS from Valve's server. It goes on where it stopped when you interrupt it.")
    valve.disk(steamos.DISK, phone.progress, phone.stop)
    wrong = steamos.problem(steamos.DISK)
    if wrong:
        steamos.DISK.unlink()
        raise Problem(wrong)


def get_files(phone):
    found, wrong = headset()
    if not found:
        raise Problem(wrong)
    problems, _, _ = check(found)
    if problems:
        raise Problem("\n".join(problems))
    for name, wanted, copy in (("graphics, Wi-Fi and Bluetooth", not (DATA / "firmware" / "qca6490" / "amss20.bin").is_file() or not (DATA / "firmware" / "qca" / "hpnv21.bin").is_file(), firmware.main),
                               ("head tracking", not copied(tracking.TARGET, "cdsp.mdt"), tracking.main), ("sound", not copied(sound.TARGET, "adsp.mdt"), sound.main)):
        if phone.stop.is_set():
            raise valve.Stopped
        if wanted:
            phone.say(f"Copying the files for {name} from your headset. This only reads.")
            result(copy())


def have_files():
    return (DATA / "firmware" / "qca6490" / "amss20.bin").is_file() and (DATA / "firmware" / "qca" / "hpnv21.bin").is_file() and copied(tracking.TARGET, "cdsp.mdt") and copied(sound.TARGET, "adsp.mdt")


def make_image(phone):
    phone.say("Building the start image ...")
    result(image.main(["--steamos"]))


STEPS = [
    ("Android tools", "Google's adb and fastboot", lambda: bool(probe.locate("adb") and probe.locate("fastboot")), get_tools),
    ("Kernel and graphics driver", "Made for the Quest 3, about 85 MB", have_parts, get_parts),
    ("SteamOS", "From Valve, about 5 GB to download, 10 GB on this PC", lambda: steamos.DISK.is_file() and steamos.DISK.stat().st_size == steamos.SIZE, get_disk),
    ("Files from your headset", "Drivers' firmware, head tracking and sound. This only reads", have_files, get_files),
    ("Start image", "Put together on this PC", image_is_fresh, make_image),
]


def missing():
    return [step for step in STEPS if not step[2]()]


def into_bootloader(phone, seconds=60, device="eureka"):
    if phone.stop.is_set():
        raise valve.Stopped
    program = probe.locate("fastboot")
    if len(probe.attached(program, "fastboot")) == 1:
        return
    if device == "eureka" and stage() in ("half", "copied", "kept"):
        phone.say("Bring the headset to its boot menu: type  off menu  in SteamOS's terminal, or switch it off and hold Volume Down and Power. Waiting for it ...")
        return wait_for_bootloader(phone, 600)
    found, wrong = headset((device,))
    if not found:
        raise Problem(wrong)
    problems, _, _ = check(found)
    if problems:
        raise Problem("\n".join(problems))
    if phone.stop.is_set():
        raise valve.Stopped
    phone.say("Restarting the headset into its bootloader ...")
    probe.ask(found["adb"], "-s", found["serial"], "reboot", "bootloader")
    wait_for_bootloader(phone, seconds)


def wait_for_bootloader(phone, seconds):
    program = probe.locate("fastboot")
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if phone.stop.is_set():
            raise valve.Stopped
        if len(probe.attached(program, "fastboot")) == 1:
            return
        time.sleep(1)
    raise Problem("The headset does not show up in its bootloader. On Windows it may need Google's USB driver: Windows Update, optional updates, \"Android Bootloader Interface\". "
                  "Hold Power for 10 seconds to get back to Quest OS.")


def start(phone):
    if not phone.confirm("The headset restarts into its bootloader, and SteamOS is loaded into its memory (fastboot boot).\n\n"
                         "Nothing is written to the headset. A restart brings Quest OS back.\n\n"
                         + ("" if stage() else "If you already put SteamOS on this headset with another copy of this program, stop here and use that copy.\n\n") +
                         "Start SteamOS now?"):
        raise valve.Stopped
    into_bootloader(phone)
    try:
        result(steamos.main(lambda text: phone.say(text) or not phone.stop.is_set(), phone.running, phone.stop.is_set))
    except SystemExit as error:
        raise Problem(str(error)) from None


def used_by_apps(found):
    line = found["ask"]("df -k /storage/emulated/0/Android/data 2>/dev/null | tail -n 1").split()
    return int(line[2]) << 10 if len(line) > 3 and line[2].isdigit() else 0


def back_up(phone, *, destination=None):
    found, wrong = headset(("eureka", "panther"))
    device = found.get("device", "eureka") if found else "eureka"
    quest3s = device == "panther"
    if quest3s:
        if not all(part(PARTS_3S, name).is_file() for name in FILES_3S):
            raise Problem(f"The Quest 3S's backup needs {' and '.join(FILES_3S)} in {PARTS_3S}.")
    elif not have_parts():
        raise Problem("Press Prepare first: the backup needs the kernel.")
    if not found:
        raise Problem(wrong)
    problems, build, _ = check(found)
    if problems:
        raise Problem("\n".join(problems))
    drive = destination or backup.FOLDER
    while not drive.exists() and drive.parent != drive:
        drive = drive.parent
    if not drive.is_dir():
        raise Problem("Choose a directory for backups.")
    used, free = used_by_apps(found), shutil.disk_usage(drive).free
    least = 16 * GIGABYTE + used
    if free < least:
        raise Problem(f"The backup needs about {least // GIGABYTE} GB on this drive. {free // GIGABYTE} GB are free.")
    if not quest3s and stage() in ("half", "copied", "kept"):
        raise Problem("SteamOS is on the headset now, so there is no Quest OS to back up. Your older backup stays as it is.")
    if not phone.confirm("This copies everything on the headset's storage to this PC: Quest OS, your apps and your data.\n\n"
                         "It only reads. Every partition is locked against writing first.\n\n"
                         + ("THIS HAS NOT BEEN TRIED ON A REAL QUEST 3S. If the headset stays dark, hold Power for 10 seconds. "
                            "This program cannot yet write a Quest 3S's backup back.\n\n" if quest3s else "") +
                                                  f"Apps and data use about {max(1, round(used / GIGABYTE))} GB. It takes 15 to 60 minutes, and the headset restarts into Quest OS at the end.\n\n"
                         "Anyone who has the backup's folder has your headset's data, so keep it to yourself.\n\nStart the backup now?"):
        raise valve.Stopped
    if not (image_3s_is_fresh() if quest3s else small_image_is_fresh()):
        phone.say("Building the backup image ...")
        result(image.main(["--backup", "--quest3s"] if quest3s else ["--backup"]))
    into_bootloader(phone, device=device)
    try:
        folder, about = backup.take(phone.say, phone.progress, phone.stop.is_set, lambda text: phone.say(text) or not phone.stop.is_set(), device=device, destination=destination)
    except backup.Stopped:
        raise valve.Stopped from None
    except (SystemExit, backup.Broken, backup.Lost) as error:
        raise Problem(str(error)) from None
    if not about["apps"]:
        raise Problem("Quest OS itself is saved, but your apps and data are not: this drive is too full.")


def stage():
    return install.state().get("stage")


def ask_first(phone, work, *values):
    try:
        return work(phone.say, phone.progress, phone.stop.is_set, lambda text: phone.say(text) or True, *values)
    except backup.Stopped:
        raise valve.Stopped from None
    except (SystemExit, backup.Broken, backup.Lost) as error:
        raise Problem(str(error)) from None


def writing_image(phone):
    if not small_image_is_fresh(install.IMAGE):
        phone.say("Building the image that writes ...")
        result(image.main(["--install"]))


def own_image(phone):
    if not image_is_fresh(install.OWN):
        phone.say("Building the start image for the headset ...")
        result(image.main(["--steamos", "--own"]))


def put_on_headset(phone):
    if missing():
        raise Problem("Press Prepare first.")
    found = backup.ready()
    if not found:
        raise Problem("Press Back up Quest OS first. Without a whole backup nothing is written.")
    folder, about = found[-1]
    if not phone.confirm("This puts SteamOS into the headset, with your games and settings from this PC.\n\n"
                         "IT ERASES QUEST OS'S APPS AND DATA ON THE HEADSET. Quest OS itself stays.\n\n"
                         f"Your backup is from {about['made'][:16]}. What you changed in Quest OS after that will be gone for good.\n\n"
                         "\"Back to Quest OS\" brings back what is in the backup, as long as the folder quest3\\backups is on this PC. A copy of that folder on another drive is a good idea.\n\n"
                         "The start partition is not changed yet: first you try SteamOS from the headset's storage.\n\nGo on?"):
        raise valve.Stopped
    if not phone.spell("To erase Quest OS's apps and data on the headset and put SteamOS there, type ERASE", "ERASE"):
        raise valve.Stopped
    writing_image(phone)
    own_image(phone)
    into_bootloader(phone)
    ask_first(phone, install.copy_steamos)
    phone.say("SteamOS is on the headset. Now it starts from there.")
    wait_for_bootloader(phone, 120)
    try_it(phone)


def try_it(phone):
    own_image(phone)
    into_bootloader(phone)
    try:
        serial = boot.start(install.OWN, lambda text: phone.say(text) or True)
    except SystemExit as error:
        raise Problem(str(error)) from None
    folder = DATA / "logs" / time.strftime("steamos-own-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)

    class Watch:
        ended, alone = False, True

        def shutdown(self, _):
            self.ended = True
    watch = Watch()
    phone.running(watch)
    phone.say(f"SteamOS runs from the headset. You may pull the cable once the desktop is there. Log while it is in: {folder}")
    phone.say("When it works, press Make it permanent. Until then do not start Quest OS: it would offer to erase everything.")
    with contextlib.suppress(OSError, ValueError):
        archive, version = tracking.archive()
        if archive:
            threading.Thread(target=lambda: steamos.send(steamos.serve.find(steamos.TRACKING_PORT), archive, version), daemon=True).start()
    threading.Thread(target=steamos.keep_log, args=(watch, folder / "kernel.log", serial), daemon=True).start()
    phone.stop.wait(8)
    while not watch.ended and not phone.stop.is_set():
        if probe.attached(probe.locate("fastboot"), "fastboot"):
            phone.say("The headset is in its boot menu.")
            break
        time.sleep(2)
    watch.ended = True


def permanent(phone):
    if stage() not in ("copied", "kept"):
        raise Problem("SteamOS is not on the headset yet.")
    again = stage() == "kept"
    if not phone.confirm(("This writes SteamOS's newest start image to the headset.\n\n" if again else
                          "From now on the headset starts SteamOS by itself, without this PC.\n\nDo this only after SteamOS has started from the headset and worked.\n\n")
                         + "It writes one partition, the active start partition, and compares it. If that fails, the old one goes back.\n\n"
                         "\"Back to Quest OS\" still works afterwards, even if SteamOS does not start.\n\nGo on?"):
        raise valve.Stopped
    writing_image(phone)
    own_image(phone)
    into_bootloader(phone)
    ask_first(phone, install.make_permanent)
    phone.say("Done. The headset starts SteamOS by itself now. In SteamOS,  off  switches it off and  off menu  brings its boot menu.")


def back_to_quest(phone):
    found = backup.ready()
    if not found:
        raise Problem("There is no whole backup on this PC.")
    name = install.state().get("backup")
    about = next((about for folder, about in found if folder.name == name), found[-1][1])
    if not phone.confirm(f"This brings Quest OS back as it was on {about['made'][:16]}, with its apps and data.\n\n"
                         "IT ERASES STEAMOS ON THE HEADSET, with the games and settings there. SteamOS's disk on this PC stays.\n\n"
                         "It takes 10 to 30 minutes. Keep the cable in.\n\nGo on?"):
        raise valve.Stopped
    if not phone.spell("To erase SteamOS on the headset and bring Quest OS back, type QUEST", "QUEST"):
        raise valve.Stopped
    writing_image(phone)
    into_bootloader(phone)
    ask_first(phone, install.go_back)
    phone.say("Quest OS is back. Its first start may take a few minutes.")


def where_it_is():
    return {"half": "The installation is not finished: press Put SteamOS on the headset or Back to Quest OS.", "copied": "SteamOS is on the headset, to be tried. Quest OS must not start now.",
            "kept": "SteamOS is on the headset and starts by itself."}.get(stage(), "")


def last_backup():
    found = backup.ready(device=None)
    if not found:
        return "No backup of Quest OS yet."
    folder, about = found[-1]
    return f"Backup of Quest OS{' (Quest 3S)' if about.get('device') == 'panther' else ''}: {about['made'][:16]}, {sum(entry['bytes'] for entry in about['partitions']) / GIGABYTE:.0f} GB, checked."


def run(phone, step):
    class Out:
        encoding = "utf-8"

        def write(self, text):
            if text.strip():
                phone.say(text.rstrip("\n"))

        def flush(self):
            pass
    with contextlib.redirect_stdout(Out()):
        step(phone)
