# SteamOS on the Meta Quest 3

[![Discord](https://img.shields.io/badge/Discord-Join-5865F2?logo=discord&logoColor=white)](https://discord.gg/ZnNxhRrPDj)
[![Target: Meta Quest 3](https://img.shields.io/badge/Target-Meta%20Quest%203-0467DF?logo=meta&logoColor=white)](docs/Quest3-Status.md)
[![Target: Meta Quest 3S](https://img.shields.io/badge/Target-Meta%20Quest%203S-0467DF?logo=meta&logoColor=white)](docs/Quest3S-Build.md)

> ### Made possible by [URFAVF3MBOY](https://github.com/URFAVF3MBOY)
>
> URFAVF3MBOY got SteamOS running on the Quest 2 in the first place. This project is based on [URFAVF3MBOY/quest2-steamos](https://github.com/URFAVF3MBOY/quest2-steamos) and would not exist without it. [Pubert-CS/quest2-steamos](https://github.com/Pubert-CS/quest2-steamos) continued from there for the Quest 2 and the Quest 3S, and this repository is based on its `3S` branch.

This runs the Steam Frame's ARM version of SteamOS on the Quest 3. It is not an emulator and not a streaming setup: the headset starts SteamOS, then SteamVR with Steam's VR interface. Head and controller tracking come from Meta's own tracking software, read from the headset's own partitions.

**Only for the Quest 3 (`eureka`)** with an unlocked bootloader, root access and Quest OS build 53145330037100520, because the tracking uses values of that build. Do not use it on any other headset. For the Quest 2, see the two projects above.

**Quest 3S (`panther`): for developers only.** Its files are here again, but the current ones have not been tried on a Quest 3S. The installer and the start image of the Quest 3 are not for it. How to build it: [docs/Quest3S-Build.md](docs/Quest3S-Build.md).

**It is early.** It was tried on one headset only. SteamOS runs from the headset's own storage there, with its start image loaded from a PC each time. Making that permanent, and going back to Quest OS from the backup, have not been tried on a real headset yet.

## What works

| Area | Status |
| --- | --- |
| SteamOS 0.5.12, its desktop, Steam | Works |
| Both screens, lenses, 90 Hz | Works |
| SteamVR, head tracking, Touch controllers | Works |
| Wi-Fi, speakers, headphone socket, microphones | Works. The microphone of a wired headset does not |
| Bluetooth | Works. SteamOS stopped once while headphones connected, cause unknown |
| Windows VR games | Gorilla Tag and Beat Saber run, below full speed |
| Quest games (`.apk` files) | Work, tried with three apps. See [Quest games](#quest-games) |
| Sleep, waking by putting the headset on | Works |
| Screenshots | Work |
| Recordings | Work. The video chip makes them, switched on by itself after each start. `record cpu` in the terminal goes back to the processor |
| Backup of Quest OS | Works |
| Passthrough | Not yet |

Details and open points: [docs/Quest3-Status.md](docs/Quest3-Status.md).

## Starting it

For Quest 3 RAM boot or backup, use the [standalone desktop app](app/README.md).
The `build-quest3-installer` workflow produces `quest3-steamos-app.exe` for
Windows and `Quest3-SteamOS-x86_64.AppImage` for Linux. Both include Python,
ADB and fastboot. Tagged releases download the model files during setup.
Quest 3S backup is experimental. Quest 3S SteamOS boot is unavailable in the app.

On Windows, `python quest3\installer.py` (needs `python -m pip install pillow zstandard`) opens a window that downloads and copies what is needed and starts SteamOS. It can also back up Quest OS and put SteamOS on the headset.

## Quest games

Apps and games made for the Quest run inside SteamOS through Lepton, Valve's own Android.

1. Install **Lepton Development** from your Steam library (under Tools).
2. Put the game's `.apk` file into the **Downloads** folder in SteamOS. If the game has `.obb` files, put them into the same folder.
3. Open the SteamVR menu, choose the page **Android apps** and press the game. The first start takes up to 5 minutes. **Stop** on the same page ends it.

In the terminal, `apk` lists the games, `apk start NAME` starts one and `apk stop` ends it.

| Kind of game | Status |
| --- | --- |
| Newer games (OpenXR) | Open Brush and the test app `hello_xr` run well |
| Older games (Meta's VrApi, OpenGL ES) | One tried: picture, hands, buttons and vibration work, at about 72 Hz. If the hands sit wrong in another game, `apk hands` corrects them for that game |
| Older games that use Vulkan | Not supported |
| Games with `.obb` files | Built in, not tried yet |
| Games that check for a purchase in Meta's store | Do not work. This project does not go around that check |

Only use games you are allowed to use. No games are in this repository.

## Safety rules

- **Back up Quest OS first** and copy the backup to a second drive. Putting SteamOS on the headset **erases the apps and data of Quest OS**.
- **Never use `fastboot flash`.** The installer writes only what it needs, compares it, and keeps everything else locked. What each button writes: [docs/Quest3-Status.md](docs/Quest3-Status.md).
- **Never let firmware updates run.** The port blocks them. An update of the headset's or a controller's firmware cannot be undone.

## Documentation

| File | What it covers |
| --- | --- |
| [docs/Quest3-Status.md](docs/Quest3-Status.md) | What works, building and starting by hand, what to do when it fails |
| [docs/Quest3-RAM-Test.md](docs/Quest3-RAM-Test.md) | Every test on the headset and what it showed |
| [docs/Quest3-Gap.md](docs/Quest3-Gap.md) | How the Quest 3 differs from the Quest 2 and 3S |
| [docs/Quest3S-Drivers.md](docs/Quest3S-Drivers.md) | The Quest 3S: drivers, kernel changes, tracking. The Quest 3 builds on it |
| [docs/Quest3S-Build.md](docs/Quest3S-Build.md), [docs/Quest3S-Acceptance.md](docs/Quest3S-Acceptance.md) | Building for the Quest 3S, and what worked there |
| [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) | How the shared parts fit together |
| [docs/PROTON.md](docs/PROTON.md), [docs/SETTINGS.md](docs/SETTINGS.md), [docs/SLEEP.md](docs/SLEEP.md) | Windows games, switches, sleep |
| [docs/HISTORY.md](docs/HISTORY.md) | How the port got here on the Quest 2 |

## What's in this repository

Many names still have `q2` or `q3s` in them. Those parts came from the other headsets and are used on the Quest 3.

| Folder | Contents |
| --- | --- |
| `quest3/` | The installer, the image builder, the start scripts and everything else made for the Quest 3. `quest3/base` has the base system and small programs from the port's old images, whose sources are in commit `e80e344` |
| `quest3s/` | The Quest 3S port. The Quest 3 uses parts of it |
| `image/` | The boot script, the SteamVR driver, the display layer and the tracker host |
| `tools/` | The menu in SteamVR (`q2apps`), the PC's side of the USB cable, tests |
| `config/`, `patches/`, `scripts/`, `kernel/ntsync/` | Kernel configuration and patches, patches for Mesa |
| `q2blit/` | Puts the desktop on the screen |
| `.github/workflows/` | Builds the kernel, the graphics driver, the programs and the installer |

## Contributing

Pull requests are welcome. Say what you tested and whether it was on a Quest 3 or only on a PC. Don't add files that belong to Valve or Meta, or anything with a headset's serial number or Wi-Fi details in it.

## Credits

### The original port: URFAVF3MBOY

**[URFAVF3MBOY](https://github.com/URFAVF3MBOY) created the [original SteamOS port for the Quest 2](https://github.com/URFAVF3MBOY/quest2-steamos)**, and the foundation of this project is their work: starting SteamOS on the headset, the display and lens correction, the GPU driver work, head and controller tracking through Meta's own software, SteamVR, sound, Wi-Fi, Bluetooth, and Windows games through Proton. All of their commits are kept in this repository's history, and their copyright is in the [license](LICENSE).

### Also used here

- Meta's [kernel source](https://github.com/facebookincubator/oculus-linux-kernel) (GPL-2.0).
- [Mesa](https://mesa3d.org) (Turnip, freedreno and zink; MIT), built for the boot image.
- cabextract and libmspack (LGPL-2.1), musl libc (MIT), fuse-overlayfs (GPL-3.0), shipped as prebuilt binaries.
- nicolas-riera's [Quest1-SteamOS](https://github.com/nicolas-riera/Quest1-SteamOS) (MIT): the Vulkan layer's render pass merge (`image/src/layer/q2rpmerge.c.inc`) is adapted from its `quest1_rpmerge.c`, and the Quest 3 installer reads Valve's update bundle with code from its installer (`quest3/bundle.py`).

SteamOS, SteamVR, Steam and Meta's tracking software belong to Valve and Meta. **None of them are in this repository.** SteamOS is downloaded from Valve's servers, and the tracking software is read from the headset's own partitions.

## Licenses

The project's own code (scripts, tools, the SteamVR driver, the Vulkan layer, the boot script) is MIT-licensed (`LICENSE`), and each third-party part keeps its own license. Kernel patches and `kernel/ntsync` are GPL-2.0 like the kernel.
