# Quest3-SteamOS desktop app

**This app cannot install SteamOS yet.** It only detects a connected headset
over ADB and checks its root access and bootloader lock state; it has no
installer backend. For the project's actual, working installer, see
[`quest3/`](../quest3/) (`python quest3/installer.py`, see the repository
[README](../README.md)).

Native Rust + Slint 1.19.1 UI, adapted from Quest1-SteamOS. The same shared
theme, widgets, transitions and responsive page layouts are used for setup,
progress, recovery, settings, and headset management.

**Normal launches use live ADB device detection.** Connect a Quest 3 or Quest 3S
with USB debugging enabled, then choose “Connect headset.” The app updates
automatically as devices connect, disconnect, go offline, or wait for USB
debugging permission. It recognizes both headsets by their upstream device
codes, `eureka` for Quest 3 and `panther` for Quest 3S, plus a Quest model
name (`panther` is also used by a phone), and keeps selection attached to
device identity when rows move. Detection only; this repository targets the
Quest 3S is for developers only (see the repository README): the app can fetch
its files, but installs nothing on it.

After device selection, Continue opens Connection details and runs two
read-only ADB checks against that selected headset:

| Check | Command | Ready when |
| --- | --- | --- |
| Root access | `su -c id` | output contains `uid=0` |
| Bootloader | `getprop ro.boot.flash.locked` | `0` (unlocked) |

Continuing to the planned pipeline needs both: root access and an unlocked
bootloader. Either missing, or a read failure, shows an error and blocks
Continue; retrying re-runs both checks, and changing devices or disconnecting
invalidates earlier results. Installation and device management are not
implemented. Neither check writes to the device, flashes anything, or invokes
the existing Python scripts; passing both lets Continue show the planned
pipeline on the Installing page (below), and does not unblock the installer
backend check above, which stays "Not connected." Use `--preview` for the
separate sample-data page gallery; that mode never starts the ADB monitor.

### Release files

A release build of a clean `v*` tag downloads that tag's files from the
published release of the same name on `jrvr-cs/quest3-steamos` when you reach
the Installing page, and checks them (`quest3/download_parts.py`). Quest 3 files
go to `quest3/parts/`, Quest 3S files to `quest3s/parts/`. Other builds download
nothing.

### Planned pipeline (nothing is written to the headset)

A rooted, bootloader-unlocked headset's Installing page lists what `src/install.rs`
currently has to say about an install pipeline: nothing yet, for either
headset. Each shows a single placeholder line pointing to `quest3/` as this
project's real, working installer instead. The pipeline itself assembles and
writes nothing.

For a Quest 3 specifically, the Installing page also has an "Open the Quest 3
installer" button (`src/launch.rs`). It hands off to the existing,
working `quest3/installer.py` by starting it as its own separate window —
this app does not drive its steps, parse its output, or touch the headset
itself. If it stops with an error right after the start, the app says so. In the
installer, press "Prepare", then "Back up Quest OS" before anything that writes
to the headset. There is no such button for a Quest 3S:
`quest3/installer.py` only supports the Quest 3.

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
it tries a bounded `adb start-server` using your installed platform-tools. It
does not replace a running server or download another ADB version.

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
| `src/install.rs` | Planned install pipeline stages shown on the Installing page; describes, never runs |
| `src/launch.rs` | Quest 3 only: starts `quest3/installer.py` as its own window |
| `lang/en.json` | English strings; add `lang/<code>.json` to register a language |
| `build.rs` | Validates catalogs and compiles strings and Slint into the binary |
| `assets/fonts/` | Figtree and JetBrains Mono plus their original licenses |

## Build and inspect

```sh
cargo fetch --locked --manifest-path app/Cargo.toml
app/build.sh --binary-only       # release executable and dependency notices
app/build.sh                     # Linux x86_64 executable and AppImage
app/build.sh --debug             # faster development AppImage
cargo test --locked --manifest-path app/Cargo.toml
cargo run --locked --manifest-path app/Cargo.toml --example gallery -- app/dist/gallery 1280 800
```

The gallery renders every preview screen and synthetic live-connection states
in light and dark mode without a display or USB device. It also accepts a narrow window size, such as `480 800`.

AppImage packaging needs `curl`, Python 3, `sha256sum` and network access for
checksum-pinned AppImage tools. Output goes to `app/dist/`. Building for Windows
with its Rust toolchain produces a native `.exe`; macOS produces a native binary.
Windows and macOS packaging are not yet configured or verified.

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
