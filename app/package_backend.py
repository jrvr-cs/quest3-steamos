"""Stage the private backend and print the path of its content-addressed archive."""
import gzip
import hashlib
from importlib.metadata import distribution
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import urllib.request
import zipfile

APP = Path(__file__).resolve().parent
ROOT = APP.parent
BUILD = ROOT / ".build"
sys.path.insert(0, str(ROOT / "quest3"))
from pack_installer import imports

TOOLS = {
    "linux": ("dc3b78d8707b2163a510bc6a4715315e7735df71282d5112544fceeb96ad9ec8",
              ["adb", "fastboot", "lib64/libc++.so"]),
    "win": ("03970b47fa3fa4115287c1ed1a47226bbee4d7af467abf42b31ddcdbac02722a",
            ["adb.exe", "fastboot.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"]),
}


def resources():
    # Only tracked runtime resources. Never scan a developer's parts, backups or firmware.
    patterns = [
        "LICENSE", "config/quest3*.txt", "quest3/base", "quest3/prebuilt",
        "quest3/init", "quest3/steamos-*", "quest3/stream-*", "quest3/licences", "quest3s/island-inner.sh",
        "quest3s/adb.sh", "quest3s/disk-watch.sh", "quest3s/steamos-root.sh",
        "quest3s/pack_island.py", "quest3s/pack_ramtest.py", "quest3s/wear.py",
        "quest3s/remote.py", "quest3s/check.py",
        "tools/q2apps", "tools/q2apps_bundle.py", "tools/q3s_serve.py",
        "tools/q3s_remote.py", "image/prebuilt", "image/src/init/init",
        "image/src/island/q2*.py", "image/src/island/q2haptics-run.sh",
        "image/src/questapk/XrApiLayer_Q2_quest.json", "image/src/prof/q2update.py",
    ]
    listed = subprocess.check_output(["git", "ls-files", "-z", "--", *patterns], cwd=ROOT)
    names = set(listed.decode().split("\0")) - {""}
    modules = ("backend backup boot bundle check_kernel check_module disk download_parts "
               "firmware image install paths probe setup_steps sound steamos tracking valve window")
    names.update(f"quest3/{module}.py" for module in modules.split())
    return sorted(names)


def notices(stage):
    folder = stage / "licences"
    folder.mkdir()
    for name in ("pillow", "zstandard", "pyinstaller"):
        package = distribution(name)
        for file in package.files:
            if ".dist-info/licenses/" in str(file):
                shutil.copyfile(package.locate_file(file), folder / f"{name}-{file.name}")
    for base in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))):
        if (base / "LICENSE.txt").is_file():
            shutil.copyfile(base / "LICENSE.txt", folder / "Python.txt")
            break


def platform_tools(system, destination):
    digest, files = TOOLS[system]
    name = f"platform-tools_r37.0.4-{system}.zip"
    source = BUILD / name
    if not source.is_file():
        with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
            download = Path(tmp) / name
            urllib.request.urlretrieve(f"https://dl.google.com/android/repository/{name}", download)
            if hashlib.sha256(download.read_bytes()).hexdigest() != digest:
                raise ValueError(f"Bad checksum for {name}")
            download.replace(source)
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Bad cached download, remove {source} and rebuild")
    with zipfile.ZipFile(source) as archive:
        for file in [*files, "NOTICE.txt"]:
            path = Path(archive.extract("platform-tools/" + file, destination))
            if file in ("adb", "fastboot"):
                path.chmod(0o755)


def archive(folder, destination):
    # Store regular files only, including the targets of PyInstaller's library links.
    with destination.open("wb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb",
                                                      compresslevel=6, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|") as tar:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    item = tarfile.TarInfo(path.relative_to(folder).as_posix())
                    item.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                    item.size = path.stat().st_size
                    with path.open("rb") as source:
                        tar.addfile(item, source)


def main():
    if sys.platform not in ("linux", "win32") or platform.machine().lower() not in ("x86_64", "amd64"):
        sys.exit("Bundled builds require Linux or Windows x86_64. Use cargo build for the UI alone.")
    system = "win" if sys.platform == "win32" else "linux"
    work = BUILD / f"app-{system}"
    work.mkdir(parents=True, exist_ok=True)
    names = resources()
    # Use the same import discovery as the legacy installer. Python sources are
    # kept beside the RAM-image inputs because their relative paths matter.
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir", "--console", "--noconfirm",
        "--noupx", "--log-level=WARN", "--name=quest3-backend", "--distpath", str(work),
        "--workpath", str(work / "work"), "--specpath", str(work),
        *[f"--hidden-import={module}" for module in imports(names)],
        str(APP / "frozen_backend.py"),
    ], cwd=APP, stdout=sys.stderr, check=True)
    stage = work / "quest3-backend"
    platform_tools(system, stage)
    notices(stage)
    for name in names:
        target = stage / "resources" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        result = Path(tmp) / "backend.tar.gz"
        archive(stage, result)
        digest = hashlib.sha256(result.read_bytes()).hexdigest()
        target = work / "backend.tar.gz"
        if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            result.replace(target)
        sys.stdout.write(digest)


if __name__ == "__main__":
    main()
