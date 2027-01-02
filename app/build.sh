#!/bin/sh
# Adapted from Quest1-SteamOS/app/build.sh (MIT); see NOTICE.md.
# Builds the native executable, then a Linux x86_64 AppImage.
set -eu
cd "$(dirname "$0")"
PROFILE=release
BINARY_ONLY=0
for arg in "$@"; do
    case "$arg" in
        --debug) PROFILE=debug ;;
        --binary-only) BINARY_ONLY=1 ;;
        *) echo "Usage: app/build.sh [--debug] [--binary-only]" >&2; exit 2 ;;
    esac
done
BUILD=$(cd .. && pwd)/.build
PYTHON=${PYTHON:-}
EXE=quest3-steamos-app
case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) PYTHON=${PYTHON:-python3}; VENV=$BUILD/app-python/bin/python ;;
    MINGW*-x86_64|MSYS*-x86_64) PYTHON=${PYTHON:-python}; VENV=$BUILD/app-python-win/Scripts/python.exe; EXE=$EXE.exe ;;
    *) PYTHON=${PYTHON:-python3}; VENV=; echo "Building only the UI. Bundling requires Linux or Windows x86_64." >&2 ;;
esac
unset Q3S_BUNDLE_SHA256
if [ -n "$VENV" ]; then
    if [ ! -f "$VENV" ]; then
        "$PYTHON" -m venv "$(dirname "$(dirname "$VENV")")"
    fi
    "$VENV" -m pip install --cache-dir "$BUILD/pip" --disable-pip-version-check --quiet -r requirements-build.txt
    Q3S_BUNDLE_SHA256=$("$VENV" package_backend.py)
    export Q3S_BUNDLE_SHA256
fi
if [ "$PROFILE" = release ]; then
    cargo build --release --locked
else
    cargo build --locked
fi
TARGET=$(cargo metadata --no-deps --format-version 1 --locked | "$PYTHON" -c 'import json,pathlib,sys; sys.stdout.write(pathlib.Path(json.load(sys.stdin)["target_directory"]).as_posix())')
mkdir -p dist
"$PYTHON" licences.py > dist/licences.txt
install -m755 "$TARGET/$PROFILE/$EXE" "dist/$EXE"
if [ "$(uname -s)" = Linux ] && command -v strip >/dev/null 2>&1; then
    strip --strip-debug "dist/$EXE"
fi
if [ -n "$VENV" ]; then "$PYTHON" check_bundle.py "dist/$EXE"; fi
if [ "$BINARY_ONLY" = 1 ]; then exit 0; fi
if [ "$(uname -s)" != Linux ] || [ "$(uname -m)" != x86_64 ]; then
    echo "Native executable: app/dist/$EXE. AppImage packaging requires Linux x86_64."
    exit 0
fi

# Pin and verify the same AppImage tooling as upstream; never fetch device payloads.
TOOL=1.9.1
TOOLSUM=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
RT=20251108
RTSUM=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT HUP INT TERM
fetch() {
    if [ ! -f "$1" ]; then
        curl -fsSL --retry 3 -o "$WORK/download" "$3"
        printf '%s  %s\n' "$2" "$WORK/download" | sha256sum -c -
        mv "$WORK/download" "$1"
    fi
    printf '%s  %s\n' "$2" "$1" | sha256sum -c -
    cp "$1" "$WORK/$4"
}
fetch "../.build/appimagetool-$TOOL" "$TOOLSUM" "https://github.com/AppImage/appimagetool/releases/download/$TOOL/appimagetool-x86_64.AppImage" tool
fetch "../.build/runtime-$RT" "$RTSUM" "https://github.com/AppImage/type2-runtime/releases/download/$RT/runtime-x86_64" runtime
chmod +x "$WORK/tool"
APPDIR="$WORK/AppDir"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/doc/quest3-steamos-app"
install -m755 "dist/$EXE" "$APPDIR/usr/bin/quest3-steamos-app"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
APPDIR=${0%/*}
exec "$APPDIR/usr/bin/quest3-steamos-app" "$@"
EOF
chmod +x "$APPDIR/AppRun"
cp ui/icons/headset.svg "$APPDIR/quest3-steamos-app.svg"
cp LICENSE NOTICE.md THIRD_PARTY_NOTICES.txt dist/licences.txt "$APPDIR/usr/share/doc/quest3-steamos-app/"
cat > "$APPDIR/quest3-steamos-app.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Quest3-SteamOS
Comment=Quest3-SteamOS desktop interface and ADB device detection
Exec=quest3-steamos-app
Icon=quest3-steamos-app
Categories=Utility;
Terminal=false
EOF
ARCH=x86_64 "$WORK/tool" --appimage-extract-and-run --no-appstream --runtime-file "$WORK/runtime" "$APPDIR" dist/Quest3-SteamOS-x86_64.AppImage
"$PYTHON" check_bundle.py dist/Quest3-SteamOS-x86_64.AppImage
echo "Built app/dist/Quest3-SteamOS-x86_64.AppImage"
