# Headless app backend

The Rust app starts `quest3/backend.py` through the helper interface in
[launch.rs](../app/src/launch.rs). Each operation has its own process and
communicates over standard input and output. The development and release
paths are described in the [app README](../app/README.md#backend-location).
`app/build.sh` embeds the helper and its runtime. The frozen entry point sets
`paths.DATA` to the writable Quest 3 folder before loading backend modules.
Shipped resources are read relative to their scripts in the runtime cache.

## Commands

```sh
python3 quest3/backend.py capabilities
python3 quest3/backend.py download-parts --model Quest3 --release vVERSION --destination /path/to/quest3artifacts
python3 quest3/backend.py download-parts --model Quest3S --release vVERSION --destination /path/to/quest3sartifacts
python3 quest3/backend.py prepare --model Quest3
python3 quest3/backend.py backup --model Quest3 --destination /path/to/backups
python3 quest3/backend.py backup --model Quest3S --destination /path/to/backups
python3 quest3/backend.py boot --model Quest3
```

`capabilities` imports no operational backend modules and accesses neither the
network nor a headset. It reports supported operations and marks Quest 3S
backup experimental. Quest 3S preparation and SteamOS boot are rejected: the
local experimental tools are not an integrated installer pipeline. No command
exposes permanent installation, restoration, partition writes or flashing.

`download-parts` delegates to the release downloader and its checksum checks.
Without `--destination` it uses the same model-specific parts directory
as setup, `quest3/parts` or `quest3s/parts` under the data directory. An explicit destination exports
the release files to another directory. This command does not import Actions ZIPs.

`prepare` runs the existing preparation steps in order, skips ready steps, and
verifies each completed step. It can download Android tools and SteamOS, collect
Quest 3 firmware/tracking/sound files, and assemble the RAM image. Those operations
retain the existing model, root, OS-build and battery checks.

`backup` uses the existing backup workflow and its confirmation, storage locking
and integrity checks. The destination is a parent folder: the workflow creates
timestamped backup folders beneath it and checks the free space on that drive.
The installation state stays in its original location. Quest 3S backup is untested on real hardware and there is no
Quest 3S restore operation. Selecting a model narrows discovery to that model;
it cannot silently back up a different connected model.

`boot` requires preparation to be complete and calls the existing confirmed
Quest 3 RAM-boot workflow. The process stays running to serve the PC disk for
the headset; it is not a short-lived launch command. The packaged helper also runs
the PC remote window in a child process with the included Tk and Pillow.
Its private `--run` entry point accepts only the bundled `window.py`.

## Protocol v1

One command runs per process. Stdout carries UTF-8 JSON Lines, with `protocol: 1`
on every event. Legacy printed diagnostics and tracebacks go to stderr. Help
(`--help`) is human-readable text and is not part of the machine protocol.

Events are `started`, `capabilities`, `step`, `message`, `progress`,
`confirmation`, `running`, `complete`, `error`, and `cancelled`. Step status is `running`
or `ready`; progress contains `step`, `completed` and `total` byte counts.
`complete` means the command returned successfully, not that every hardware
feature has passed acceptance testing. An error is terminal and never followed
by `complete`. Exit status is 0 for success, 1 for failure, and 130 for cancellation.

When the existing workflow asks for confirmation, the backend emits:

```json
{"protocol":1,"event":"confirmation","id":1,"message":"Start SteamOS now?"}
```

The caller displays the full message and writes exactly one JSON line to stdin:

```json
{"event":"confirm","id":1,"accepted":true}
```

Use `false` to decline. IDs increase within a process; missing, malformed,
mismatched or non-boolean answers fail closed. There is no `--yes` override.
Keep stdin open for later confirmations. The command waits for a response;
there is no timeout that approves a confirmation automatically.

The app sets `Q3S_SELECTED_SERIAL` for the operation. ADB and fastboot discovery
reject a different serial or multiple ready devices. An explicit absolute ADB
path is forwarded through `Q3S_ADB`. The backend repeats its own device checks.

With `Q3S_BACKEND_CONTROL=1` the app keeps the input pipe open and can send
`{"event":"cancel"}` even outside a prompt. EOF requests cancellation too.
Downloads and backups check the stop flag between units of work. An in-flight
device command or network request may need to return first. During RAM boot,
`running` signals that the PC disk session has opened. Cancellation interrupts
the initial USB wait or asks the active session to shut down and flush its disk.
A disconnected device invalidates a pending confirmation. The app keeps the
setup page open until the helper exits and requires both a successful terminal
event and a successful exit status before reporting completion.

Tests use temporary folders, fake callbacks and mocked operations; no headset
or network is needed:

```sh
python3 -m unittest discover -s quest3 -p test_backend.py
```
