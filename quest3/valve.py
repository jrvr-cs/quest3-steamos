import concurrent.futures
import hashlib
import http.client
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import bundle
import probe

BASE = "https://steamdeck-images.steamos.cloud/vr"
NAME = "deckard-20261217.6101148-0.5.12"
BUNDLE = f"{BASE}/20261217.6101148/{NAME}.raucb"
STORES = f"{BASE}/20261217.6101148/{NAME}.castr", f"{BASE}/chunks.castr"
WORKERS = 16
AGENT = {"User-Agent": "quest3-steamos"}
LOCAL = threading.local()


class Stopped(Exception):
    pass


def fetch(address, tries=4):
    parts = urllib.parse.urlsplit(address)
    if parts.scheme != "https" or not parts.netloc:
        for turn in range(tries):
            try:
                with urllib.request.urlopen(urllib.request.Request(address, headers=AGENT), timeout=60) as answer:
                    return answer.read()
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return None
                wrong = error
            except OSError as error:
                wrong = error
            time.sleep(1 + 2 * turn)
        raise OSError(f"{address}: {wrong}")
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    links = getattr(LOCAL, "links", None)
    if links is None:
        links = LOCAL.links = {}
    for turn in range(tries):
        link = links.get(parts.netloc)
        try:
            if link is None:
                link = links[parts.netloc] = http.client.HTTPSConnection(parts.netloc, timeout=60)
            link.request("GET", path, headers=AGENT)
            answer = link.getresponse()
            data = answer.read()
            if answer.status == 200:
                return data
            if answer.status == 404:
                return None
            if answer.status in (301, 302, 303, 307, 308) and answer.getheader("Location"):
                return fetch(urllib.parse.urljoin(address, answer.getheader("Location")), tries - turn)
            wrong = f"HTTP {answer.status}"
        except (http.client.HTTPException, OSError) as error:
            wrong = error
            if link is not None:
                link.close()
            links.pop(parts.netloc, None)
        time.sleep(1 + 2 * turn)
    raise OSError(f"{address}: {wrong}")


def save(address, target, tell=lambda done, total: None, checksum=None, stop=threading.Event()):
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    found, done = hashlib.sha256(), 0
    with urllib.request.urlopen(urllib.request.Request(address, headers=AGENT), timeout=60) as answer, open(part, "wb") as file:
        total = int(answer.headers.get("Content-Length") or 0)
        while piece := answer.read(1 << 18):
            if stop.is_set():
                raise Stopped
            file.write(piece)
            found.update(piece)
            done += len(piece)
            tell(done, total)
    if total and done != total:
        raise OSError(f"{address}: only {done} of {total} bytes arrived")
    if checksum and found.hexdigest() != checksum:
        part.unlink()
        raise OSError(f"{address}: this is not the file that was expected")
    os.replace(part, target)


def chunk(name, get=fetch):
    for store in STORES:
        packed = get(f"{store}/{name[:4]}/{name}.cacnk")
        if packed is None:
            continue
        data = bundle.unzstd(packed)
        if hashlib.new("sha512_256", data).hexdigest() == name:
            return data
    raise OSError(f"Valve's server does not have the piece {name[:12]} or sends it damaged")


def index(folder, get=save):
    kept = folder / f"{NAME}.caibx"
    if not kept.is_file():
        packed = folder / f"{NAME}.raucb"
        get(BUNDLE, packed)
        kept.write_bytes(bundle.read_bundle(packed)[1])
        packed.unlink()
    return bundle.chunks(kept.read_bytes())


def sparse(path):
    if sys.platform == "win32":
        subprocess.run(["fsutil", "sparse", "setflag", str(path)], capture_output=True, **probe.QUIET)


def disk(target, tell=lambda done, total: None, stop=threading.Event(), pieces=None, get=chunk):
    if bundle.unzstd is None:
        raise OSError("Python cannot unpack zstd: python -m pip install zstandard")
    target.parent.mkdir(parents=True, exist_ok=True)
    size, found = pieces or index(target.parent)
    places = {}
    for start, length, name in found:
        places.setdefault(name, []).append((start, length))
    part, notes = target.with_name(target.name + ".part"), target.with_name(target.name + ".part.done")
    ready = set(notes.read_text().split()) & set(places) if part.is_file() and part.stat().st_size == size and notes.is_file() else set()
    if not ready:
        part.write_bytes(b"")
        sparse(part)
        with open(part, "r+b") as file:
            file.truncate(size)
        notes.write_text("")
    total = sum(places[name][0][1] for name in places)
    done = sum(places[name][0][1] for name in ready)
    tell(done, total)
    left = iter([name for name in places if name not in ready])
    with open(part, "r+b") as file, open(notes, "a") as note, concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        running = {}

        def more():
            for name in left:
                running[pool.submit(get, name)] = name
                if len(running) >= 2 * WORKERS:
                    break
        more()
        fresh = []
        try:
            while running:
                for task in concurrent.futures.wait(running, return_when=concurrent.futures.FIRST_COMPLETED)[0]:
                    name, data = running.pop(task), task.result()
                    for start, length in places[name]:
                        if len(data) != length:
                            raise OSError(f"the piece {name[:12]} has the wrong length")
                        if data.count(0) != length:
                            file.seek(start)
                            file.write(data)
                    fresh.append(name)
                    done += len(data)
                    tell(done, total)
                if len(fresh) >= 64 or not running:
                    file.flush()
                    os.fsync(file.fileno())
                    note.write("\n".join(fresh) + "\n")
                    note.flush()
                    fresh = []
                if stop.is_set():
                    raise Stopped
                more()
        except BaseException:
            for task in running:
                task.cancel()
            file.flush()
            os.fsync(file.fileno())
            note.write("\n".join(fresh) + "\n")
            raise
    os.replace(part, target)
    notes.unlink()
