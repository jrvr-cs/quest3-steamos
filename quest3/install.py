import hashlib
import json
import struct
import time
import zlib

import backup
import boot
import disk as storage
import image
import probe
from paths import DATA
import steamos

IMAGE, OWN = DATA / "install.img", DATA / "steamos-own.img"
ERASE, WRITE, HOME, MENU = 10, 11, 12, 13
ANSWER = struct.Struct("<IIQ")
MB, PAGE, JOB = 1 << 20, 4096, 48 << 20
APPS, KEYS = "userdata", "metadata"
MARK = (b"SteamOS for Quest 3 is on this partition. The backup of Quest OS is on the PC.\n" * 64)[:PAGE]
ERRORS = {1: "it is locked", 22: "the headset refuses this partition", 71: "the connection broke", 74: "a piece arrived damaged"}


def state_file():
    return backup.FOLDER / "installed.json"


def state(serial=None):
    try:
        about = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return about if serial is None or about.get("headset") == backup.owner(serial) else {}


def remember(serial, stage, folder):
    fresh = state_file().with_suffix(".new")
    fresh.write_text(json.dumps({"headset": backup.owner(serial), "stage": stage, "backup": folder.name, "when": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
    fresh.replace(state_file())


def packed(data):
    if data.count(0) < PAGE:
        return bytes([1]) * (len(data) // PAGE) + data
    kinds, pages, empty = bytearray(), [], bytes(PAGE)
    for at in range(0, len(data), PAGE):
        page = data[at:at + PAGE]
        kinds.append(page != empty)
        if page != empty:
            pages.append(page)
    return bytes(kinds) + b"".join(pages)


def told(link):
    data = b""
    while len(data) < ANSWER.size:
        part = link.recv(ANSWER.size - len(data))
        if not part:
            raise backup.Lost("The connection to the headset ended.")
        data += part
    magic, error, count = ANSWER.unpack(data)
    if magic != backup.MAGIC:
        raise backup.Lost("The headset's answer makes no sense.")
    return error, count


def erase(connect, partition):
    with backup.ask(connect, ERASE, partition["device"], 0, partition["size"]) as link:
        link.settimeout(600)
        error, done = told(link)
    if error or done != partition["size"]:
        raise backup.Broken(f"{partition['name']} could not be emptied: {ERRORS.get(error, f'error {error}')}.")
    size = partition["size"]
    for start in (0, size // 2 // MB * MB, max(0, size // MB * MB - 16 * MB)):
        if any(data is not None and any(data) for _, _, data in backup.pieces(connect, partition["device"], start, min(start + 16 * MB, size))):
            return False
    return True


def send(connect, partition, job, tries=10, wait=time.sleep):
    if not job:
        return
    start, end = job[0][0], job[-1][0] + len(job[-1][1])
    for attempt in range(tries + 1):
        try:
            with backup.ask(connect, WRITE, partition["device"], start, end - start) as link:
                for at, data in job:
                    body = packed(data)
                    link.sendall(backup.HEAD.pack(backup.MAGIC, 0, at, len(data), len(body), zlib.crc32(body)) + body)
                link.sendall(backup.HEAD.pack(backup.MAGIC, 0, 0, 0, 0, 0))
                error, done = told(link)
            if not error and done == end - start:
                return
            if error not in (0, 71, 74):
                raise backup.Broken(f"{partition['name']} could not be written: {ERRORS.get(error, f'error {error}')}.")
        except (OSError, backup.Lost) as error:
            if attempt == tries:
                raise backup.Lost(str(error)) from None
        wait(1)
    raise backup.Lost(f"{partition['name']} did not arrive.")


class Meter:
    def __init__(self, progress, size, amount, empty):
        self.progress, self.empty, self.done = progress, empty, 0
        amount = size if amount is None else min(amount, size)
        self.total = amount + int((size - amount) * empty)

    def add(self, count, data):
        self.done += count if data is not None else count * self.empty
        self.progress(min(int(self.done), self.total), self.total)

    def end(self):
        self.progress(self.total, self.total)


def write(connect, partition, source, progress, stop, emptied=False, amount=None):
    job, size = [], 0
    meter = Meter(progress, partition["size"], amount, 0 if emptied else 1)
    for at, count, data in source:
        if stop():
            raise backup.Stopped
        if data is None and emptied:
            pieces = []
        elif data is None:
            pieces = [(at + step, bytes(min(MB, count - step))) for step in range(0, count, MB)]
        else:
            pieces = [(at, bytes(data))]
        for piece in pieces:
            if job and (size + len(piece[1]) > JOB or piece[0] - job[0][0] > 64 * JOB):
                send(connect, partition, job)
                job, size = [], 0
            job.append(piece)
            size += len(piece[1])
        meter.add(count, data)
    send(connect, partition, job)
    meter.end()


def compare(left, right, size):
    sides, now = (iter(left), iter(right)), [None, None]
    at = 0
    while at < size:
        for side in (0, 1):
            if now[side] is None or now[side][0] + now[side][1] <= at:
                now[side] = next(sides[side], None)
                if now[side] is None or now[side][0] != at:
                    raise backup.Broken(f"The comparison has a gap at {at}.")
        count = min(piece[0] + piece[1] for piece in now) - at
        parts = [None if data is None else memoryview(data)[at - start:at - start + count] for start, _, data in now]
        if None in parts:
            for part in parts:
                if part is not None and bytes(part).count(0) != count:
                    raise backup.Broken(f"The headset has something else at {at}.")
        elif parts[0] != parts[1]:
            raise backup.Broken(f"The headset has something else at {at}.")
        at += count
        yield at


def verify(connect, partition, source, progress, stop, amount=None):
    meter, before, last = Meter(progress, partition["size"], amount, 0.1), 0, [None]

    def watched():
        for piece in source:
            last[0] = piece[2]
            yield piece
    for at in compare(backup.pieces(connect, partition["device"], 0, partition["size"]), watched(), partition["size"]):
        if stop():
            raise backup.Stopped
        meter.add(at - before, last[0])
        before = at
    meter.end()


def used(disk, size):
    blocks = MB // storage.BLOCK
    return sum(MB for at in range(0, min(size, disk.size), MB) if at < disk.image_size or any(disk.where[at // storage.BLOCK:at // storage.BLOCK + blocks]))


def steamos_disk(disk, size):
    for at in range(0, size - size % MB, MB):
        block = at // storage.BLOCK
        data = None
        if at < disk.size and (at < disk.image_size or any(disk.where[block:block + MB // storage.BLOCK])):
            count = min(MB, disk.size - at)
            data = disk.read(at, count) + bytes(MB - count)
            if data.count(0) == MB:
                data = None
        if at == 0:
            data = data or bytes(MB)
            if any(data[:PAGE]):
                raise backup.Broken("SteamOS's disk begins in an unexpected way.")
            data = MARK + data[PAGE:]
        yield at, MB, data
    if rest := size % MB:
        yield size - rest, rest, None


def file_source(data, size):
    for at in range(0, size, MB):
        part = data[at:at + MB]
        part += bytes(min(MB, size - at) - len(part))
        yield at, len(part), part


def saved(folder, about, name):
    entry = next(item for item in about["partitions"] if item["name"] == name)
    return entry, lambda: backup.contents(folder / entry["file"])


def start_image(path, size):
    data = path.read_bytes()
    if data[:8] != b"ANDROID!" or b"q3s_storage=run" not in data[44:1580] or b"q3s_rootdev=userdata" not in data[44:1580]:
        raise backup.Broken(f"{path.name} does not start SteamOS from the headset.")
    if len(data) > size:
        raise backup.Broken(f"{path.name} has {len(data)} bytes, the headset has room for {size}.")
    return data


class Headset:
    def __init__(self, connect, serial, folder, about, say, progress, stop):
        self.connect, self.serial, self.folder, self.about = connect, serial, folder, about
        self.say, self.progress, self.stop = say, progress, stop
        self.slot = about["bootloader"]["current-slot"]
        self.start = f"boot_{self.slot}"
        self.there = {}

    def look(self):
        found = backup.partitions(self.connect)
        if wrong := backup.wrong_with(found):
            raise backup.Broken(wrong)
        self.there = {item["name"]: item for item in found if item["name"] in (self.start, KEYS, APPS)}
        for name, item in self.there.items():
            entry, _ = saved(self.folder, self.about, name)
            if (entry["device"], entry["size"]) != (item["device"], item["size"]):
                raise backup.Broken(f"{name} is not where the backup found it. Nothing was written.")

    def put(self, name, source, emptied=False, amount=None):
        write(self.connect, self.there[name], source(), self.progress, self.stop, emptied, amount)
        self.say(f"Comparing {name} with this PC ...")
        verify(self.connect, self.there[name], source(), self.progress, self.stop, amount)

    def rehearse(self):
        _, source = saved(self.folder, self.about, self.start)
        if state(self.serial).get("stage") in (None, "quest"):
            self.say(f"Comparing {self.start} with the backup ...")
            try:
                verify(self.connect, self.there[self.start], source(), self.progress, self.stop)
            except backup.Broken:
                raise backup.Broken(f"{self.start} has changed since the backup. Make a new backup first. Nothing was written.") from None
        remember(self.serial, "half", self.folder)
        self.say(f"Trying the way back first: {self.start} is written from the backup onto itself ...")
        self.put(self.start, source)

    def install(self, disk):
        self.look()
        self.rehearse()
        self.say("Emptying the headset's storage for SteamOS ...")
        empty = erase(self.connect, self.there[APPS])
        self.say("Copying SteamOS to the headset ...")
        size = self.there[APPS]["size"]
        source = lambda: steamos_disk(disk, size)
        amount = used(disk, size)
        write(self.connect, self.there[APPS], source(), self.progress, self.stop, empty, amount)
        self.say("Comparing it with this PC ...")
        verify(self.connect, self.there[APPS], source(), self.progress, self.stop, amount)
        remember(self.serial, "copied", self.folder)

    def keep(self, path):
        self.look()
        size = self.there[self.start]["size"]
        data = start_image(path, size)
        self.say(f"Writing SteamOS's start image to {self.start} ...")
        try:
            self.put(self.start, lambda: file_source(data, size))
        except (backup.Broken, backup.Lost, backup.Stopped, OSError):
            self.say("That did not work, the old start image goes back ...")
            self.put(self.start, saved(self.folder, self.about, self.start)[1])
            raise
        remember(self.serial, "kept", self.folder)

    def restore(self):
        self.look()
        remember(self.serial, "half", self.folder)
        self.say("Emptying SteamOS's storage ...")
        empty = erase(self.connect, self.there[APPS])
        self.say("Writing your apps and data back ...")
        entry, source = saved(self.folder, self.about, APPS)
        self.put(APPS, source, empty, backup.amount(self.folder / entry["file"]))
        self.put(KEYS, saved(self.folder, self.about, KEYS)[1])
        self.say(f"Writing {self.start} back ...")
        self.put(self.start, saved(self.folder, self.about, self.start)[1])
        remember(self.serial, "quest", self.folder)

    def leave(self, kind):
        try:
            backup.ask(self.connect, kind).close()
        except (OSError, backup.Lost):
            pass


def newest(serial):
    found = backup.ready(serial)
    if not found:
        raise backup.Broken("There is no whole backup of this headset on this PC. Press Back up Quest OS first.")
    name = state(serial).get("backup")
    return next((item for item in found if item[0].name == name and state(serial).get("stage") != "quest"), found[-1])


def session(work, leave, say, progress, stop, confirm, needed=None):
    program = probe.locate("fastboot")
    ready = probe.attached(program, "fastboot")
    if len(ready) != 1:
        raise backup.Broken(f"{len(ready)} headsets in the bootloader, exactly one is needed.")
    folder, about = newest(ready[0])
    now = backup.bootloader(ready[0])
    if now["current-slot"] != about["bootloader"]["current-slot"]:
        raise backup.Broken("The headset uses another start slot than in the backup. Nothing was written.")
    say("Checking the backup on this PC once more ...")
    if needed:
        backup.check(folder, saved(folder, about, needed.format(now["current-slot"]))[0], progress, stop)
    else:
        backup.verify(folder, progress, stop)
    serial = boot.start(IMAGE, confirm)
    say("Waiting for the headset's storage ...")
    first = backup.find(120, stop)
    if not first:
        raise backup.Broken("The headset does not answer. Nothing was written. Hold Power for 10 seconds.")
    first.close()
    logs = DATA / "logs" / time.strftime("install-%Y%m%d-%H%M%S")
    headset = Headset(lambda: backup.find(backup.PATIENCE, stop), serial, folder, about, say, progress, stop)
    safe = state(serial).get("stage") in (None, "quest")
    try:
        work(headset)
        safe = leave == HOME
    finally:
        backup.save_log(lambda: backup.find(3), serial, logs)
        half = state(serial).get("stage") == "half"
        headset.leave(HOME if safe and not half else MENU)
    return serial


def copy_steamos(say, progress, stop, confirm):
    size, _ = storage.size_for(steamos.DISK)
    disk = storage.Disk(steamos.DISK, size)
    try:
        return session(lambda headset: headset.install(disk), MENU, say, progress, stop, confirm)
    finally:
        disk.close()


def make_permanent(say, progress, stop, confirm):
    return session(lambda headset: headset.keep(OWN), HOME, say, progress, stop, confirm, "boot_{}")


def go_back(say, progress, stop, confirm):
    return session(lambda headset: headset.restore(), HOME, say, progress, stop, confirm)
