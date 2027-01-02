# Quest 3: status, commands, what to do when it fails

Updated 2027-01-01.

## Bring-up status

| Part | State |
| --- | --- |
| Kernel, drivers, USB | Works (test 1) |
| Display, both panels, 90 Hz | Works (test 2) |
| Lenses | Works (tests 3 and 4) |
| Graphics chip | Works (test 5) |
| SteamOS 0.5.12 starts | Works (test 6) |
| SteamOS's desktop | Works (test 7) |
| Mouse and keyboard through the PC | Works (test 7) |
| Wi-Fi, Steam on the desktop | Works (test 8) |
| Sound from the speakers | Works. Up to 40 % in peaks with the average power held at the old limit (test 41). Headphone socket and microphones work (test 43) |
| Charging with what the PC gives | Works, 500 mA (test 19). SteamVR takes more than that |
| Bluetooth | Headphones paired and played (test 22), SteamOS stopped once when they were connected again after a restart (test 23), not in test 24. In Steam's settings only while SteamVR runs, `bt` in the terminal always |
| Recentering, floor | Work (test 23) |
| Lost cable | SteamOS waits up to 5 minutes and goes on (test 27) |
| Windows games | Gorilla Tag runs online with the right picture (test 29), below 90 pictures a second. Sound and sticks work (tests 29 and 31). It makes 30 to 46 pictures a second, 41 to 43 on average since its main thread has a core of its own (test 54), SteamVR fills in the rest. The game's main thread is the limit, not the graphics chip (test 32). Head tracking keeps its memory while a game loads (test 34). Beat Saber runs with the right picture, at 45 to 64 pictures a second. Tracking glitched there at times, cause not known (test 54). 72 Hz for the screens is to be tested (test 40). No microphone yet, others do not hear you |
| Installer for Windows | Works from the repository (test 19), the single program was not tried with a headset yet |
| SteamVR's picture, without head tracking | Works at 90 Hz (test 11). Lenses, edges and colours not judged yet |
| Head tracking, tracking cameras | Works (test 17) |
| Controllers, lasers | Work (test 18) |
| Steam's pictures | Complete in test 15, no errors in that run |
| Backup of Quest OS from the installer | Works: 25 GB in 7 minutes (test 47) |
| SteamOS on the headset's own storage | Copied with the installer and started without a cable on 2026-12-31, not made permanent yet |
| SteamVR by itself | Works (test 50) |
| Sleep: both screens black, both eyes back | Works (test 51) |
| Waking by picking it up | Works, seen once, after 8 minutes of sleep (test 51). It has to lie still for 10 s first |
| Waking by putting it on (wear sensor) | Works (test 51). After longer sleeps the world drifted for a while. Not seen after 167 s of sleep on 2027-01-01, once the display layer's count of the refreshes was corrected and built |
| Sound after a sleep | Was gone after a sleep of 145 s (test 51). Waking now checks that it is on again, not tried yet |
| X and Y on the left controller | Work in Gorilla Tag, before and after sleep (test 53) |
| Recording in Steam | Works. On the video chip all 4095 pictures of 3840x2160 were encoded there, much smoother than on the processor (test 54). Switched on with `record chip`, now also by itself after each start (tried). Colours and brightness are right since `recorder.so` names the brightness range. Since `steamos-recording` has Steam record 1920x1080 they play smoothly with the sound in sync. With 60 pictures a second playback speeds up at times, because Steam's player falls behind; with 30 it plays well (tried), so 30 is now the preset for everybody who has not chosen another value. 3840x2160 was too much for the processor, and the height limit in Steam's menu alone gives a stretched 3840x1080 |
| Streaming VR games from a PC | The decoder passes its tests on the headset, also with a change of size. The PC's picture arrives in the right colours, over the USB cable too. The headset and the PC share one menu. The PC sends 10-bit video, which the bridge turns into 8 bits in about 2 ms a picture; the colours are right. Not smooth yet: 10 to 20 % of the pictures arrive but are not shown, because SteamVR in the headset switches between two refreshes. Waiting, planning ahead, our display layer in the client, a later end of SteamVR's wait and another moment for "picture finished" did not help. It also froze a few times in Gorilla Tag, because the PC sent no new picture for up to 0.8 s while the game started (measured). Over the cable it can get worse when the headset connects only as USB 2, for example in a USB 2 port of the PC; `stream on` says which it is. Over USB 3 the small stutter stays; its cause is SteamVR's late second drawing. Without it no picture is lost (0 of 2840, before 507 of 2932), and since 2027-01-01 the colours are right with it too: no picture lost in 92 s. Still not playable: the world can freeze when connecting, cause open, and the cable connection broke off once for about 7 s. Set aside on 2027-01-01. The headset stays awake during a stream while the head moves. Switched on with `stream on` |
| Quest games (Android apps) | Everything for it is in the image: Valve's Lepton, a graphics driver for Android, the link to SteamVR and the command `apk`. The test app `hello_xr` runs at 72 Hz, head and hands work. Open Brush runs very smoothly and looks right since foveation is off for apps. For games made for Meta's old VR system (VrApi) there is a translator to OpenXR, for OpenGL ES only: one game tried, and picture, hands, buttons and vibration work at about 72 Hz. The page "Android apps" in the SteamVR menu lists, starts and stops them without commands. Not tried yet: a game with extra data files (OBB) |
| Starting SteamVR a second time | Black screens and no tracking when it fell asleep meanwhile. Fixed, not tried yet |
| Sleeping by itself, 60 s after it was taken off | Works (test 51). Off: `echo 0 \| sudo tee /var/lib/q3s/autosleep` |
| Quick return of the PC after a replug | Works, the PC window too (test 51) |

The tests are described in [Quest3-RAM-Test.md](Quest3-RAM-Test.md), the differences to the Quest 3S in [Quest3-Gap.md](Quest3-Gap.md).

## With the installer

The `build-quest3-installer` workflow builds the standalone [desktop app](../app/README.md)
for Windows (`quest3-steamos-app.exe`) and Linux (`Quest3-SteamOS-x86_64.AppImage`).
It supports Quest 3 setup, backup and RAM boot. Python and Android tools are bundled.

The instructions below describe the legacy Python installer. Run
`python -m pip install pillow zstandard`, then `python quest3\installer.py`.
Only the buttons described in "SteamOS on the headset" can write to the headset.

In Quest OS it asks for an unlocked bootloader, root access (`su -c id`, which only reads), this Quest OS build and a charged battery before it goes on. Once SteamOS is on the headset, these are not asked again.

**Back up Quest OS** in the same window starts `quest3/backup.img` from memory and copies every partition to `quest3/backups/quest-os-<date>` on the PC: Quest OS, apps, data. It only reads. Empty parts are skipped, the rest is packed, each piece has a checksum, and the whole backup is read again at the end. `python quest3\\backup.py --check` compares it again later.

What the backup can bring back, once the installer can write it: Quest OS always, because SteamOS does not touch the partition it is in (`super`). Apps and data as long as Quest OS has not started in between: it makes a new key for an empty headset, and the old data cannot be read with that.

## Build and start by hand, from RAM

| Step | Command |
| --- | --- |
| Kernel | GitHub workflow `build-quest3-kernel`, unpack its artifact into `quest3/parts` |
| Mesa | GitHub workflow `build-mesa-gl` with `4e1e46921e19f071437d67caaeaa0aa91da8a536`, put `q2gl-Quest3.tar.gz` into `quest3/parts` |
| Graphics and Wi-Fi firmware, from the headset in Quest OS | `python quest3\firmware.py` |
| Meta's tracking files, from the headset in Quest OS | `python quest3\tracking.py` |
| Sound files, from the headset in Quest OS | `python quest3\sound.py` |
| Image | `python quest3\image.py --steamos` |
| Into the bootloader | `adb reboot bootloader` |
| Start | `python quest3\steamos.py`. It runs `fastboot boot quest3\steamos.img` after you type `yes` |
| Stop | `off` in SteamOS's terminal. If that does not work: Ctrl+C in that window, or hold Power for 10 seconds. The headset starts Quest OS again |

## When it fails

| What you see | Where to look |
| --- | --- |
| No blue light within a minute | The kernel did not start. Hold Power for 10 seconds |
| Red light | No USB. Another cable or port |
| "Waiting for SteamOS's disk" stays | `steamos.py` does not reach the headset: is the window open, does Windows show a new network link? |
| "SteamOS's disk cannot be changed" | Lines with `btrfstune` in `kernel.log` |
| "SteamOS did not start" | The line below it, and `q3s-init: ERROR` in `kernel.log` |
| The cross stays and no desktop comes | `q3s-desk` and `q3s-kms` in `kernel.log` |
| Black, light still green | `q3s-display` and `q3s-gpuwarp` in `kernel.log`, and the part after `quest3-status: ==` |
| No Wi-Fi | `quest3-wifi`, `cnss` and `wlan` in `kernel.log` |
| No Steam | `q3s-steam` in `kernel.log` |
| The picture does not follow the head | `quest3-tracking` in `kernel.log`. Off: `touch /var/lib/quest3/notracking` in SteamOS |
| The world moves when the head turns | `vr steady 1`, `2` or `off` (tests 41 and 42), then `vr ahead`, see tests 16 and 17 |
| No Bluetooth | `quest3-bluetooth` in `kernel.log`. Off: `touch /var/lib/quest3/nobluetooth` in SteamOS |
| The battery drains fast | `quest3-power` in `kernel.log` |
| No sound | `quest3-sound` in `kernel.log`. Off: `touch /var/lib/quest3/nosound` in SteamOS |
| No SteamVR | `q3s-vr` in `kernel.log`, and the part after `quest3-status: == vrserver` |
| It restarts by itself | After 2 hours on purpose, or the cable or the PC was gone for 90 seconds |

`quest3/logs/steamos-<date>/kernel.log` has everything the headset wrote, up to the moment it stopped.

## SteamOS on the headset (only the owner, only in the installer)

**No `fastboot flash`, ever.** Every write goes through `quest3/install.img`, a small system started from memory with `fastboot boot`. Its program `q3put` (`quest3/src/put.c`) locks every disk and partition, then opens one of three for one piece of work and locks it again: `userdata`, `metadata`, and the start partition in use (`boot_a`). The boot chain, `super` (Quest OS), `persist`, `vendor_boot`, `recovery` and slot `b` cannot be written by it. So the bootloader's mark that the slot has started well stays as it is, and the way back does not need a SteamOS that starts.

| Button | What it does | What it writes |
| --- | --- | --- |
| Back up Quest OS | Everything to `quest3/backups` on the PC, compared | Nothing |
| Put SteamOS on the headset | After two questions: `boot_a` is compared with the backup and written onto itself, as a rehearsal. Then `userdata` is emptied, gets SteamOS with the games and settings from the PC, and is compared. SteamOS starts from there, its start image still from memory | `boot_a` (the same content), `userdata` |
| Try it | Starts SteamOS from the headset's storage again, start image from memory | Nothing by itself |
| Make it permanent, later: Update its start image | The start image goes to `boot_a` and is compared. If that fails, the old one goes back | `boot_a` |
| Back to Quest OS | After two questions: `userdata`, `metadata` and `boot_a` from the backup, compared | These three |

- A piece that arrives damaged or a cut cable is repeated. Stopped in the middle, the headset goes to its boot menu, not into a half system, and the installer knows where it was (`quest3/backups/installed.json`).
- Quest OS must not start between "Put SteamOS on the headset" and "Make it permanent" or "Back to Quest OS": it finds no data, offers to erase everything, and makes a new key. Then the old apps and data in the backup cannot be read any more, Quest OS itself still works after a factory reset. SteamOS restarts into the boot menu during that time for that reason.
- In SteamOS on the headset: `off` switches it off, `off menu` brings the boot menu. By hand: switched off, hold Volume Down and Power.
- The start image has 88 MB, `boot_a` has room for 96.

**State:** tried on a made-up headset only (`quest3/test_install.py`), with the program that goes into the headset, also on an ARM machine. Not tried on a Quest 3.

If everything fails, by hand, with the headset in its boot menu: `fastboot boot quest3\install.img` starts the writing system again, and "Back to Quest OS" goes on from there.
