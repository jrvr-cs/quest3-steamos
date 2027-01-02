from pathlib import Path

# The native package sets this before loading the installer modules.
DATA = Path(__file__).resolve().parent

ON_DISK, IN_MEMORY = b"/var/lib/q2/", b"/run/q3set//"


def settings_in_memory(program):
    if ON_DISK not in program:
        raise ValueError("this program reads no settings")
    return program.replace(ON_DISK, IN_MEMORY)
