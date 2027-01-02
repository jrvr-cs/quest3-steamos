"""Test the distributed file in isolation. No network, display or headset needed."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def check(source):
    with tempfile.TemporaryDirectory(prefix="Quest app test ") as folder:
        root = Path(folder)
        exe = root / source.name
        shutil.copy2(source, exe)
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "COMSPEC"}}
        env.update(HOME=folder, USERPROFILE=folder, LOCALAPPDATA=folder,
                   XDG_CACHE_HOME=folder, XDG_DATA_HOME=folder, PATH=str(root / "empty"))
        args = [exe]
        if exe.suffix == ".AppImage":
            args.append("--appimage-extract-and-run")
        subprocess.run([*args, "--check-bundle"], cwd=root, env=env, check=True, timeout=120)


if __name__ == "__main__":
    check(Path(sys.argv[1]))
