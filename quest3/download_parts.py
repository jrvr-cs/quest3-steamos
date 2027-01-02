import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import setup_steps as setup
import valve
from paths import DATA, part

RELEASES = "https://github.com/jrvr-cs/quest3-steamos/releases/download"
FOLDERS = {"Quest3": DATA / "parts", "Quest3S": DATA.parent / "quest3s" / "parts"}


def download(headset, release, folder=None, fetch=valve.fetch, save=valve.save):
    folder = folder or FOLDERS[headset]
    address = f"{RELEASES}/{release}"
    listed = fetch(f"{address}/parts-{headset}.json")
    if listed is None:
        raise OSError(f"There is no published release {release} with files for the {headset}.")
    for name, checksum in json.loads(listed)["files"].items():
        if pathlib.PurePosixPath(name).name != name or "\\" in name or not checksum:
            raise OSError(f"The release lists a file that cannot be used: {name}")
        target = folder / name
        there = part(folder, name)
        if not there.is_file() or not setup.same(there, checksum):
            save(f"{address}/{name}", target, checksum=checksum)


if __name__ == "__main__":
    try:
        download(*sys.argv[1:3])
    except Exception as error:
        sys.exit(f"download failed: {error}")
