import argparse
import hashlib
import json
import re
import shutil
import socket
import struct
import sys
import time
import zlib

import boot
import probe
from paths import DATA

try:
    from compression import zstd
except ImportError:
    zstd = None

try:
    import zstandard
except ImportError:
    zstandard = None

IMAGE, FOLDER = DATA / "backup.img", DATA / "backups"
IMAGE_3S = DATA / "backup-3s.img"
PORT = 10820
LIST, READ, LOG, END = 1, 2, 3, 4
REQUEST, HEAD, PIECE = struct.Struct("<8sII32sQQ"), struct.Struct("<IIQQII"), struct.Struct("<QQIII")
MAGIC, PAGE, MOST = 0x334B5031, 4096, 1 << 20
ZERO, RAW, ZSTD, ZLIB = 0, 1, 2, 3
APPS, NEEDED = "userdata", ("boot_a", "boot_b", "super", "metadata", "userdata", "vbmeta_a", "vendor_boot_a", "misc")
LEAST_ROOM = 3 << 30
PATIENCE = 120
FILLS = bytes(PAGE), None, b"\xff" * PAGE


class Broken(Exception):
    pass


class NoRoom(Exception):
    pass


class Lost(Exception):
    pass


class Stopped(Exception):
    pass


def find(seconds, stop=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not stop():
        for index, _ in socket.if_nameindex():
            link = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            link.settimeout(0.4)
            try:
                link.connect((boot.ADDRESS, PORT, 0, index))
            except OSError:
                link.close()
                continue
            return link
        time.sleep(0.5)
    return None


def ask(connect, kind, device="", start=0, count=0):
    link = connect()
    if not link:
        raise Lost("The headset does not answer any more.")
    link.settimeout(60)
    link.sendall(REQUEST.pack(b"Q3KEEP01", kind, 0, device.encode(), start, count))
    return link


def everything(link):
    data = bytearray()
    with link:
        while piece := link.recv(1 << 16):
            data += piece
    return bytes(data)


def partitions(connect):
    found = []
    for line in everything(ask(connect, LIST)).decode().splitlines():
        device, name, size, locked = line.split("\t")
        found.append({"device": device, "name": name, "size": int(size), "locked": locked == "1"})
    return found


def exactly(link, size):
    data = bytearray(size)
    view, done = memoryview(data), 0
    while done < size:
        count = link.recv_into(view[done:])
        if not count:
            raise Lost("The connection to the headset ended.")
        done += count
    return data


def pieces(connect, device, start, end, tries=20, wait=time.sleep):
    failures = 0
    while start < end:
        try:
            with ask(connect, READ, device, start, end - start) as link:
                while start < end:
                    magic, error, at, size, length, checksum = HEAD.unpack(exactly(link, HEAD.size))
                    if magic != MAGIC or (not error and (at != start or not size or at + size > end)):
                        raise Lost("The headset's answer makes no sense.")
                    if error:
                        raise Broken(f"{device} cannot be read at {at}: error {error}.")
                    if not length:
                        yield at, size, None
                    else:
                        count = size // PAGE
                        if size > MOST or size % PAGE or not count <= length <= count + size:
                            raise Lost("The headset's answer makes no sense.")
                        packed = exactly(link, length)
                        if zlib.crc32(packed) != checksum:
                            raise Lost("A piece arrived damaged.")
                        yield at, size, opened(packed, count)
                    start, failures = at + size, 0
        except (OSError, Lost) as error:
            failures += 1
            if failures > tries:
                raise Lost(str(error)) from None
            wait(1)


def opened(packed, count):
    kinds, pages, at = packed[:count], memoryview(packed)[count:], 0
    if all(kind == 1 for kind in kinds) and len(pages) == count * PAGE:
        return bytes(pages)
    out = []
    for kind in kinds:
        if kind == 1:
            out.append(pages[at:at + PAGE])
            at += PAGE
        elif kind in (0, 2):
            out.append(FILLS[kind])
        else:
            raise Lost("The headset's answer makes no sense.")
    data = b"".join(out)
    if at != len(pages) or len(data) != count * PAGE:
        raise Lost("The headset's answer makes no sense.")
    return data


def packer():
    if zstd:
        return ZSTD, lambda data: zstd.compress(data, level=1)
    if zstandard:
        squeeze = zstandard.ZstdCompressor(level=1)
        return ZSTD, squeeze.compress
    return ZLIB, lambda data: zlib.compress(data, 1)


def unpack(kind, data, size):
    if kind == RAW:
        return data
    if kind == ZSTD:
        if zstd:
            return zstd.ZstdDecompressor().decompress(data, max_length=size + 1)
        if not zstandard:
            raise Broken("This backup needs: python -m pip install zstandard")
        return zstandard.ZstdDecompressor().decompress(data, max_output_size=size)
    if kind == ZLIB:
        return zlib.decompress(data)
    raise Broken("The backup has a piece of an unknown kind.")


def keep(connect, partition, path, progress, stop, room=lambda path: shutil.disk_usage(path.parent).free):
    kind, squeeze = packer()
    whole, size, checked, poor = hashlib.sha256(), 0, 0, 0
    with open(path, "wb") as file:
        def write(*parts):
            nonlocal size
            for part in parts:
                file.write(part)
                whole.update(part)
                size += len(part)
        for at, count, data in pieces(connect, partition["device"], 0, partition["size"]):
            if stop():
                raise Stopped
            if size >= checked:
                checked = size + (256 << 20)
                if room(path) < LEAST_ROOM:
                    raise NoRoom
            if data is None:
                write(PIECE.pack(at, count, 0, ZERO, 0))
            else:
                small = squeeze(data) if poor < 64 or at // MOST % 64 == 0 else data
                poor = 0 if len(small) < len(data) * 0.95 else poor + 1
                form, body = (kind, small) if len(small) < len(data) else (RAW, data)
                write(PIECE.pack(at, count, len(body), form, zlib.crc32(data)), body)
            progress(at + count, size)
    return {**partition, "file": path.name, "bytes": size, "sha256": whole.hexdigest()}


def contents(path):
    with open(path, "rb") as file:
        while head := file.read(PIECE.size):
            if len(head) != PIECE.size:
                raise Broken(f"{path.name} ends too early.")
            at, count, length, kind, checksum = PIECE.unpack(head)
            if kind == ZERO:
                yield at, count, None
                continue
            body = file.read(length)
            if count > MOST or len(body) != length:
                raise Broken(f"{path.name} ends too early.")
            try:
                data = unpack(kind, body, count)
            except (zlib.error, *((zstd.ZstdError,) if zstd else ()), *((zstandard.ZstdError,) if zstandard else ())):
                raise Broken(f"{path.name} is damaged.") from None
            if len(data) != count or zlib.crc32(data) != checksum:
                raise Broken(f"{path.name} is damaged.")
            yield at, count, data


def amount(path):
    total = 0
    with open(path, "rb") as file:
        while len(head := file.read(PIECE.size)) == PIECE.size:
            _, count, length, kind, _ = PIECE.unpack(head)
            if kind != ZERO:
                total += count
                file.seek(length, 1)
    return total


def check(folder, entry, progress=lambda done, total: None, stop=lambda: False):
    path = folder / entry["file"]
    if not path.is_file() or path.stat().st_size != entry["bytes"]:
        raise Broken(f"{entry['file']} is missing or has another size.")
    whole, done = hashlib.sha256(), 0
    with open(path, "rb") as file:
        while part := file.read(1 << 23):
            if stop():
                raise Stopped
            whole.update(part)
            done += len(part)
            progress(done, entry["bytes"])
    if whole.hexdigest() != entry["sha256"]:
        raise Broken(f"{entry['file']} is damaged.")
    if entry["name"] == APPS:
        return
    end = 0
    for at, count, _ in contents(path):
        if at != end:
            raise Broken(f"{entry['file']} has a gap.")
        end = at + count
    if end != entry["size"]:
        raise Broken(f"{entry['file']} is not whole.")


def verify(folder, progress=lambda done, total: None, stop=lambda: False):
    about = json.loads((folder / "backup.json").read_text(encoding="utf-8"))
    total, before = sum(entry["bytes"] for entry in about["partitions"]), 0
    for entry in about["partitions"]:
        check(folder, entry, lambda done, _: progress(before + done, total), stop)
        before += entry["bytes"]
    return about


def owner(serial):
    return hashlib.sha256(b"quest3-steamos " + serial.encode()).hexdigest()


def known(serial=None):
    found = []
    for path in FOLDER.glob("*/backup.json"):
        try:
            about = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if about.get("whole") and (serial is None or about.get("headset") == owner(serial)):
            found.append((path.parent, about))
    return sorted(found, key=lambda item: item[1]["made"])


def ready(serial=None, device="eureka"):
    """Whole backups with apps. Only a Quest 3's may be written back or allow writing; device=None: any."""
    return [item for item in known(serial) if item[1]["apps"] and device in (None, item[1].get("device", "eureka"))]


def wrong_with(found):
    if not found:
        return "The headset's storage did not start. Nothing was read or written."
    if open_ones := [item["device"] for item in found if not item["locked"]]:
        return f"These could still be written, so nothing was read: {' '.join(open_ones[:5])}."
    names = [item["name"] for item in found]
    if missing := [name for name in NEEDED if names.count(name) != 1]:
        return f"This is not the storage that was expected: {', '.join(missing)}."
    return ""


def bootloader(serial):
    program = probe.locate("fastboot")
    names = ("current-slot", "slot-count", "slot-successful:a", "slot-successful:b", "slot-unbootable:a", "slot-unbootable:b", "slot-retry-count:a", "slot-retry-count:b",
             "partition-size:boot_a", "partition-type:boot_a", "partition-size:userdata", "partition-type:userdata", "version-bootloader", "is-userspace")
    return {name: boot.answer(boot.fastboot(program, serial, "getvar", name), name) for name in names}


def save_log(connect, serial, folder):
    try:
        text = everything(ask(connect, LOG))
    except (OSError, Lost):
        return
    secrets = {serial.encode(), *re.findall(rb"androidboot\.serialno\s*=\s*\"?([\w.-]{6,})", text)}
    for secret in secrets:
        text = text.replace(secret, b"<hidden>")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "kernel.log").write_bytes(text)


def make(connect, serial, about, say, progress, stop=lambda: False, room=lambda path: shutil.disk_usage(path.parent).free, *, destination=None):
    found = partitions(connect)
    if wrong := wrong_with(found):
        raise Broken(wrong)
    place = next(item for item in found if item["name"] == APPS)
    if any(data is not None and bytes(data[:7]) == b"SteamOS" for _, _, data in pieces(connect, place["device"], 0, min(MOST, place["size"]))):
        raise Broken("SteamOS is on this headset, not Quest OS. Your older backup stays as it is.")
    folder = (destination or FOLDER) / time.strftime("quest-os-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    about = {"made": time.strftime("%Y-%m-%d %H:%M:%S"), "headset": owner(serial), **about, "apps": False, "whole": False, "disks": [], "partitions": []}

    def note():
        fresh = folder / "backup.json.new"
        fresh.write_text(json.dumps(about, indent=1), encoding="utf-8")
        fresh.replace(folder / "backup.json")
    parts = [item for item in found if item["name"] and item["size"]]
    system = [item for item in parts if item["name"] != APPS]
    apps = next(item for item in parts if item["name"] == APPS)
    try:
        for disk in (item for item in found if re.fullmatch("sd[a-z]", item["device"]) and item["size"]):
            for place, start in (("begin", 0), ("end", max(disk["size"] - MOST, 0))):
                count = min(MOST, disk["size"])
                data = b"".join(piece or bytes(size) for _, size, piece in pieces(connect, disk["device"], start, start + count))
                (folder / f"{disk['device']}-{place}.bin").write_bytes(data)
                about["disks"].append({**disk, "file": f"{disk['device']}-{place}.bin", "from": start, "sha256": hashlib.sha256(data).hexdigest()})
        total, before = sum(item["size"] for item in system), 0
        say(f"Reading Quest OS: {len(system)} partitions, {total / 2**30:.1f} GB ...")
        for item in system:
            about["partitions"].append(keep(connect, item, folder / f"{item['device']}-{item['name']}.q3k", lambda done, _: progress(before + done, total), stop, room))
            before += item["size"]
        note()
        say(f"Reading your apps and data: {apps['size'] / 2**30:.0f} GB, empty parts are skipped ...")
        path = folder / f"{apps['device']}-{APPS}.q3k"
        try:
            about["partitions"].append(keep(connect, apps, path, lambda done, _: progress(done, apps["size"]), stop, room))
            about["apps"] = True
        except NoRoom:
            path.unlink()
            say(f"This drive has no room for your apps and data. Quest OS itself is saved, they are not.")
        note()
        say("Reading the backup again from this PC, to be sure ...")
        verify(folder, progress, stop)
        about["whole"] = True
        note()
    except BaseException:
        if not about["whole"]:
            shutil.rmtree(folder, ignore_errors=True)
        raise
    size = sum(item["bytes"] for item in about["partitions"]) / 2**30
    say(f"The backup is whole and checked: {size:.1f} GB in {folder}")
    return folder, about


def take(say=print, progress=lambda done, total: None, stop=lambda: False, confirm=boot.typed, device="eureka", *, destination=None):
    ready_now = probe.attached(probe.locate("fastboot"), "fastboot")
    vars_now = bootloader(ready_now[0]) if len(ready_now) == 1 else {}
    serial = boot.start(IMAGE_3S if device == "panther" else IMAGE, confirm)
    say("Waiting for the headset's storage ...")
    first = find(120, stop)
    if stop():
        raise Stopped
    if not first:
        raise Broken("The headset does not answer. Hold Power for 10 seconds to get back to Quest OS.")
    first.close()
    connect = lambda: find(PATIENCE, stop)
    logs = DATA / "logs" / time.strftime("backup-%Y%m%d-%H%M%S")
    try:
        save_log(connect, serial, logs)
        (logs / "bootloader.json").write_text(json.dumps(vars_now, indent=1))
        (logs / "partitions.json").write_text(json.dumps(partitions(connect), indent=1))
        return make(connect, serial, {"bootloader": vars_now, "device": device}, say, progress, stop, destination=destination)
    finally:
        try:
            save_log(lambda: find(3), serial, logs)
            ask(lambda: find(3), END).close()
        except (OSError, Lost):
            pass
        say("The headset restarts into Quest OS.")


def main():
    options = argparse.ArgumentParser(description="Copies everything on the Quest 3's storage to this PC. It only reads.")
    options.add_argument("--check", action="store_true", help="read the backups on this PC again and compare")
    if options.parse_args().check:
        for folder, about in known():
            verify(folder)
            print(f"{folder}: whole, {'with' if about['apps'] else 'WITHOUT'} apps and data")
        return 0
    try:
        take()
    except (Broken, Lost, OSError) as error:
        return str(error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
