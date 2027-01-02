import ast
import hashlib
import pathlib
import subprocess
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = {"parts", "firmware", "steamos", "tracking", "sound", "logs", "backups", "platform-tools", "__pycache__", "src"}
MORE = ["LICENSE"]


def files():
    listed = subprocess.run(["git", "ls-files", "-z", "quest3", "quest3s", "config", "tools", "image/src", "image/prebuilt", *MORE], cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
    chosen = [name for name in listed if name and not (name.startswith("quest3/") and (name.split("/")[1] in DATA or pathlib.PurePosixPath(name).name.startswith("test_")))]
    return sorted({*chosen, *(["quest3/parts.json"] if (HERE / "parts.json").is_file() else [])})


def imports(names):
    found = set()
    for name in names:
        if name.endswith(".py") and name.split("/")[0] in ("quest3", "quest3s", "tools"):
            for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    found |= {item.name for item in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    found.add(node.module)
    known = set(sys.stdlib_module_names)
    return sorted({name for name in found if name.split(".")[0] in known} | {"PIL.Image", "PIL.ImageTk", "zstandard", "tkinter.messagebox", "tkinter.simpledialog", "tkinter.ttk", "encodings.idna"})


def pack(target):
    chosen, version = files(), hashlib.sha256()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in chosen:
            data = (ROOT / name).read_bytes()
            version.update(name.encode() + hashlib.sha256(data).digest())
            archive.writestr(name, data)
        archive.writestr("version", version.hexdigest())
    return chosen


def main():
    target = pathlib.Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    chosen = pack(target / "app.zip")
    hidden = [f"--hidden-import={name}" for name in imports(chosen)]
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--noconfirm", "--name", "Quest3-SteamOS", "--distpath", str(target), "--workpath", str(target / "work"), "--specpath", str(target),
                    "--add-data", f"{(target / 'app.zip').resolve()}{';' if sys.platform == 'win32' else ':'}.", *hidden, str(HERE / "installer_exe.py")], check=True)


if __name__ == "__main__":
    main()
