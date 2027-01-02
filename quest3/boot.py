import argparse
import gzip
import io
import pathlib
import re
import socket
import struct
import sys
import tarfile
import time
import zlib

import probe
from paths import DATA

ADDRESS, PORT = "fe80::51:33ff:fe00:1", 10808
KNOWN = {"getvar", "boot"}


def fastboot(program, serial, verb, *words, seconds=20):
    if verb not in KNOWN:
        raise PermissionError(f"fastboot {verb} is not allowed here")
    return probe.ask(program, "-s", serial, verb, *words, seconds=seconds)


def answer(text, name):
    found = re.search(rf"^(?:\(bootloader\) )?{re.escape(name)}: *(\S+)", text, re.M)
    return found[1] if found else ""


def number(text):
    try:
        return int(text, 0)
    except ValueError:
        return 0


def refusals(image, tell):
    problems = []
    if image[:8] != b"ANDROID!" or struct.unpack_from("<I", image, 40)[0] != 4 or b"quest3_ram_test=1" not in image[44:1580]:
        problems.append("this image was not made by quest3/image.py")
    product = "panther" if b"quest3_device=panther" in image[44:1580] else "eureka"
    if tell("product") != product:
        problems.append(f"the bootloader says '{tell('product')}', not '{product}'")
    if tell("unlocked") != "yes":
        problems.append("the bootloader does not say that it is unlocked")
    room = number(tell("max-download-size"))
    if room and len(image) > room:
        problems.append(f"the image has {len(image)} bytes, the bootloader takes {room}")
    return problems


def receive(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for index, _ in socket.if_nameindex():
            with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as link:
                link.settimeout(0.4)
                try:
                    link.connect((ADDRESS, PORT, 0, index))
                    link.settimeout(10)
                    data = bytearray()
                    while piece := link.recv(1 << 16):
                        data += piece
                    if gzip.decompress(data):
                        return bytes(data)
                except (OSError, EOFError, zlib.error):
                    continue
        time.sleep(1)
    return None


def unpack(data, folder, serial):
    secrets = {serial.encode()}
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        files = {pathlib.PurePosixPath(item.name).name: archive.extractfile(item).read() for item in archive if item.isfile()}
    for content in files.values():
        secrets.update(re.findall(rb"androidboot\.serialno\s*=\s*\"?([\w.-]{6,})", content))
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        for secret in secrets:
            content = content.replace(secret, b"x" * len(secret))
        (folder / name).write_bytes(content)


def typed(text):
    print(text)
    return input("Type yes to start it: ").strip().lower() == "yes"


def start(path, confirm=typed):
    program = probe.locate("fastboot")
    if not program:
        raise SystemExit("fastboot was not found.")
    ready = probe.attached(program, "fastboot")
    if len(ready) != 1:
        raise SystemExit(f"{len(ready)} headsets in the bootloader, exactly one is needed.")
    image = path.read_bytes()
    problems = refusals(image, lambda name: answer(fastboot(program, ready[0], "getvar", name), name))
    if problems:
        raise SystemExit("Nothing was sent: " + "; ".join(problems))
    if not confirm(f"This runs: fastboot boot {path}\nIt loads the image into the headset's memory and starts it. No partition is flashed."):
        raise SystemExit("Nothing was sent.")
    said = fastboot(program, ready[0], "boot", str(path), seconds=180).strip()
    print(said)
    if "FAILED" in said:
        raise SystemExit("The bootloader did not start it. Nothing was written to the headset.")
    return ready[0]


def main():
    options = argparse.ArgumentParser(description="Starts the Quest 3's test image from RAM and saves its report.")
    options.add_argument("image", nargs="?", type=pathlib.Path, default=DATA / "ram-test.img")
    serial = start(options.parse_args().image)
    print("Waiting up to 5 minutes for the report. The light should turn blue, then green.")
    data = receive(300)
    if not data:
        return "No report arrived. Hold Power for 10 seconds to get back to Quest OS, and say which colour the light had."
    folder = DATA / "logs" / time.strftime("ram-test-%Y%m%d-%H%M%S")
    unpack(data, folder, serial)
    print(f"Report: {folder}\nThe headset restarts into Quest OS by itself 10 minutes after the start, or hold Power for 10 seconds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
