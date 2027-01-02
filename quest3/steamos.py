import hashlib
import importlib.util
import os
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

import boot
import disk as storage
import probe
from paths import DATA
import tracking

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
import q3s_serve as serve

serve.HEADSET = boot.ADDRESS
IMAGE, DISK = DATA / "steamos.img", DATA / "steamos" / "rootfs.img"
SIZE = 10 << 30
TRACKING_PORT = serve.PORT + 4
SHOWN = b"quest3", b"q3s-kms:", b"q3s-display:", b"q3s-gpuwarp:", b"btrfstune:"
NETWORK = re.compile(rb'(SSID[ :=]*)"[^"]*"', re.I)
MAC = re.compile(rb"(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}", re.I)
ROOM, LEAST = 12 << 30, 4 << 30
PATIENCE = 300
GOODBYE = struct.pack(">IIQ", 0x51334259, 0, 0)
CHECKSUM = "f03ef918f226eb76ad99222542c5321daeceb7dc01e397ed92b0aa97801d3503"


def problem(path, size=SIZE, checksum=CHECKSUM):
    if not path.is_file():
        return f"{path} is missing: SteamOS has to be downloaded first."
    if path.stat().st_size != size:
        return f"{path} has {path.stat().st_size} bytes instead of {size}: the download is not finished."
    with open(path, "rb") as file:
        file.seek(65600)
        if file.read(8) != b"_BHRfS_M":
            return f"{path} is not SteamOS's disk."
        known = path.with_name(path.name + ".checked")
        state = f"{checksum} {size} {path.stat().st_mtime_ns}"
        if known.is_file() and known.read_text() == state:
            return None
        print("Comparing SteamOS's disk with Valve's checksum, once. This can take a minute or two ...", flush=True)
        file.seek(0)
        found = hashlib.sha256()
        while part := file.read(1 << 24):
            found.update(part)
    if found.hexdigest() != checksum:
        return f"{path} is not Valve's image yet: the download is not finished or something is damaged."
    known.write_text(state)
    return None


def follow(link, path, serial, show=print, after=-1):
    with open(path, "ab", buffering=0) as log, link, link.makefile("rb") as records:
        try:
            for record in records:
                head = record.split(b";")[0].split(b",")
                if not record.startswith(b" ") and len(head) > 2 and head[1].isdigit():
                    if int(head[1]) <= after:
                        continue
                    after = int(head[1])
                line = NETWORK.sub(rb'\1"<hidden>"', MAC.sub(b"<hidden>", serve.log_line(record.rstrip(b"\n")).replace(serial.encode(), b"<hidden>")))
                log.write(line)
                if any(word in line for word in SHOWN):
                    show(line.decode("utf-8", "replace").rstrip())
        except OSError:
            pass
    return after


def look(port):
    for index, _ in socket.if_nameindex():
        link = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        link.settimeout(0.3)
        try:
            link.connect((serve.HEADSET, port, 0, index))
        except OSError:
            link.close()
            continue
        try:
            link.settimeout(None)
            link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            link.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            if hasattr(socket, "SIO_KEEPALIVE_VALS"):
                link.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 5000, 1000))
        except OSError:
            link.close()
            continue
        return link
    return None


def in_quest_os():
    program = probe.locate("adb")
    return bool(program and probe.attached(program, "device"))


class Session:
    def __init__(self, disk, note, look=look, home=in_quest_os, patience=PATIENCE, pause=1.0):
        self.disk, self.note, self.look, self.home, self.patience, self.pause = disk, note, look, home, patience, pause
        self.link, self.lock, self.ended = None, threading.Lock(), False

    def recv(self, count):
        return self.link.recv(count)

    def sendall(self, data):
        with self.lock:
            self.link.sendall(data)

    def shutdown(self, how=2):
        self.ended = True
        if not self.link:
            return
        try:
            with self.lock:
                self.link.sendall(GOODBYE)
            self.link.shutdown(how)
        except OSError:
            pass

    def begin(self, link):
        link.sendall(b"Q3SDISK2" + struct.pack(">Q", self.disk.size))
        self.link = link

    def again(self):
        start = asked = time.monotonic()
        networks = {name for _, name in socket.if_nameindex()}
        while not self.ended and time.monotonic() - start < self.patience:
            link = self.look(serve.PORT)
            waited = time.monotonic() - start
            if link:
                try:
                    self.begin(link)
                except OSError:
                    continue
                self.note(f"The headset is back after {waited:.0f} s and SteamOS goes on. Only the USB connection was gone: check the cable and the PC's port.")
                return True
            now = {name for _, name in socket.if_nameindex()}
            if now != networks:
                self.note(f"After {waited:.0f} s: {len(now - networks)} network connections came, {len(networks - now)} went.")
                networks = now
            if time.monotonic() - asked > 5 * self.pause:
                asked = time.monotonic()
                if self.home():
                    self.note(f"Quest OS runs again {waited:.0f} s later: the headset itself restarted.")
                    return False
            time.sleep(self.pause)
        if self.ended:
            self.note(f"Stopped on this PC after waiting {time.monotonic() - start:.0f} s.")
        else:
            self.note(f"The headset did not come back within {self.patience} s.")
        return False

    def run(self, link):
        self.begin(link)
        if self.ended:
            return self.shutdown()
        while True:
            why = "the headset closed it"
            try:
                while serve.answer(self.disk, self):
                    pass
            except (OSError, ValueError) as error:
                why = str(error)
            self.disk.flush()
            self.link.close()
            if self.ended:
                return
            self.note(f"The connection ended: {why}. Waiting for the headset ...")
            if not self.again():
                self.ended = True
                return


def keep_log(session, path, serial):
    after = -1
    while not session.ended:
        link = look(serve.PORT + 1)
        if link:
            after = follow(link, path, serial, after=after)
        time.sleep(1)


def send(link, archive, version):
    try:
        with link, link.makefile("rb") as asked:
            there = asked.readline().split()
            if there[:1] != [b"HAVE"]:
                return
            if there[1:] == [version.encode()]:
                link.sendall(b"SAME\n")
                return
            print("Sending the files for head tracking and sound to SteamOS ...", flush=True)
            link.sendall(b"SEND %d %s\n" % (archive.stat().st_size, version.encode()))
            with open(archive, "rb") as file:
                link.sendfile(file)
            asked.readline()
    except OSError as error:
        print(f"The files for head tracking did not arrive: {error}")


def main(confirm=boot.typed, opened=lambda link: None, stopped=lambda: False):
    if not IMAGE.is_file():
        return f"{IMAGE} is missing: run python quest3\\image.py --steamos first."
    wrong = problem(DISK)
    if wrong:
        return wrong
    room = shutil.disk_usage(DISK.parent).free
    if room < LEAST:
        return f"Only {room >> 30} GB are free on this PC's drive. SteamOS keeps its changes there and needs at least {LEAST >> 30}."
    try:
        archive, version = tracking.archive()
    except (OSError, ValueError) as error:
        archive, version = None, f"Head tracking is left out: {error}"
    if not archive:
        print(version)
    elif not (tracking.SOUND / "inventory.json").is_file():
        print("Sound is left out: python quest3\\sound.py copies its files from the headset in Quest OS.")
    size, possible = storage.size_for(DISK)
    disk = storage.Disk(DISK, size)
    if possible < size:
        print(f"This PC's drive is getting full: SteamOS's disk may grow to {size >> 30} GB, but there is room for {max(possible, 0) >> 30} GB. Free some space before you install more.")
    print(f"SteamOS's disk has {disk.size >> 30} GB. It takes room on this PC only as it fills up.")
    window = None
    serial = boot.start(IMAGE, confirm)
    folder = DATA / "logs" / time.strftime("steamos-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    print("Waiting for the headset. Keep this window open: SteamOS's disk is on this PC.")
    link = serve.find(stopped=stopped)
    if link is None:
        disk.close()
        return "Stopped waiting for the headset."

    def note(text):
        print(text, flush=True)
        with open(folder / "pc.log", "a", encoding="utf-8") as file:
            file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    session = Session(disk, note)
    opened(session)
    print(f"The headset has its disk, {disk.count * serve.BLOCK >> 20} MB of changes from before. Log: {folder}")
    if importlib.util.find_spec("PIL"):
        window = subprocess.Popen([*probe.python(), str(HERE / "window.py")], stdin=subprocess.DEVNULL, stdout=sys.stderr)
    else:
        print("No window with the desktop on this PC: it needs Pillow (python -m pip install pillow).")
    note("The headset has its disk.")
    log = threading.Thread(target=keep_log, args=(session, folder / "kernel.log", serial), daemon=True)
    log.start()
    if archive:
        threading.Thread(target=lambda: send(serve.find(TRACKING_PORT), archive, version), daemon=True).start()
    try:
        session.run(link)
    except KeyboardInterrupt:
        note("Stopping. The headset restarts into Quest OS.")
        session.shutdown()
    disk.flush()
    log.join(3)
    disk.close()
    if window:
        window.terminate()
    print(f"Finished, {disk.count * serve.BLOCK >> 20} MB of changes kept in {DISK.name}.changes. Log: {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
