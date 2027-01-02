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
if [ "$PROFILE" = release ]; then
    cargo build --release --locked
else
    cargo build --locked
fi
TARGET=$(cargo metadata --no-deps --format-version 1 --locked | python3 -c 'import json,sys; print(json.load(sys.stdin)["target_directory"])')
mkdir -p dist
python3 licences.py > dist/licences.txt
case "$(uname -s)" in
    Linux) EXE=quest3-steamos-app ;;
    *) EXE=quest3-steamos-app.exe; [ -f "$TARGET/$PROFILE/$EXE" ] || EXE=quest3-steamos-app ;;
esac
install -m755 "$TARGET/$PROFILE/$EXE" "dist/$EXE"
if [ "$(uname -s)" = Linux ] && command -v strip >/dev/null 2>&1; then
    strip --strip-debug "dist/$EXE"
fi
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
curl -fsSL --retry 3 -o "$WORK/tool" "https://github.com/AppImage/appimagetool/releases/download/$TOOL/appimagetool-x86_64.AppImage"
curl -fsSL --retry 3 -o "$WORK/runtime" "https://github.com/AppImage/type2-runtime/releases/download/$RT/runtime-x86_64"
printf '%s  %s\n' "$TOOLSUM" "$WORK/tool" "$RTSUM" "$WORK/runtime" | sha256sum -c -
chmod +x "$WORK/tool"
APPDIR="$WORK/AppDir"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/doc/quest3-steamos-app"
install -m755 "dist/$EXE" "$APPDIR/usr/bin/quest3-steamos-app"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
APPDIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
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
echo "Built app/dist/Quest3-SteamOS-x86_64.AppImage"
