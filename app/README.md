# Quest3-SteamOS desktop app

The Rust and Slint app runs the [headless installer backend](../docs/Backend.md)
through a private process. On Quest 3 it can prepare SteamOS, back up Quest OS
and start a PC-backed RAM session. Quest 3S supports release downloads and an
**experimental backup** that has not been tested on real hardware. The app
cannot restore a 3S backup or install SteamOS permanently.

**Normal launches use live ADB device detection.** Connect a Quest 3 or Quest 3S
with USB debugging enabled, then choose “Connect headset.” The app updates
automatically as devices connect, disconnect, go offline, or wait for USB
debugging permission. It recognizes both headsets by their upstream device
codes, `eureka` for Quest 3 and `panther` for Quest 3S, plus a Quest model
name (`panther` is also used by a phone), and keeps selection attached to
device identity when rows move.

After device selection, Continue opens Connection details and runs two
read-only ADB checks against that selected headset:

| Check | Command | Ready when |
| --- | --- | --- |
| Root access | `su -c id` | output contains `uid=0` |
| Bootloader | `getprop ro.boot.flash.locked` | `0` (unlocked) |

Both checks must pass. Changing the selected device or disconnecting it
invalidates the results. Continue opens setup and queries the backend for
available commands. Preview mode uses sample data and starts neither the ADB
monitor nor the backend.

### Setup

A release build from a clean version tag checks that release's files on
`jrvr-cs/quest3-steamos` when setup opens. The actions remain disabled if that
download fails. Use **Check release files** to retry. Development builds use
local components in `quest3/parts/` or `quest3s/parts/` under the data directory
and skip the automatic release download. **Prepare** can still retrieve SteamOS
from Valve. The app reads device-specific firmware from the user's headset.

For a backup, enter an absolute folder path. The default is
`Documents/Quest3-SteamOS/Backups` under your home directory. Keep the actual
backup folder when moving machines. The older Python installer looks for
backups under `quest3/backups` by default.

**Open the Quest 3 installer** starts the full installer in its own window. It puts
SteamOS on a Quest 3 and brings Quest OS back. The app looks for
`Quest3-SteamOS.exe` in its own folder, then for `quest3/installer.py` in the project.

The app has its own data folder. It does not know about SteamOS that another copy put
on the headset, so it asks before a RAM boot. Use the copy that did it instead.

Files with the names from before this version (`Image`, `modules.tar.gz`,
`q2gl.tar.gz`, `q3smodules.tar.gz`) still work in the parts folders.

For a Quest 3 RAM boot, choose **Prepare**, then **Start SteamOS**. Review
the full confirmation in the app. Keep the app and USB cable connected while
SteamOS uses the PC disk. **End SteamOS session** asks the disk server to shut
down. During other work **Stop** requests cancellation at the next checkpoint.

### Backend location

Builds from `app/build.sh` embed the Python interpreter, backend scripts,
Pillow, Tk, zstandard, RAM-image resources, ADB and fastboot. Distribute just
`app/dist/Quest3-SteamOS-x86_64.AppImage` on Linux or
`app/dist/quest3-steamos-app.exe` on Windows. Users need no checkout, Python
installation or separate Android platform-tools. The OS still needs USB access
and a compatible desktop environment. Setup still downloads OS and release files.

The app unpacks its runtime once per bundle into a versioned user cache.
The default cache is `$XDG_CACHE_HOME/quest3-steamos/runtime` (usually
`~/.cache/quest3-steamos/runtime`) or `%LOCALAPPDATA%\quest3-steamos\runtime`.
Close the app and its sessions before clearing cached versions. Persistent
data, including parts, firmware, disk changes and logs, lives separately:

- Linux uses `$XDG_DATA_HOME/quest3-steamos` or `~/.local/share/quest3-steamos`.
- Windows uses `%LOCALAPPDATA%\Quest3-SteamOS`.
- Set `Q3S_DATA_DIR` to an absolute directory to choose a different drive.
  Keep the same path between runs. Backups use the destination selected in the UI.

Plain Cargo builds retain the development workflow. They look for
`backend/quest3-backend` (Windows adds `.exe`) beside the executable.
Untagged builds can use an absolute `Q3S_BACKEND` path. Debug builds also
support running `quest3/backend.py` from the checkout with system Python.
In that mode the checkout is the data directory.

## Run

Requires Rust 1.95 or newer and the platform build tools. Linux additionally needs
`pkg-config` and Fontconfig development headers (`libfontconfig1-dev` on Debian).

```sh
cd app
cargo run --locked
cargo run --locked -- --check-adb
cargo run --locked -- --preview --page installing --theme dark
cargo run --locked -- --list-pages
```

`--reduced-motion` disables page animations. `SLINT_BACKEND=winit-software`
selects the software renderer when GPU rendering is unavailable.

## ADB connection

Use the same OS/environment where `adb devices -l` sees your headset. The app
first queries the existing ADB server at `127.0.0.1:5037`, using the read-only
`host:devices-l` request adapted from Quest1-SteamOS. If no local server answers,
it tries a bounded `adb start-server` using the bundled tool. The
`--adb` option takes precedence over `Q3S_ADB`, which takes precedence over
the bundle. Plain Cargo builds fall back to the system PATH.

```sh
./app/dist/quest3-steamos-app --check-adb
./app/dist/quest3-steamos-app --adb /path/to/platform-tools/adb
```

`Q3S_ADB` can also specify the ADB executable. A non-default, already reachable
server can be selected with `ADB_SERVER_SOCKET=tcp:IP:PORT`; `localhost` is accepted.
`ANDROID_ADB_SERVER_ADDRESS` and `ANDROID_ADB_SERVER_PORT` are also recognized.
The `--check-adb` output reports device models/states and counts without serials.

Windows ADB and Linux ADB inside WSL can see different USB devices and servers.
Setting `--adb` chooses the launcher; it does not forward USB or share servers
between Windows and WSL. Run the app alongside the working ADB environment.

## Structure

| Path | Purpose |
| --- | --- |
| `ui/theme.slint` | Shared colors, typography, light/dark modes, easing |
| `ui/widgets.slint` | Buttons, cards, fields, progress bars and other primitives |
| `ui/app.slint` | Typed state and callback contract between Rust and Slint |
| `ui/setup.slint` | Setup, backup, confirmation, progress and error views |
| `ui/headset.slint` | Headset, updates, backup/restore and help views |
| `ui/bars.slint` | Window controls, steps, tabs and settings |
| `ui/main.slint` | Window shell, alternating page transitions and preview selector |
| `src/gui.rs` | Shared UI callbacks and sample data for preview mode |
| `src/adb.rs` | ADB inventory, selected-device root/bootloader-unlock checks and bounded server startup |
| `src/connection.rs` | Background monitor, device selection and asynchronous root/bootloader checks |
| `src/install.rs` | Supported backend operations |
| `src/launch.rs` | Helper discovery, process lifetime and JSON Lines protocol |
| `src/parts.rs` | Setup actions, confirmations, session control and progress |
| `lang/en.json` | English strings; add `lang/<code>.json` to register a language |
| `build.rs` | Validates catalogs and compiles strings and Slint into the binary |
| `assets/fonts/` | Figtree and JetBrains Mono plus their original licenses |

## Build and inspect

Use **Actions → build-desktop-app → Run workflow** for native Linux and
Windows builds. Each job uploads the single tested executable. On Linux,
run `chmod +x Quest3-SteamOS-x86_64.AppImage` after extracting the Actions ZIP.
Choose a clean version tag with published model files for automatic downloads.

Use **Actions → build-quest3-installer** to prepare a draft. It calls the same
desktop workflow. Leave `release` empty to build and test only. With a version
such as `v0.2.0`, it collects the model files and checksum manifests and
attaches them alongside both executables to a draft. Select the commit to
release. An existing tag must match that commit. For a new version, each
runner creates a local tag so the app knows which release to download from.
The workflow leaves publication to the maintainer.

For local builds, run these commands from the repository root.

```sh
cargo fetch --locked --manifest-path app/Cargo.toml
app/build.sh --binary-only       # self-contained native executable, no AppImage
app/build.sh                     # Linux x86_64 executable and AppImage
app/build.sh --debug             # faster development AppImage
cargo test --locked --manifest-path app/Cargo.toml
cargo run --locked --manifest-path app/Cargo.toml --example gallery -- app/dist/gallery 1280 800
```

The gallery renders every preview screen and synthetic live-connection states
in light and dark mode without a display or USB device. It also accepts a narrow window size, such as `480 800`.

Run the build from a Git checkout on Linux x86_64 or in Git Bash on Windows
x86_64 with native Rust and Python. Supply Python 3.11–3.14 with Tk, venv and
pip. Use `PYTHON` to select an interpreter. The first build needs network access.
The build creates an isolated environment under `.build/`, installs
`requirements-build.txt`, freezes the helper, verifies the pinned Android tools,
then embeds the archive during Cargo compilation. Linux AppImage packaging also
needs `curl` and `sha256sum`. Downloads are cached under `.build/`.

Each build copies its output into a temporary directory and runs
`--check-bundle` with an empty search path. The check loads the real backend,
reads image resources, tests both Android tools and validates the capabilities
protocol for both models. It needs no USB device or network. To rerun it:

```sh
python3 app/check_bundle.py app/dist/Quest3-SteamOS-x86_64.AppImage
```

## Licensing and origin

See [NOTICE.md](NOTICE.md) for the exact upstream revision and local changes,
[LICENSE](LICENSE) for the original MIT notice, and
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) for the toolkit and font terms.
Settings → Licences includes Slint's `AboutSlint` attribution widget. The desktop
app uses Slint's Royalty-free License 2.0; that grant does not cover embedded use.
The build additionally bundles the dependency notices generated by `licences.py`.

Upstream's proprietary headset photo, boot animation, sound, films, game covers,
firmware and installation engine are excluded. The welcome/device illustrations
use the generic headset icon that ships with the shared UI.
