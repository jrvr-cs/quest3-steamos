# Adapted from Quest1-SteamOS/app/licences.py (MIT); see NOTICE.md.
#!/usr/bin/env python3
"""The licences of everything the app is made of, as one text (the app's Settings, "Licences"): each library with its licence, then
each licence's text once. From cargo's own description of the build. usage: licences.py > licences.txt"""
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def text(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read().replace("\r", "").strip()


def main():
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    host = subprocess.check_output(["rustc", "-vV"], text=True).split("host: ")[1].splitlines()[0]
    d = json.loads(subprocess.run(["cargo", "metadata", "--format-version", "1", "--locked", "--filter-platform", host], cwd=HERE, check=True, capture_output=True).stdout)
    own = set(d["workspace_members"])
    print(text(os.path.join(HERE, "THIRD_PARTY_NOTICES.txt")))
    print("\nDependency notices for the host build (including build and test dependencies):\n")
    seen = {}
    for p in sorted(d["packages"], key=lambda p: (p["name"], p["version"])):
        if p["id"] in own:
            continue
        print("%s %s: %s" % (p["name"], p["version"], p["license"] or "see its text"))
        folder = os.path.dirname(p["manifest_path"])
        for f in sorted(glob.glob(os.path.join(folder, "*"))):
            if os.path.isfile(f) and os.path.basename(f).upper().startswith(("LICENSE", "LICENCE", "COPYING", "COPYRIGHT", "NOTICE")):
                seen.setdefault(text(f), []).append(p["name"])
        licence_dir = os.path.join(folder, "LICENSES")
        for f in sorted(glob.glob(os.path.join(licence_dir, "**", "*"), recursive=True)):
            if os.path.isfile(f):
                seen.setdefault(text(f), []).append(p["name"])
    fonts = [(text(f), [os.path.basename(f)[:-8]]) for f in sorted(glob.glob(os.path.join(HERE, "assets", "fonts", "*-OFL.txt")))]
    for t, names in fonts + sorted(seen.items(), key=lambda x: x[1][0]):
        names = sorted(set(names))
        print("\n%s\n%s\n%s\n" % ("=" * 100, ", ".join(names[:40]) + (" and %d more" % (len(names) - 40) if len(names) > 40 else ""), "=" * 100))
        print(t)


if __name__ == "__main__":
    main()
