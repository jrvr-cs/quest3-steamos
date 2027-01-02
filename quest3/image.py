import argparse
import gzip
import io
import pathlib
import re
import struct
import sys
import tarfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "quest3s"))
import pack_ramtest as port

import check_module
from paths import DATA, part, settings_in_memory
from check_kernel import plain, words

LINUX = HERE / "base" / "linux.cpio.gz"
OPTIONS = "panic=10 loglevel=7 quest3_ram_test=1"
PROGRAMS = HERE / "base" / "programs.cpio.gz"
STEAMOS = " quest3_steamos=1 systemd.log_target=kmsg systemd.show_status=0 q3s_rootdev=nbd0 q3s_gpudcvs=1 q3s_mon=66 q3s_vrauto=0"
OWN = STEAMOS.replace("q3s_rootdev=nbd0", "q3s_rootdev=userdata q3s_storage=run")
LARGEST_START = 96 << 20
TRACKING = ("qrtr", "qrtr_smd", "videocc_anorak", "qcom_q6v5_pas", "cdsp_loader", "frpc_adsprpc", "ipclite", "synx_driver_v2", "msm_eva", "miscfifo", "dmabuf_reorder", "powerstate_mgr", "virtual_sensor", "meta_swd",
            "syncboss_miscfifo", "syncboss_powerstate", "syncboss_direct_channel", "syncboss_timesync", "syncboss_spi", "vd6281_adapter", "camera")
SOUND = ("qrtr", "qrtr_smd", "qcom_q6v5_pas", "frpc_adsprpc", "slimbus", "stub_regulator", "pinctrl_lpi_dlkm", "swr_dlkm", "swr_ctrl_dlkm", "wcd_core_dlkm", "audio_prm_dlkm", "adsp_loader_dlkm",
         "wcd9xxx_dlkm", "mbhc_dlkm", "stub_dlkm", "wcd938x_dlkm", "hdmi_dlkm", "wcd937x_dlkm", "wsa883x_dlkm", "lpass_cdc_dlkm", "lpass_cdc_rx_macro_dlkm", "lpass_cdc_tx_macro_dlkm", "lpass_cdc_va_macro_dlkm",
         "lpass_cdc_wsa_macro_dlkm", "lpass_cdc_wsa2_macro_dlkm", "audpkt_ion_dlkm", "audio_pkt_dlkm", "snd_soc_max98388", "snd_soc_ak4333", "slim_qcom_ngd_ctrl", "btpower", "bt_fm_slim", "machine_dlkm")
VIDEO = "msm_video",
GUARDED, GUARD = {"syncboss_spi", "meta_swd"}, b"refused (Quest 3S SteamOS port)"
STORAGE = "phy_qcom_ufs", "phy_qcom_ufs_qmp_v4_anarok", "ufshcd_crypto_qti", "ufs_qcom"
WIFI = "qrtr", "qrtr_mhi", "btpower", "wlan"
HEADER_SIZE = 1584
PAGE = 4096
NOT_IN_TEST = re.compile("|".join("""
wlan cnss mhi cfg80211 mac80211 qrtr btpower bt_fm camera eva video synx ipclite syncboss meta_swd sensorlock smcinvoke qsee snd_
dlkm hdmi usbip usbvdm usb_f_ wdt core_hang dcc_v2 dload ramdump nautilus vd6281 rndis rtl8150 r8152 cdc_ usbnet mii hid_ exfat
adsp cdsp q6v5 battery_charger pmic_glink altmode ucsi charging_dock external_battery kgsl gpucc miscfifo powerstate virtual_sensor spss glink_probe ufs
""".split()))


def load_order(files, depends, only=(), before=(), listed="quest3-modules.txt"):
    known = {plain(name): name for name in files}
    needs = {plain(name): [plain(other) for other in others] for name, others in depends.items()}
    order = [plain(name) for name in before]

    def add(name, trail=()):
        if name in order or name not in known:
            return
        if name in trail:
            raise ValueError(f"{name} needs itself")
        for other in reversed(needs.get(name, [])):
            add(other, (*trail, name))
        order.append(name)

    wanted = [name for name in sorted(words(listed) - words("quest3-left-out.txt")) if not NOT_IN_TEST.search(name)]
    for name in only or [name for name in wanted if name != "msm_drm"] + ["msm_drm"]:
        add(name)
    return [known[name] for name in order[len(before):]]


def dependencies(archive):
    with tarfile.open(archive) as tar:
        member = next(item for item in tar if item.name.endswith("/modules.dep"))
        lines = tar.extractfile(member).read().decode().splitlines()
    base = lambda path: pathlib.PurePosixPath(path).name
    return {base(line.split(":")[0]): [base(path) for path in line.split(":")[1].split()] for line in lines}


def header(kernel, ramdisk, options=OPTIONS, android=14, year=2026, month=10):
    version = android << 25 | (year - 2000) << 4 | month
    fields = struct.pack("<8s4I16xI1536sI", b"ANDROID!", kernel, ramdisk, version, HEADER_SIZE, 4, options.encode(), 0)
    assert len(fields) == HEADER_SIZE
    return fields.ljust(PAGE, b"\0")


def graphics(firmware, test=None):
    if not (firmware / "a740v3_sqe.fw").is_file() or test and not test.is_file():
        return []
    found = [("lib/firmware", b"", 0o40755)]
    for path in sorted(firmware.glob("*") if test else firmware.rglob("*")):
        name = f"lib/firmware/{path.relative_to(firmware).as_posix()}"
        if path.is_file():
            found.append((name, path.read_bytes(), 0o100644))
        elif not test:
            found.append((name, b"", 0o40755))
    return (port.unpacked(test) if test else []) + found


def storage(folder, modules_path, order, program="q3keep"):
    data, needs = {}, dependencies(modules_path)
    with tarfile.open(modules_path) as files:
        for item in files:
            if item.isfile() and item.name.endswith(".ko"):
                data[plain(item.name)] = files.extractfile(item).read()
    if not folder:  # the Quest 3S's kernel build has its storage drivers among its own
        needs = dependencies(modules_path)
    for path in sorted(folder.glob("*.ko")) if folder else ():
        driver = path.read_bytes()
        wrong = check_module.problems(driver, modules_path)[0]
        if wrong:
            raise ValueError(f"the driver {path.name} does not fit: {'; '.join(wrong)}")
        data[plain(path.name)] = driver
        needs[path.name] = [f"{name}.ko" for name in re.search(rb"\0depends=([^\0]*)\0", driver)[1].decode().split(",") if name]
    there = {plain(name): [plain(other) for other in others] for name, others in needs.items()}
    wanted = [plain(name) for name in load_order([f"{name}.ko" for name in data], needs, STORAGE, order)]
    ready = {plain(name) for name in order}
    for name in wanted:
        if missing := set(there.get(name, [])) - ready:
            raise ValueError(f"the driver {name} needs {' '.join(sorted(missing))}")
        ready.add(name)
    if missing := set(STORAGE) - ready:
        raise ValueError(f"missing for the storage: {' '.join(sorted(missing))}")
    return [("lib/storage", b"", 0o40755), *((f"lib/storage/{name}.ko", data[name], 0o100644) for name in wanted),
            ("lib/storage/order", ("".join(f"{name}.ko\n" for name in wanted)).encode(), 0o100644), (f"usr/bin/{program}", (HERE / "prebuilt" / program).read_bytes(), 0o100755)]


def text(name):
    return (HERE / name).read_bytes().replace(b"\r\n", b"\n")


def lighter(archive):
    small = io.BytesIO()
    with tarfile.open(archive) as old, tarfile.open(fileobj=small, mode="w", format=tarfile.GNU_FORMAT) as new:
        for item in old:
            if not re.search(r"lvp|/include/|/pkgconfig/", item.name):
                new.addfile(item, old.extractfile(item) if item.isfile() else None)
    return gzip.compress(small.getvalue(), 6, mtime=0)


def desktop(mesa):
    files = {name: (data, mode) for name, data, mode in [*port.tools(PROGRAMS.read_bytes()), *port.steamos(HERE / "prebuilt" / "q3nbd")]}
    root, mode = files["etc/q3s"]
    files["etc/q3s"] = root + b"\n" + text("steamos-root"), mode
    for name, (data, mode) in files.items():
        if b"\0" not in data:
            files[name] = data.replace(b"Quest 3S", b"Quest 3").replace(b"hostname quest3s", b"hostname quest3"), mode
    files |= {"etc/quest3": (b"eureka\n", 0o100644), "etc/quest3-status": (text("steamos-status"), 0o100755), "etc/quest3-clips": (text("steamos-clips"), 0o100755), "etc/quest3-recording": (text("steamos-recording"), 0o100755), "etc/quest3-settings": (text("steamos-settings"), 0o100755), "etc/steamos-start": (text("steamos-start"), 0o100644),
              "etc/quest3-wifi": (text("steamos-wifi"), 0o100755), "etc/quest3-wifi-choose": (text("steamos-wifi-choose"), 0o100755),
              "etc/quest3-vr": (text("steamos-vr"), 0o100755), "etc/quest3-tracking": (text("steamos-tracking"), 0o100755), "etc/quest3-receive": (text("steamos-receive"), 0o100755),
              "etc/quest3-tracking-load": (text("steamos-tracking-load"), 0o100755), "etc/quest3-off": (text("steamos-off"), 0o100755), "etc/quest3-motion": (text("steamos-motion"), 0o100755), "etc/quest3-sound": (text("steamos-sound"), 0o100755),
              "etc/quest3-bluetooth": (text("steamos-bluetooth"), 0o100755), "etc/quest3-power": (text("steamos-power"), 0o100755), "etc/quest3-auto": (text("steamos-auto"), 0o100755), "etc/quest3-bt": (text("steamos-bt"), 0o100755), "etc/quest3-floor": (text("steamos-floor"), 0o100755), "etc/quest3-jumps": (text("steamos-jumps"), 0o100755), "etc/quest3-record": (text("steamos-record"), 0o100755), "etc/quest3-apps": (text("steamos-apps"), 0o100755), "etc/quest3-crash": (text("steamos-crash"), 0o100755), "etc/quest3-page": (text("steamos-page"), 0o100755), "etc/quest3-stream": (text("steamos-stream"), 0o100755), "etc/quest3-video": (text("steamos-video"), 0o100644), "etc/quest3-stream-env": (text("stream-env"), 0o100644), "etc/quest3-stream-device": (text("stream-device"), 0o100755), "etc/quest3-stream-watch": (text("stream-watch"), 0o100755), "etc/quest3-sticks": (text("steamos-sticks"), 0o100755), "etc/quest3-translator": (text("steamos-translator"), 0o100755), "etc/quest3-pipe": (text("steamos-pipe"), 0o100755), "etc/quest3-ear": (text("steamos-ear"), 0o100755),
              "usr/share/q3svr/driver_q2hmd.so": (settings_in_memory(port.driver((HERE / "prebuilt" / "driver_q2hmd.so").read_bytes())).replace(b"Quest 3S SteamOS\0", b"Steam Frame".ljust(17, b"\0")), 0o100644),
              "usr/share/q3svr/libq2vrdisplay.so": (settings_in_memory((HERE / "prebuilt" / "libq2vrdisplay.so").read_bytes()), 0o100644),
              "lib/libq3sdirect.so": ((HERE / "prebuilt" / "libq3sdirect.so").read_bytes(), 0o100755),
              "usr/share/q3sgpu-android.tar.gz": ((HERE.parent / "image" / "prebuilt" / "q2gpu-android.tar.gz").read_bytes(), 0o100644),
              "usr/share/quest3gl.tar.gz": (lighter(mesa), 0o100644)}
    files |= {f"etc/quest3-{name}": ((HERE / "prebuilt" / name).read_bytes(), 0o100755) for name in ("recorder.so", "recorder-check", "decoder.so", "decoder-check", "ten.h265", "oldvr.so", "systemactivities.apk") if (HERE / "prebuilt" / name).is_file()}
    files |= {f"usr/share/q3svr/q3spcvr_{name}.spv": ((HERE / "prebuilt" / f"stream-{name}.spv").read_bytes(), 0o100644) for name in ("se2", "layered") if (HERE / "prebuilt" / f"stream-{name}.spv").is_file()}
    return [(name, data, mode) for name, (data, mode) in files.items()]


def build(kernel_path, modules_path, extra=(), mesa=None, keep=None, put=False, quest3s=False):
    """quest3s: only the image that reads a Quest 3S's storage for a backup."""
    kernel, drivers = port.built(kernel_path, modules_path)
    forbidden = words("quest3-left-out.txt")
    if quest3s:  # its build has the drivers the Quest 3's leaves out: they stay out of the first ones loaded
        drivers_loaded = [d for d in drivers if plain(pathlib.PurePosixPath(d[0]).name) not in forbidden and "ufs" not in d[0]]
    else:
        drivers_loaded = drivers
    names = [pathlib.PurePosixPath(name).name for name, _, _ in drivers_loaded]
    found = [name for name in names if plain(name) in forbidden]
    if found:
        raise ValueError(f"must not be in the image: {found}")
    open_doors = [name for name, data, _ in drivers_loaded if plain(pathlib.PurePosixPath(name).name) in GUARDED and GUARD not in data]
    if open_doors:
        raise ValueError(f"these drivers would let a program change the motion chip's firmware: {open_doors}")
    depends = dependencies(modules_path)
    order = load_order(names, depends, listed="quest3s-modules.txt" if quest3s else "quest3-modules.txt")
    later = load_order(names, depends, ("gpucc_anorak", "msm_kgsl"), order) if extra else []
    wifi = load_order(names, depends, WIFI, [*order, *later]) if mesa else []
    tracking = load_order(names, depends, TRACKING, [*order, *later]) if mesa else []
    sound = load_order(names, depends, SOUND, [*order, *later]) if mesa else []
    video = load_order(names, depends, VIDEO, [*order, *later, *tracking]) if mesa else []
    needed = {*order, *later, *wifi, *tracking, *sound, *video}
    own = [("init", text("init"), 0o100755),
           ("bin/picture", (HERE / "prebuilt" / "picture").read_bytes(), 0o100755),
           ("lib/modules/quest3.order", ("\n".join(order) + "\n").encode(), 0o100644)]
    if mesa:
        own += [*desktop(mesa), ("lib/modules/quest3.wifi", ("\n".join(wifi) + "\n").encode(), 0o100644), ("lib/modules/quest3.tracking", ("\n".join(tracking) + "\n").encode(), 0o100644),
                ("lib/modules/quest3.sound", ("\n".join(sound) + "\n").encode(), 0o100644), ("lib/modules/quest3.video", ("\n".join(video) + "\n").encode(), 0o100644)]
    waits = HERE / "prebuilt" / "kernel" / "ntsync.ko"
    if mesa and waits.is_file():
        module = waits.read_bytes()
        wrong = check_module.problems(module, modules_path)[0]
        if wrong:
            print(f"The faster waiting for Windows games is left out: {'; '.join(wrong)}.")
        else:
            own.append((f"usr/share/q3svr/ntsync-{check_module.release(module)}.ko", module, 0o100644))
    if keep or quest3s:
        own += storage(keep, modules_path, [*order, *later], "q3put" if mesa or put else "q3keep")
        if mesa:
            own.append(("etc/steamos-own", text("steamos-own"), 0o100644))
    if extra:
        own += [("lib/modules/quest3.graphics", ("\n".join(later) + "\n").encode(), 0o100644), *extra]
    own += [entry for entry in drivers if pathlib.PurePosixPath(entry[0]).name in needed]
    archive = b"".join(port.newc(*entry, number) for number, entry in enumerate(own, 0x7001)) + port.newc("TRAILER!!!", b"", 0, 0)
    ramdisk = b"\0" * 4 + LINUX.read_bytes() + gzip.compress(archive, 6, mtime=0)
    pages = lambda data: data + b"\0" * (-len(data) % PAGE)
    return header(len(kernel), len(ramdisk), OPTIONS + ((OWN if keep else STEAMOS) if mesa else " quest3_keep=1 quest3_device=panther" if quest3s else " quest3_keep=1" if keep else "")) + pages(kernel) + pages(ramdisk), order


def main(arguments=None):
    options = argparse.ArgumentParser(description="Makes the Quest 3's RAM test image. It is for fastboot boot only.")
    options.add_argument("--parts", type=pathlib.Path, help="folder with the kernel and drivers of the quest3-kernel build (quest3s-kernel with --quest3s)")
    options.add_argument("--steamos", action="store_true", help="the image that starts SteamOS, with its disk on the PC (steamos.py)")
    options.add_argument("--backup", action="store_true", help="the image that reads the headset's storage for backup.py")
    options.add_argument("--install", action="store_true", help="the image that writes SteamOS or a backup to the headset for install.py")
    options.add_argument("--own", action="store_true", help="with --steamos: SteamOS's disk is in the headset, not on the PC")
    options.add_argument("--quest3s", action="store_true", help="with --backup: for the Quest 3S")
    options.add_argument("--out", type=pathlib.Path)
    chosen = options.parse_args(arguments)
    if chosen.quest3s:
        if not chosen.backup or chosen.install or chosen.steamos:
            return "For the Quest 3S there is only the backup image: --backup --quest3s."
        parts = chosen.parts or DATA.parent / "quest3s" / "parts"
        image, _ = build(part(parts, "Image-Quest3S"), part(parts, "q3smodules-Quest3S.tar.gz"), quest3s=True)
        out = chosen.out or DATA / "backup-3s.img"
        out.write_bytes(image)
        print(f"{out}: {len(image) / 2**20:.1f} MiB")
        return None
    chosen.parts = chosen.parts or DATA / "parts"
    drivers = HERE / "prebuilt" / "kernel" / "storage"
    if chosen.backup or chosen.install:
        image, _ = build(part(chosen.parts, "Image-Quest3"), part(chosen.parts, "modules-Quest3.tar.gz"), keep=drivers, put=chosen.install)
        out = chosen.out or DATA / ("install.img" if chosen.install else "backup.img")
        out.write_bytes(image)
        print(f"{out}: {len(image) / 2**20:.1f} MiB")
        return None
    extra = graphics(DATA / "firmware", None if chosen.steamos else chosen.parts / "q3sgputest.tar.gz")
    mesa = part(chosen.parts, "q2gl-Quest3.tar.gz") if chosen.steamos else None
    if mesa and not mesa.is_file():
        return f"{mesa} is missing: it is in the download q2gl-aarch64 of the workflow build-mesa-gl."
    if mesa and not (DATA / "firmware" / "qca6490" / "amss20.bin").is_file():
        return "The files for graphics and Wi-Fi are missing: python quest3\\firmware.py copies them from the headset in Quest OS."
    image, order = build(part(chosen.parts, "Image-Quest3"), part(chosen.parts, "modules-Quest3.tar.gz"), extra, mesa, drivers if chosen.own and mesa else None)
    if chosen.own and len(image) > LARGEST_START:
        return f"The start image has {len(image) / 2**20:.1f} MiB, the headset has room for {LARGEST_START >> 20}."
    out = chosen.out or DATA / (("steamos-own.img" if chosen.own else "steamos.img") if chosen.steamos else "ram-test.img")
    out.write_bytes(image)
    print(f"{out}: {len(image) / 2**20:.1f} MiB, {len(order)} drivers, {'with' if extra else 'WITHOUT'} the graphics {'driver' if chosen.steamos else 'test'}")


if __name__ == "__main__":
    sys.exit(main())
