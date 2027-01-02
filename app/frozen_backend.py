"""Private entry point for the frozen backend and its desktop window."""
import os
from pathlib import Path
import runpy
import subprocess
import sys

BASE = Path(sys.executable).resolve().parent
SCRIPTS = BASE / "resources" / "quest3"


def data_root():
    if override := os.environ.get("Q3S_DATA_DIR"):
        root = Path(override)
    elif sys.platform == "win32":
        root = Path(os.environ["LOCALAPPDATA"]) / "Quest3-SteamOS"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "quest3-steamos"
    if not root.is_absolute():
        raise ValueError("The app data directory must be an absolute path")
    return root


def check():
    # Exercise the dynamic imports and image inputs without a display, network or USB device.
    import download_parts
    import setup_steps as setup
    import window
    import zstandard
    from PIL import ImageTk

    setup.tracking.port()
    image = setup.image
    image.words("quest3-modules.txt")
    image.port.tools(image.PROGRAMS.read_bytes())
    image.port.steamos(SCRIPTS / "prebuilt/q3nbd")
    expected = {"Quest3": data_root() / "quest3/parts", "Quest3S": data_root() / "quest3s/parts"}
    if download_parts.FOLDERS != expected or (setup.PARTS, setup.PARTS_3S) != tuple(expected.values()):
        raise RuntimeError("Download and setup directories disagree")
    for path in (setup.steamos.DISK, setup.steamos.IMAGE, setup.backup.IMAGE, setup.backup.IMAGE_3S,
                 setup.tracking.TARGET, setup.sound.TARGET):
        if not path.is_relative_to(data_root()):
            raise RuntimeError(f"Writable path outside the app data directory: {path}")
    for name, flag in (("adb", "version"), ("fastboot", "--version")):
        path = Path(setup.probe.locate(name))
        if path.parent != BASE / "platform-tools":
            raise RuntimeError(f"{name} is not bundled")
        subprocess.run([path, flag], check=True, stdout=subprocess.DEVNULL, **setup.probe.QUIET)


def main():
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(SCRIPTS))
    import paths
    paths.DATA = data_root() / "quest3"
    paths.DATA.mkdir(parents=True, exist_ok=True)
    if sys.argv[1:] == ["--run", str(SCRIPTS / "window.py")]:
        return runpy.run_path(str(SCRIPTS / "window.py"), run_name="__main__")
    if sys.argv[1:] == ["--check-bundle"]:
        check()
        sys.argv[1:] = ["capabilities"]
    runpy.run_path(str(SCRIPTS / "backend.py"), run_name="__main__")


if __name__ == "__main__":
    main()
