from pathlib import Path

# The native package sets this before loading the installer modules.
DATA = Path(__file__).resolve().parent
OLD_NAMES = {"Image-Quest3": "Image", "modules-Quest3.tar.gz": "modules.tar.gz", "q2gl-Quest3.tar.gz": "q2gl.tar.gz", "Image-Quest3S": "Image", "q3smodules-Quest3S.tar.gz": "q3smodules.tar.gz"}


def part(folder, name):
    new, old = folder / name, folder / OLD_NAMES.get(name, name)
    return old if old.is_file() and not new.is_file() else new

ON_DISK, IN_MEMORY = b"/var/lib/q2/", b"/run/q3set//"


def settings_in_memory(program):
    if ON_DISK not in program:
        raise ValueError("this program reads no settings")
    return program.replace(ON_DISK, IN_MEMORY)
