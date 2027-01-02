# Quest 3: RAM tests

The smallest system that says whether our kernel runs on a Quest 3: kernel, 150 drivers, the light, USB, a picture, a report. No SteamOS, no access to the headset's storage.

## Results

| Test | Result |
| --- | --- |
| 1, 2026-12-30 16:49, kernel run 52842886503 | **Works.** Blue, then green. 150 drivers loaded after 1.7 s, USB after 2.7 s, report received |
| 2, 2026-12-30 16:56, a picture | **Works.** Sharp in both lenses, 90 pictures a second (3225 in 35.8 s), no underrun |
| 3, 2026-12-30 17:05, the tilt of the panels | **21.0 degrees**, set by the wearer. The picture was double: it was centred on the panels, not on the lenses |
| 4, 2026-12-30 17:12, lens correction and shift | **Right.** One cross at 147 pixels, straight lines, readable text |
| 5, 2026-12-30 17:18, the graphics chip | **Works.** All 11 checks passed: Turnip on "Adreno (TM) 740v3", Vulkan 1.4, OpenGL ES 3.2 through zink, memory shared with the display. 285 to 690 MHz, 51 °C, no underrun |
| 6, 2026-12-30 17:40, SteamOS starts | **Works.** SteamOS 0.5.12, multi-user after 21 s, 6.2 of 7.6 GB of memory free. One failed unit, `etc.mount`: Valve's overlay for `/etc`, which cannot lie on our overlay and is not needed |
| 7, 2026-12-30 18:04, SteamOS's desktop | **Works.** Sharp, upright, one picture, straight edges; mouse and keyboard through the PC's window. Desktop up after 20 s, no failed unit, 2.9 ms a picture, 52 °C at most. The mouse left traces in the headset (repaired, see test 8) and the backlight stood at 255 (now 102) |
| 8, 2026-12-30 18:17, Wi-Fi and Steam | **Works.** The mouse's traces are gone, brightness is comfortable. `wlan0` after 2 s, 55 networks, Steam up to its sign-in window at about 90 pictures a second. Up to 80 °C while Steam unpacked and started |
| 9, 2026-12-30 20:26, SteamVR's picture | **Not shown.** SteamVR started and found the display, then `vrcompositor` ended: the display layer was built with a newer compiler and needed a function that is not there (`__aarch64_swp4_acq_rel`). The build now refuses that. The fan works: off at 59 °C, 4990 rpm at 80 °C |
| 10, 2026-12-30 20:33, the same again | **Not shown.** SteamVR took the panel at 3264x1744, then `vrcompositor` ended at `pComputeQueue != VK_NULL_HANDLE`. The base's start script asks SteamVR for the graphics chip's separate compute queue (`enableLinuxVulkanAsync`) only when it finds its older driver `/opt/q2tu`, which the Quest 3 image leaves out. The driver in use, `/opt/q2gpu`, has that queue as well |
| 11, 2026-12-30 20:38, with the compute queue asked for (`vrasync`) | **SteamVR runs.** 89.9 pictures a second at 3264x1744, drawn straight into the display's buffers, 898 of 899 on time in the last 10 s, GPU 59 % busy, 75 °C. Steam connected to it after 15 s. Stopped after 34 s on request, and the desktop came back. The wearer has not judged lenses and edges yet |
| 12, 2026-12-30 20:57, head tracking | **Not reached.** The files arrived (176 MB packed, 13 s) and the motion chip's drivers loaded, but the desktop did not come. Its self-test compares the middle of the screen, where the mouse pointer was: grey against black and white (repaired and reproduced on the PC). Four of 18 drivers were missing: `qcom_ramdump` is shared with Wi-Fi and was not there yet. The wheel's sensor works: 1625, which is 63 mm |
| 13, 2026-12-30 21:28, the same again | **Partly.** Desktop up after 13 s, all 19 drivers loaded, the tracking processor started, the motion chip's firmware check passed, SteamVR ran beside it. Meta's sensor service ended: it did not find the wheel's sensor. The headset's setting `ro.iad.sysfs_nodes` names two files, 118 characters, and the base's helper keeps 91; besides, the sensor is another `iio:device` here. Also missing: `/dev/cvp` (its clocks come from `videocc_anorak`, which was not in the image) and the memory of `fastrpc` (its driver started before `qrtr`, and cannot be started twice) |
| 14, 2026-12-30 21:36, with these three repaired | **Head tracking runs.** 800 positions a second, 2 ms old, no gap over 3.7 ms, 6DoF; leaning and stepping are followed; the right controller is tracked too. Two faults: the world moved when the head was tilted, and Steam's pictures had red bands and missing parts |
| 15, picture angle repaired, tracking drivers only with SteamVR | Not run yet |

What test 1 answered:

- The panels are Sharp's (`meta,eureka_panel_sharp`). One connected screen, 4128x2208, 72 to 240 Hz
- `display_panel_vsp_en` has one user and is still on after 35 s, with `msm_drm` loaded last
- No partition of the headset is visible to the kernel
- `as5510` does not answer on its bus, `ak09973` does
- Under 50 °C. The battery loses 341 mA without the charger's driver, which waits for the audio processor
- Not started yet on purpose: GPU, audio processor, Wi-Fi, cameras, motion sensor

What test 2 answered (measured in the owner's photos, one per lens):

- The left half of the picture is the **right** eye's, the right half the left eye's
- Both are upside down and not mirrored. Seen by the wearer the right one is turned by 180 degrees minus the tilt, the left one by 180 degrees plus the tilt
- The tilt itself cannot be read from the photos: the camera was held at an angle, once 37 and once 28 degrees come out
- Planes 71, 97, 100 and 103, one per mixer. Backlight 0 to 255, 102 is comfortable
- After the first commit the driver lists all refresh rates again and complains about those below 60 Hz: harmless

## Test 28: room for games, the first Windows game

SteamOS's disk had 10 GB, 3 of them free, too little for a game together with Proton and its runtime.

| Change | Where |
| --- | --- |
| The disk is as large as this PC has room for, less 10 GB, 100 GB at most. It never gets smaller again (`rootfs.img.size`) | `quest3/disk.py` |
| `rootfs.img.changes` goes on being used as it is. `rootfs.img.index` beside it says which block is where, so that a start stays quick. It is made again when it does not fit | `quest3/disk.py` |
| SteamOS's file system grows by itself at the start | The base's `q3s-growfs.service` |
| Game starts, their exit codes and Proton's errors go into `kernel.log` | `quest3/steamos-status`, `gamelog` is on |
| The base's change to Proton's `ucrtbase.dll` (for Ruby games) is off, so that an online game finds Valve's own files | `norubyfix` |

**Result, first try.** The PC offered 100 GB, the file system stayed at 10 and filled up while Steam downloaded: 138 MB free. Steam's interface then died of signal 7 (a page of a file that could not be written), and 9 s later Meta's sensor service aborted, which ended the tracking. The base's `q3s-growfs.service` never runs here: `quest3s/steamos-root.sh` removes every service of the base that is not in its list.

| Change | Where |
| --- | --- |
| The file system grows before SteamOS starts. `disk:` in `kernel.log` says so | `quest3/steamos-root` |
| Meta's tracker starts again, up to 3 times, when it ended by itself while SteamVR runs. Not after its firmware watchdog stopped it | `quest3/steamos-tracking` |
| Crashed programs no longer leave copies of their memory on the disk | `coredump.conf.d/quest3.conf` |

**Second try, 02:07.** The file system grew to 100 GB, Gorilla Tag (1533390) and Proton were installed, the game started after 16 s and showed coloured blocks instead of its picture. No graphics memory errors, 890 pictures in 10 s, 278 MB of memory left with the game running. The connection broke once more by itself at 302 s and was back after a second.

**The blocks.** The base knows them from Beat Saber (`HISTORY.md`, 439): one side of a shared eye image is compressed (UBWC), the other is not. On the Quest 2 SteamVR's side is plain, so the display layer makes the game's side plain too. In Mesa an image that shaders write to is only compressed where `supports_uav_ubwc` is set (`ubwc_possible()` in `tu_image.cc`): not for the Adreno 650, but for the Adreno 740 (`a7xx_gen2` in `freedreno_devices.py`). So SteamVR's side should be compressed here, and making the game's side plain is what breaks it. `nogamelinear` turns that off for the Quest 3, and `exttrace` writes the sizes of both sides into `kernel.log` (`== shared images`) to check this.

There is no way back to an older version of this program once the file system has grown: it would show a disk that is too small.

## Test 29: Gorilla Tag's sound, sticks and speed

**Third try, 02:22.** With `nogamelinear` the game's picture is right, and it let the wearer into an online room. `kernel.log` has both sides: 1204x1300, 6426624 bytes needed, 6426624 given. So on the Adreno 740 SteamVR's side is compressed, as the driver's source says.

| What was wrong | Found so far | Change |
| --- | --- | --- |
| No sound at all while the game runs, back when it closed | The speakers' program got nothing from SteamOS from 15 s after the game's start. The game opens a microphone for its voice chat. SteamOS's sound server puts outputs that have no clock of their own on the clock of an active device, here the sound card's microphone, which never delivers. This is concluded from PipeWire's source, not measured | The speakers and a silent microphone `quest3_microphone` run on the system clock (`pipewire.dummy`), the sound card itself is hidden from SteamOS. `kernel.log` lists what is connected when a program listens |
| The stick does not turn the player | Not known. The controllers present themselves as the Steam Frame's, and SteamVR translates the game's Touch settings | `== controller settings of games` in `kernel.log` |
| Fewer than 90 pictures a second | The four fast cores ran at 2336 of 2361 MHz, the graphics chip was busy 41 to 72 % | `ntsync`: threads of a Windows game wait for each other in the kernel instead of through one process. The base's module for 4.19, with three changes for 5.10. 33 of its 35 functions have the versions that the headset's drivers use, no other driver uses the other two |

**Result, 06:30.** Game sound works. The game felt a little smoother, but `ntsync` cannot be the reason: it was never loaded. Its file stood before its folder in the image's archive, and the kernel does not unpack such a file. The test of the image now looks for this mistake.

The stick works in SteamVR's menus and not in the game, every other button works. SteamVR loads the game's own settings for the Steam Frame controller. Which stick those settings name was cut off in the log.

## Test 30: the stick's name, and ntsync

| Change | What to look for in `kernel.log` |
| --- | --- |
| `ntsync` is packed after its folder | `thread waits: in the kernel (ntsync)`, `waits of Windows games: in the kernel` |
| At SteamVR's start the settings of installed Unity games for the Steam Frame's and the Touch controllers are read and logged. If a game asks the Frame's controller for `/input/joystick` and it only has `/input/thumbstick` (or the other way round), it gets both names | `controllers: game Gorilla Tag ...` |
| The highest and lowest value of both sticks, once a minute while they are moved | `sticks reached ...` |

It is not known yet whether the name is the cause. If the game's settings leave the stick out altogether, these lines show it, and the repair is another one.

**Result, 06:46.** `ntsync` is loaded. The game feels a little smoother or the same. The right stick still does not turn the player. The sticks deliver -1 to 1 on both axes, so their values are right. Gorilla Tag has no settings for the Steam Frame's controller. SteamVR took the ones for the Touch controllers, which ask for `/input/joystick`. The Frame's controller calls it `/input/thumbstick`.

## Test 31: Touch settings of games, and all six cores

| Finding | Change |
| --- | --- |
| SteamVR translates such settings with a table named in the controller's profile (`remapping`, Valve's Driver API documentation). The base gives SteamVR a copy of the Frame's profile in its own folder. If the table's name is relative, the copy points to nothing. Not confirmed yet | The files that the profile names are copied with it. `kernel.log` shows the table's name, whether it was there, and its lines for the stick |
| Settings that SteamVR takes over untranslated ask for a stick that the controllers do not have | The controllers answer to both names if an installed game's Touch settings ask for `joystick` |
| A second way to test: `vr controller touch` shows games real Touch controllers, `vr controller frame` goes back. Steam's own menu has no settings for Touch | |
| All six cores are the same kind (Cortex-A78C, `0x410fd4b2` in `kernel.log`), two of them limited to 2054 instead of 2361 MHz. The base's numbers are for the Quest 2, whose slow cores really are slow, and kept games away from cores 0 and 1. The other four ran at 98 % of their highest speed | Games may use all six |
| The base's program that puts SteamVR's compositor and the game before Steam's interface did not run here, because its core numbers are for eight cores | It runs with numbers for the Quest 3: Steam's interface on cores 0 to 3, the game's three busiest threads and the compositor on 2 to 5. Meta's tracker still goes before all of them |
| How many pictures the game really makes was not in the log | `== frames of the game` and `== threads of the game's processes` once a minute |

**Result, 07:00.** The right stick turns the player. The translation table was there all along, under a full path, and names the stick correctly, so why SteamVR did not use it is not known. The second name `/input/joystick` is what changed. The log has a single start of SteamVR, with the Frame's controllers, so `vr controller touch` was not needed.

The speed feels the same. For the first time the log has the numbers, with the game in a room:

| Measured | Value |
| --- | --- |
| Time between two pictures of the game | 21.6 ms, about 46 a second. SteamVR shows 90 and fills in the others |
| Graphics chip per picture of the game | 15.3 ms, 11.1 would be needed for 90 a second |
| Busiest thread of the game | 77 to 85 % of one core at its highest speed, by a short measurement |
| All other threads of the game | 20 % of a core and less, so more cores do not help |

## Test 32: the graphics chip's speed

The graphics chip chooses its speed from 285 to 690 MHz by how busy it is, and it was busy only 31 to 49 % of the time in the game. Which speed it chose was not in the log. If it was a low one, the 15.3 ms can shrink.

| Change | What to look for in `kernel.log` |
| --- | --- |
| While a game runs in SteamVR, the graphics chip does not go below 545 MHz, one of Meta's own levels. Above 90 degrees this is lifted until it is below 82. `touch /var/lib/quest3/slowgraphics` turns it off | `graphics: slowest allowed level` |
| The share of time at each speed, once a minute | `graphics chip: ... MHz ... %` |
| The threads' share is measured over 4 seconds | `== threads of the game's processes` |

**Result, 07:12.** The graphics chip stayed at 545 MHz for the whole game and was busy only 37 % of the time. It is not what limits the game.

| Measured | On joining a room | Later in the room |
| --- | --- | --- |
| Time between two pictures of the game | 37 ms, single ones up to 400 | 31 ms, about 32 a second |
| Main thread of the game | 62 % of a core | 77 % of a core, 24 ms per picture |
| `kswapd0`, the kernel's cleaner of memory | 34 % (88 % while the game loads) | not in the list |
| Memory still available | 316 MB of 7769 | 452 MB |

So the main thread needs more than twice the 11.1 ms that 90 pictures a second allow. On top of that the memory is full, and `mandb`, which indexes manual pages, took 42 % of a core. The base measures each game and had lowered this one to 50 % of the pixels, which cannot help when the graphics chip waits.

## Test 33: memory

| Change | What to look for in `kernel.log` |
| --- | --- |
| Swapped memory is compressed with `lz4` instead of `zstd`, which is faster and packs less | `compressed: ... with [lz4]` |
| The kernel's newer way to choose what leaves the memory (`lru_gen`, built into Meta's kernel but off), its cleaner stays on cores 0 and 1. `touch /var/lib/quest3/oldmemory` leaves the old way | `memory: generations 0x0007` |
| No index of manual pages. Games render 70 % of the pixels again | `VR games' resolution` |
| Once a minute in a game: who uses the memory, how long programs waited for memory and the disk, and whether the main thread computes or waits. Nothing is attached to the game for this, only the kernel's own counters are read | `== memory in MB`, `== main thread in 4 s`, `== how the game is translated` |

**Result, 07:23.** Joining a room stuttered less, the game felt a little smoother. The kernel's cleaner no longer shows up among the busy threads. But head tracking jittered and stopped for a moment.

| Time | What the log has |
| --- | --- |
| 329 to 351 s, while joining | The cameras dropped pictures because Meta's tracker did not give their buffers back in time, and started again twice |
| At the same time | The tracker had 23 MB in memory, 96 MB before the game. It waited for its own memory. The game took 2.1 GB, the graphics chip another 2.3 GB |

The base keeps its own copy of the tracker out of swap (`MemorySwapMax=0`, `HISTORY.md` 413). The service that is used here did not have such a rule.

In the room the main thread was busy 2920 of 4000 ms with its own code and gave up or lost its core 1900 times a second. The game ran at 70 % of the pixels, and the graphics chip was busy 38 %.

## Test 34: tracking keeps its memory

| Change | What to look for in `kernel.log` |
| --- | --- |
| 320 MB are kept for Meta's tracker, whatever a game takes | `memory kept for it`, `Meta's tracker: current ...`, `given back by cameras` |
| No index of file names either (`updatedb` ran during the game) | |
| Games render all of their pixels, 1440x1552 instead of 1204x1300 for each eye by calculation. The graphics chip has time for it | `VR games' resolution`, `graphics chip: ... busy` |
| The translator's own counters (`/dev/shm/fex-*-stats`, layout from `SHMStats.h` of FEX) and its settings | `== the translator of the game` |

Turning off `TSOEnabled` in the translator is not an option: its own description says that this very likely breaks programs with several threads.

**Result, 07:41.** Tracking no longer jitters: 276 MB of the tracker stayed in memory, nothing of it was swapped, and the cameras dropped no picture. The picture is sharper (1440x1556 for each eye), the speed the same, about 34 pictures a second in a room.

The translator is not where the time goes. Its own work takes 6 % of the main thread, no block had to be translated anew, and there were no slow detours (signals, unaligned access, rewritten code). What is left is the game's code in its translated form. Gorilla Tag stays as it is for now.

## Test 35: Beat Saber

Not started on the Quest 3 yet. The base ran it on a Quest 2 (`HISTORY.md` 439, 446, 448).

| Change | Why | What to look for in `kernel.log` |
| --- | --- | --- |
| The queue between SteamOS and the speakers holds 42 ms at most, 341 ms before | SteamOS fills it before the speakers start, and both run equally fast, so it stays full. By calculation the sound was up to 0.4 s late. 80 ms more are at the audio processor | `queue to the speakers`, `sound waits` |
| The controllers always have a second stick name, not only when an installed game asks for it | A game installed while SteamVR runs was not seen | `controller inputs` |
| Proton's log of a game, if its start options have `PROTON_LOG=1 %command%` | A first start may crash | `== steam-620980.log` |

**Result, 07:52.** Beat Saber starts. Its picture is stripes of coloured noise, and tracking had gaps while it was being downloaded.

**The stripes.** The game gives SteamVR one image with two layers, 1440x1556. SteamVR's side is 18325504 bytes large, the game's side needs 18571264. The first number is exactly 2 x 1556 rows of 5888 bytes, rounded up to pages: plain rows. The second is tiles with compression data. In Mesa a changeable image without a list of formats becomes plain rows (`format_list_has_swaps()` in `tu_image.cc`). The game also wrote beyond the end of the memory: page faults of the graphics chip, block CCU, from 286 s on. With Gorilla Tag both sides are compressed, so `nogamelinear` was right for it and wrong here. What differs is the flag for extended usage (0x100), and two layers instead of one. Gorilla Tag talks to SteamVR directly, Beat Saber through OpenXR.

**Tracking during the download.** The tracker's memory stayed (272 MB, nothing swapped), but it stood still for 292 ms at once, and the cameras dropped pictures five times between 131 and 176 s. Steam was writing the game to the disk at that time. Linux makes every program that writes to a disk wait when too much is waiting to be written, up to 200 ms at a time. The tracker's own logs were on that disk. That this was the reason is a conclusion, not a measurement.

## Test 36: Beat Saber's picture, logs in memory

| Change | What to look for in `kernel.log` |
| --- | --- |
| The layer decides for each shared image how the game stores it: plain rows with the flag for extended usage, the driver's choice without it. If the sizes of both sides differ, it takes the other way from the next image on and remembers it until the restart (`quest3/src/share_check.c` tests this) | `shared images of kind 1: plain layout`, both sizes equal |
| `/var/log/q3s` is in memory, 96 MB at most | `log folder: tmpfs`, `biggest gap` |

**Result, 08:09.** Beat Saber's picture is right: both sides have 18325504 bytes, and there were no more page faults. 50 to 60 pictures a second in the menu. Three new problems:

| Seen | Known |
| --- | --- |
| The menu is upside down and below the floor, recentering does not help. The sabers follow the hands | Not known. Gorilla Tag, which does not use OpenXR, is upright |
| Only the left eye saw the loading picture | Not known |
| After sleep the left eye stays black (end of the 07:52 run) | Asleep, the display was switched off as a whole, and on again without a picture. The log says that all went well. The Quest 3 has two screens on one connection. Why the left one stayed dark is not known |

## Test 37: sleep, and what is upside down

| Change | What to look for in `kernel.log` |
| --- | --- |
| Asleep, both screens keep their power and only go dark. This costs a little more battery during sleep | `panel stays on, dark` |
| Where the head is for SteamVR, once a minute, in the three ways a game can ask for it | `measured head, seated / standing / raw` |
| The game's own log and SteamVR's room file, without account numbers and long keys | `Player.log`, `chaperone_info.vrchap` |

The last two only collect facts for the upside-down menu.

**Result, 08:25.** Everything in Beat Saber is upside down, looking around and the hands go the right way. The photos: the menu's writing is turned by 180 degrees, not mirrored, and the footprints on the floor are the right way round. So the picture is drawn correctly, and the game believes the head to be upside down below the floor. Sleep was not tested.

`kernel.log` has the head's place `standing` and `raw`, and they are right and equal. `seated` is missing every time: SteamVR has no such place, because nobody has set up a room and the driver tells it about none (`chaperone_info.vrchap` does not exist). An OpenXR game's "local" space is SteamVR's seated one. That a missing one ends up as half a turn is a conclusion, not a measurement.

The game's own log was not in `kernel.log`: the script compared its age with a file in `/proc`, which is always new.

## Test 38: a room for OpenXR games

| Change | What to look for in `kernel.log` |
| --- | --- |
| The driver tells SteamVR about a room as soon as it starts: floor at 0, walls 10 m away, seated origin at the eye height of `vr height` (1.60 m). The base did this only for the setting "Play area", with the seated origin 1.6 m below the floor. SteamVR's room files of other headsets show the sign: with the origin on the floor, their seated value is negative | `measured head, seated`: the height is 1.6 m less than `standing`. `play area 0 m around` |
| `Player.log` is picked by its age in minutes | `Player.log` |

**Result, 12:01.** Beat Saber is the right way up, music and hit sounds match the picture, and both eyes come back after sleep. `measured head, seated` is there and 1.48 m below `standing`. So the missing seated place was the reason. The loading picture was in both eyes for a second, then only in one.

**Stripes again, flickering.** They came after a change of the game's graphics settings, at 342 s, and the mistake is in the layer of test 36. The game deleted its pictures and made new ones. A new depth picture got the number of a deleted colour picture. The layer still had the old one's size, compared it with the new one's memory and took the difference for a wrong layout. It changed the layout, noticed a real difference on the next picture and changed it back. So one picture in the game's round of pictures was stored the wrong way, which flickers.

**Speed in Beat Saber**

| Measured | Value |
| --- | --- |
| Time between two pictures of the game | 22 ms, 45 a second. After the settings were lowered 15 to 19 ms |
| Graphics chip per picture | 15.3 ms, then 10.2 to 12.9. SteamVR itself needs 2.5 ms, so about 8.5 are left for 90 a second |
| Its speed | 545 of 690 MHz, busy 48 to 58 % |
| Main thread | 34 to 52 % of a core, 8 to 12 ms per picture, on cores at 1784 to 2076 of 2361 MHz |

Unlike Gorilla Tag, this game is limited by the graphics chip, and neither chip ran at its full speed.

## Test 39: full speed for games that need it

| Change | What to look for in `kernel.log` |
| --- | --- |
| The layer forgets a picture's size when its number is given to a new one, and ignores differences of more than a quarter (`share_check.c` repeats the mistake) | No `layout from the next one on` after a change of settings, no `GPU PAGE FAULT` |
| A game that keeps the graphics chip busy for 45 % and more over 30 s gets 690 MHz, Meta's highest level, until it ends or the chip reaches 80 degrees | `graphics: slowest allowed level 0` |
| In a game the processor does not go below 90 % of its speed, as long as it is below 88 degrees. `touch /var/lib/quest3/slowcores` turns this off | `average speed` |

**Result, 12:15.** No stripes after a change of settings, and no page fault. Beat Saber feels no smoother.

| Measured | Before (12:01) | Now |
| --- | --- | --- |
| Processor's hottest part | 63 to 70 degrees | 79 to 94 |
| Drawn from the battery while plugged in | 1.4 to 1.6 A | 2.5 to 3.0 A |
| Graphics chip | 545 MHz | Between 545 and 690 MHz every few seconds, because it passed 80 degrees. The last minute stayed at 690 |
| Time between two pictures of the game, last minute | 22.6 ms | 15.7 ms, half of them 11 and half 22 |
| Graphics chip per picture, last minute | 12.9 ms and 2.6 for SteamVR | 8.6 ms and 3.0 for SteamVR |

The processor's higher speed only made heat, which then slowed the graphics chip. And at 90 a second, 11.6 ms of work do not fit into 11.1 ms: the game changes between 90 and 45 pictures a second, which is seen as jerking.

## Test 40: 72 pictures a second

| Change | What to look for in `kernel.log` |
| --- | --- |
| `vr hz 72` lets the screens run at 72 Hz from the next start of SteamVR on, one of the rates in Meta's own list for them. Each picture then has 13.9 ms. `vr hz 90` goes back | `timing: SteamVR at 72 Hz (panel 72 Hz)`, `frame interval avg` near 13.9 |
| The processor's speed is up to the kernel again, from 40 % on | `hottest` |
| The graphics chip keeps 690 MHz up to 87 degrees and gets it back below 78 | `graphics: slowest allowed level` |

The head's prediction stays at 26 ms, by calculation: the light comes 2.8 ms later than at 90 Hz, and the next tick, from which SteamVR counts, too.

**Result.** SteamVR ran at 72 Hz (panel log: vtotal 6447). Beat Saber drew a picture every 13.9 to 14.2 ms in calm minutes and was "noticeably smoother", with some stutters. The processor stayed at 74 to 79 degrees. The screens were a little dimmer. Fast head turns and hard arm movements moved the world a little.

## Test 41: the late turn, brightness, louder speakers

**The moving world.** The tracker is not the cause: gaps of 2.5 ms at most, no lost camera picture. SteamVR draws for the place where the head will be about 40 ms later, a guess that is wrong whenever the movement changes in between, and nothing corrected it. Calculated from 15 recordings of 30 s, seen from the light:

| | Error on average | 1 of 100 above | Jumps over 0.2 degrees from picture to picture |
| --- | --- | --- | --- |
| Until now | 0.101 degrees | 0.48 | 956 of 32175 |
| Turned 7 ms before the refresh | 0.035 | 0.12 | 132 |
| The same with a wrong time for the drawing, 13.9 ms too early | 0.110 | 0.63 | 2461 |

`image/src/layer/q3steady.c.inc` does it: 7 ms before each refresh it takes SteamVR's newest finished picture, compares the head position it was drawn for with the newest one, and `q3steady.comp` copies the picture turned by the difference, through the lens (a grid of 64 x 64 fields for each eye). `quest3/test_steady_shader.py` runs it on a software renderer. A picture that SteamVR did not finish in time is shown again, but turned. It only turns: a step to the side is not corrected. The base's own `Q2VR_TW` does the same for the Quest 2's lens and holds SteamVR's head position for a whole tick, this one leaves SteamVR's own guess alone.

**What is not known:** when a game took its head position. Beat Saber's log says 13.3 ms before the tick at which SteamVR composes. If SteamVR turns the game's picture itself, setting 1 is right, otherwise 2. `vr steady 1`, `2` and `off` work at once, `/var/lib/q3s/nosteady` leaves the whole late turn out from the next start of SteamVR on. `vrdash` now also calculates for which moment the game drew (`drawn for N ms after the start of the frame`).

| Change | What to look for in `kernel.log` |
| --- | --- |
| The late turn | `steady: N pictures ... turned by`, `done after`, `shown one refresh late` |
| The screens' light is raised by 90/72 at 72 Hz, the backlight flashes less often. `vr bright 50` changes it | `kmsd: backlight was 102, is 128, 40 % at 72 Hz` |
| The speakers play 4 times as large a signal (12 dB). `vr sound quiet` goes back | `loudness: peak ...` |

**The speakers.** Meta measures current and voltage of the voice coils and calculates their heat on the audio processor. That is still not set up. `quest3/src/loud.h` instead keeps three limits, two of them from what the speakers were allowed until now: the average power stays below that of the loudest tone possible until now (0.005 of the full scale, over half a second), notes below 300 Hz keep the old peak of 10 %, because they move the membrane furthest, and only above that peaks may reach 40 %. The amplifiers' own protection from Meta's settings stays on (warning at 115, off at 155 degrees). `quest3/src/loud_check.c` checks the limits with tones from 20 Hz to 20 kHz and noise at full scale. This is not Meta's protection, but the heat it allows on average is what was played before.

**Gorilla Tag in the run of test 40** was "noticeably smoother" at 72 Hz, but at times the pictures became few, tracking froze and Steam's menu opened late. The log shows the memory running out:

| Time | Available | Files in memory | Graphics | Packed | Programs waited for memory / for the disk (last 10 s) |
| --- | --- | --- | --- | --- | --- |
| Beat Saber, 498 s | 1277 MB | 1670 MB | 1190 MB | 1011 MB in 278 | 0 / 0 % |
| Gorilla Tag, 636 s | 555 | 1023 | 2189 | 1517 in 360 | 3 / 11 % |
| 798 s | 288 | 575 | 2877 | 4463 in 1562 | 17 / 47 % |
| 985 s | 203 | 513 | 3134 | 5045 in 1724 | 26 / 67 % |

At the end Gorilla Tag alone had 3.2 GB, 2.9 of them packed, besides its graphics memory. 139 MB of SteamVR's compositor were packed too, single pictures took up to 0.9 s, and its main thread waited for memory up to 28033 times in 4 s. Meta's tracker itself kept all its memory.

| Change | What to look for in `kernel.log` |
| --- | --- |
| SteamVR's compositor and server and the program that reads the controllers lock their memory (`mlockall`), so only the game and Steam are packed | `stays in the memory`, `MB locked` |
| Memory is packed with `zstd` again, as in the base. By its author's numbers it packs 3 to 4 times, `lz4` packed 2.9 times here. More work for the processor. `touch /var/lib/quest3/lz4` goes back | `compressed: ... [zstd]` |
| The kernel packs memory rather than dropping files it would have to read from the PC again (`vm.swappiness` 180) | `memory: swappiness 180`, `waits for the disk` |
| The log says which program has how much graphics memory: 1.2 GB are in use before a game starts, it is not known by whom | `graphics memory of` |

**Result.** The speakers are "a lot louder", clear and sound great (peaks of 0.16, a sixth of the allowed average heat). The other two went wrong:

- **The world moved much more**, whatever `vr steady` said. The log: `721 shown one refresh late` of 721, 42 ms from the tick to the screen instead of 28. The screens take a picture only until the last one has been sent: at 72 Hz that is about 9.1 ms before the refresh (2154 lines of 2.15 us between pictures and more), at 90 Hz about 6. The correction handed its picture over 7 to 9 ms before. It then moved to 11 ms by itself, which is too early for SteamVR's own rooms, whose pictures take the graphics chip 7 ms. `off` only stopped the turning, not the waiting.
- **The brightness did not change at all.** `dsi_panel.c`: "we start blocked, will unblock when bootanim is done", `backlight_changes_blocked` is 1 until somebody writes 0. Quest OS does, SteamOS did not. So no brightness ever reached the screens, and they still flash as long as the bootloader set it for 90 Hz, which at 72 Hz is a fifth less light.

## Test 42: nothing waits any more, and the brightness is free

| Change | What to look for in `kernel.log` |
| --- | --- |
| The late turn happens inside the copy that SteamVR's picture goes through anyway, right after SteamVR hands it over. While the graphics chip is still busy with the picture, the correction is calculated again and again. No picture waits: `quest3/src/steady_run.c` compares it with the old way on a pretend screen with the real deadline | `tick -> on the panel` 28, `steady: ... corrected again` |
| It is off until chosen. `vr steady 1`: SteamVR turns a game's picture itself. `vr steady 2`: it does not, and the game drew for the refresh before. Without a game 2 is the same as 1 | `steady: ... setting` |
| The brightness is freed, 50 % at the start, `vr bright` changes it at once. Meta's driver makes the flash longer at 72 Hz by itself | `brightness changes were blocked`, `screens: light for` |
| The flash's real time comes from a line between screen and chip (`BACKLIGHT`, `VSYNC`), so the 26 ms can be checked for the first time | `BACKLIGHT=`, `VSYNC=` |
| For which moment a game drew its picture: SteamVR's clock starts elsewhere, test 41 could not compare | `drawn for N ms after the start of the frame` |

**Result, first start.** Tracking stopped 42 s after SteamVR had started. It was a false alarm: `island-inner.sh` ends Meta's programs at the first sign of a firmware update in the kernel's messages, and the 30 seconds of head motion that `steamos-motion` writes there were in base64, which happened to contain `pdFU`. The only one in 48 starts, 1593 such lines and with a new start random again. The guard is unchanged, the recording is written with the digits 0-9 and a-f now, which spell none of its words (`quest3/test_motion.py`).

The brightness is free (`brightness changes were blocked`), and the light could be measured for the first time: at 72 Hz the flash starts 11.0 ms after the refresh and lasts 0.57 ms, at 90 Hz 12.8 ms. With one refresh that makes 25 ms instead of the calculated 26, `photonms` is 25 now.

**Result, second start.** Tracking ran to the end, 50 % brightness is right, Steam's menu opens faster. The late turn stays off, the tester prefers it so. While Gorilla Tag loaded, the head stood still at times: programs waited for memory 23 % and for the disk up to 58 % of that time, and the cameras reported nothing unusual. `q2metapose`, which passes the head position to SteamVR, and SteamVR's driver both read their settings from the PC's disk several times a minute inside the loop that must not wait. That fits, but it is not proven, test 43 shows it. Recording the screen made everything slow and is not worked on.

## Test 43: tracking without the disk, the headphone socket, the microphones

| Change | Where it comes from | What to look for in `kernel.log` |
| --- | --- | --- |
| Tracking and SteamVR's driver read their settings from a copy in memory, renewed once a second | Test 42 | `quest3-settings: N settings are in memory` |
| Meta's tracking programs, the bridge to SteamVR and the controllers' reader keep their memory, 64 MB stay free for the kernel | Test 42 | `kept free 65536` |
| One program for all sound, `quest3/src/sound.c`, instead of the base's test player | The calls are those of `quest3s/q3stone.c` | `now: speakers` |
| Headphone socket: `MI2S-LPAIF-RX-PRIMARY`, two channels, 16 bit, keys `A2000002`. A fifth of full scale at most (two fifths since the result below) | `resourcemanager_anorak_max98388.xml`, `mixer_paths_anorak_max98388.xml` (`headphones`), and the graph is in `acdb_cal.acdb` | `now: headphone socket` |
| The plug: switch `SW_HEADPHONE_INSERT` of the kernel's own `AK4333 Headphone` input | `sound/soc/codecs/ak4333.c` of Meta's kernel | `plug: in` |
| Microphones: `CODEC_DMA-LPAIF_RXTX-TX-3`, keys `A3000004` and `B1000009` (raw recording), three channels with 24 bit from the microphones, one channel out | The same files (`three-mic`, `PAL_DEVICE_IN_HANDSET_MIC`), the graph is in `acdb_cal.acdb` | `now: microphone`, `loudness: microphone` |

The microphones are on only while a program listens, `vr mic off` keeps them off. If the headset stops within 8 s after the socket or the microphones went on for the first time, the next start leaves them out once. After three failures they are left out until the next start, the speakers go on. There is no echo cancelling yet: others may hear the game through the speakers. The microphone of a headset in the socket is not connected, the chip behind the socket only plays.

`quest3/test_sound.py` runs the program against a pretend sound library. Which keys and channels the real one takes, only the headset shows.

**Result, 14:01.** All of it works at the first try. Tracking did not freeze while Gorilla Tag loaded. The socket switches with the plug in both directions, the microphones work in Steam's test and in Gorilla Tag's voice chat: 249 s in one piece with three channels and 24 bit, no piece lost. The headphones were a little quiet, they get two fifths of full scale now instead of one.

**Screenshots and recordings** are upside down, too bright, and show what is further down than the eyes look. The headset's own picture is right. One screenshot was measured. It is turned by 180 degrees and the 21 by which the Quest 3's screens are mounted, so it shows the picture as it goes to the screens, not as the eye sees it. The colour `#0E141B` of Steam's menu came out as 66, 78, 90, which is that colour with the brightness curve applied once too often (66, 79, 92). SteamVR's own picture for screenshots ("Headset View") should be drawn from the straight picture of each eye, so either another program takes the picture or SteamVR draws it differently here. Open. `quest3/probes/read.py` reads single functions of SteamVR's compositor on GitHub.

## Test 44: what a screenshot is made from

A screenshot from Gorilla Tag is 960x1080, half of 1920x1080: one eye cut out of a picture with both, as SteamVR's "Headset View" does it. The laser, a straight line, bends by 10 pixels in it, so the lenses' correction is in the picture. With the way the right eye's screen is mounted all lines of the menu come out level within about 2 degrees, with the left eye's they are off by 45. So it is a part of the finished picture for the screens. Which part, one screenshot does not tell.

**Result, 15:17.** Two screenshots. The notes of the display layer were looked for in the wrong file (the compositor's output ends up in `vrserver-stdout.txt`), so whether SteamVR made its "Headset View" is not known. Its own log says `VRScreenshotType_Stereo` with 1920x1080, and that size belongs to another part of its compositor, the "Video Capture View" (`DrawVideoCaptureView`, `UpdateVideoCaptureViewUVs`). It takes the finished picture for the screens and looks up for each point of the screenshot where it is on the screens. Read from the program:

- The lookup needs a table that is filled only under a condition. When the table has not its full size, the point is used as it is. The screenshot fits that: screens' picture, bent, turned by 180 and 21 degrees. That the table is empty here follows from the picture, it was not read on the headset.
- The left eye is expected in the left half of the screens' picture. On the Quest 3 it is in the right half. So the "left eye" of the screenshot was the right one, and a filled table would not be enough.
- The brightness curve was applied once too often.

## Test 45: screenshots drawn by our own step

| Change | What to look for in `kernel.log` |
| --- | --- |
| When SteamVR draws a picture of 1920x1080 or 960x540 from the screens' picture, the display layer uses its own fragment shader (`image/src/layer/q3view.frag`, `q3view.c.inc`). It knows the lenses, the 21 degrees, which half belongs to which eye, and the brightness. Everything else SteamVR draws keeps its own shaders. `touch /var/lib/q3s/rawshots` and a restart of SteamVR switch it off | `screenshots: drawn straight`. `left alone` means that the picture came from somewhere else |
| New screenshots are listed with their size | `== N screenshots` |

**Result, 15:37.** Screenshots are the right way up, straight, in the right brightness and show what the wearer looked at. One from SteamVR's menu is in the log. The line `drawn straight` is missing there for the reason above, `steamos-status` reads the right file now. Recordings were not tried again. The headphones are loud enough.

`quest3/test_view_shader.py` draws with the real shader on a PC and compares both eyes with a known scene. `quest3/src/view_check.c` checks that nothing else gets the shader. The shader of SteamVR is recognised by its checksum, `python3 quest3/probes/read.py` with `hashes:` lists them (workflow `probe-steamvr-view`).

## Test 46: memory while SteamVR runs

Log `steamos-20261231-140129`, Gorilla Tag: of 7770 MB the graphics took 2980 to 3050 (the game 2284), compressed memory 640 to 1190, programs and files about 1700. About 1200 MB were in no list.

| Change | What to look for in `kernel.log` | Off switch |
| --- | --- | --- |
| The desktop's program (147 MB of graphics memory, about 50 MB of its own, 36 MB shared) starts itself again without a picture when SteamVR takes the panel, and draws again when SteamVR lets go | `the desktop gave its memory back`, `released the panel after` | `/var/lib/q3s/keepdesktop` |
| The drivers for cameras and graphics keep freed pages for later, 307 MB at a bare start. With SteamVR running and less than 1 GB left they are asked for them (`drop_caches`, with `vfs_cache_pressure` 0 for that moment, so that the lists of files stay) | `the drivers held` | `/var/lib/quest3/keepstores` |
| `watermark_boost_factor` 0: the kernel kept another 100 MB free after each shortage of large pieces (`boost:102400kB` in a report) | `== memory in MB` | |
| The report lists the kernel's own memory, the shared pictures by size, and all programs together | `the kernel:`, `shared pictures:`, `programs in all:` | |

## Test 47: the backup, our kernel's first look at the storage

`quest3/backup.img` is the smallest system with two more drivers, `ufs_qcom` and `ufshcd-crypto-qti` (workflow `build-quest3-storage`, same source and settings as the kernel), and `q3keep` (`quest3/src/keep.c`). Started with `fastboot boot`.

| Step | How it is kept safe |
| --- | --- |
| The drivers load after USB | They lie in `/lib/storage`. SteamOS's image does not have them, a test checks that |
| `q3keep` sets every disk and partition to read only, and looks whether it took | One that can still be written: nothing is read, the installer says which |
| The PC asks for the list and compares it with what a Quest 3 has to have | Anything else: stop |
| The partitions come in pieces of 1 MB, empty pages are only counted | A checksum for each piece. After a cut cable it goes on at the same piece |
| The PC reads the whole backup again | Only then it counts as a backup |

What to look for: `quest3/logs/backup-<date>/kernel.log` (`quest3-keep: N disks and partitions, 0 of them can be written`), `partitions.json` and `bootloader.json` there.

**Result, 19:57.** Works. 93 disks and partitions, all locked. Everything but the apps (`super` 3.4 GB packed of 8) took under a minute, `userdata` (464 GB, 21.8 GB in use) 5 minutes, then it was read again. The chip is a KIOXIA THGJFGT2T85BAIUB with blocks of 4096 bytes. Parts that were given back read as zeros.

| Question | Answer |
| --- | --- |
| Start partition | `boot_a`, 96 MB. Slot `a` started well, 6 tries left. Slot `b` is marked as not startable |
| Is `boot_a` Meta's? | No. Its checksum does not fit, and it has `enforcing=0` on its command line, `boot_b` does not. It was changed before this project. The way back brings back exactly that |
| `userdata` | `sda11`, 464 GB |

`quest3/test_backup.py` runs the real program on a made-up storage: everything is the same afterwards, nothing was changed, a cut connection, a partition that is not locked, another storage, no room on the PC, stopping, and damage in the files.

## Test 48: the trigger that was held down for ever, and the menu's pictures

**Run 19:28.** The menu button of both controllers took screenshots, and the right controller could not use the menu. The log has 24 new screenshot files in 5 minutes. SteamVR takes one when the menu button is pressed with a trigger held.

`q2ctlinput.py` decided from the first reading which way the trigger counts. The controllers send 1.0 for a trigger that is let go (`controllers-native.md` of Quest1-SteamOS, from Meta's own library). With one of trigger and grip squeezed at that moment it took the other direction for the whole session: let go was read as pulled. It is a reading of the code that fits everything seen, the log did not have the trigger's values. It has them now.

Now it starts with 1.0 as let go, and only changes that when a trigger that no finger touches says otherwise for long. `quest3/test_sticks.py` has every way of holding the controller at the start.

**Run 17:24, the menu.** With no game running the graphics chip went down to 285 to 350 MHz, was busy 82 to 86 % of the time, needed 11 ms for a picture and dropped up to 21 of 128. The rule in `steamos-power` only held its speed up while a game ran, and after a game took back the limit that the desktop's program had set. It holds for all of SteamVR now: at least 545 MHz, 690 MHz when it is busy.

**Memory, same run** (test 46): 2875 to 3392 MB were packed away, 3986 to 4526 before, and 107 to 275 MB were left instead of 81 to 215. The wearer saw no difference in Gorilla Tag. Its main thread is still the limit.

## Test 49: SteamVR black in both eyes

**Run 19:42.** SteamVR ran and drew, but not one picture reached the screens: `fps: 0.0`, `zero-copy: 0 flips`, `226 presents found no free buffer`. Before that `q3skmsd` had written `ConnectionResetError` and `a new VR display connected`.

Since test 46 the desktop's program hangs up when SteamVR takes the screens. When an answer to it was still unread, `q3skmsd` got an error instead of an end, and waited half a second. In that time the "picture shown" event of the desktop's last picture and SteamVR's connection both came in. `vr_end()` read the event, and the same turn of the loop read it a second time, where nothing was left: it waited there for ever. It depends on a few milliseconds, so it did not happen in the two runs before.

Both are repaired in `q2kmsd`: a hang-up of any kind is an end, and the event is only read when it is still there. `quest3/test_handover.py` plays the three orders with real sockets. The program from before fails in all three.

The triggers of both controllers read 0.00 in that run, so the repair of test 48 works as far as the log can tell.

## Test 50: by itself, dark and connected again (SteamOS on the headset)

Three things were missing when SteamOS ran from the headset's own storage. All three are written and tested on a PC, none has run on the headset yet.

**SteamVR starts by itself.** `quest3/steamos-auto` waits for the desktop, then for Steam's "System startup time" line, at most 75 s, and does the same as the command `vr`, which waits for head tracking. Only with `q3s_storage=run`, so with the disk on the PC nothing changes. Off and on: `vr auto off`, `vr auto on`. Log: `quest3-auto:`.

**The screens are off during sleep.** See test 51.

**The PC is found again after the cable was out.** In PC mode `q3nbd` restarts the USB port (test 27). The part that runs on the headset's own storage, `q3nbd log`, did not. Now it does. See test 51.

The installer's bar now counts what there is to copy, not the 464 GB of the partition, and says whether it copies or compares. Empty space counts a tenth while comparing.

**Result, 01:32.** SteamVR started by itself. Both screens went off, but only the right eye's came back. Putting the headset on did not wake it. The user reported that the PC did not reconnect; the log did, after 61 s.

## Test 51: sleep without switching the panels off, the wear sensor, a faster replug

**Left eye.** The bootloader starts both panels and the kernel takes them over (`cont_splash enabled in 1 of 1 display(s)`), so at the start the kernel does not run its own cold start (`dsi_display_prepare`, `dsi_display_enable` return early). After switching the output off, waking is the first cold start the kernel does, and the second panel (`qcom,panel-sec-reset-gpio`, DSI 1, the left eye) stays black. Twice out of two, without an error in the log. Why is not known. So the output is not switched off any more, and both panels keep their set-up.

Instead the backlight loses its power. It has a controller of its own, `oculus,blu`. Meta's driver switches its supply L12B off when Quest OS suspends (`blu_pm_suspend`), and does the same when the driver lets go of it. `q2sleep` uses that: `unbind` when going to sleep, `bind` when waking, before the brightness. L12B has no other user in Meta's device tree. Log: `the power of the backlight is off`, `is on`. With the faint glow as before: `sudo touch /var/lib/q3s/sleepglow`.

**Waking by putting it on.** `quest3s/wear.py` wakes it when it is picked up after lying still for 10 s. This sleep lasted 8 s. The Quest 3 has a wear sensor, but the kernel asked for its numbers (`PROX_PS_*`) in vain (`returned -110`) and left it off. `steamos-own` now copies them out of `persist`, mounted read-only, and the sleep program listens to the sensor. Log: `the wear sensor's numbers:`, `wear sensor: free`, `waking: put on`. Off: `sudo touch /var/lib/quest3/noprox`. Only when SteamOS runs from the headset. In the run below it found no files, see "The wear sensor's numbers".

**Replug.** Two delays. The program could not read `usb/online` any more after SteamOS had replaced the start system, so it waited 30 s instead of 4. And switching the port off took 27 s: `dwc3_otg_start_peripheral()` waits 1000 times 20 ms for a connection that nobody has ended. Now the connection is ended first (`soft_connect`), as soon as the cable has been out for 3 s, and the port comes back with the cable. Log: `quest3-usb: the cable is out, the port is off`, `the cable is in, the port is on`. PC mode is unchanged.

**Result, 01:52** (`steamos-own-20270101-015236`). Both screens go black, and both eyes come back (confirmed by the owner). Three sleeps in the log:

| Asleep | Awake | Length | Woken by |
| --- | --- | --- | --- |
| 96.6 s | 102.1 s | 5.5 s | power button |
| 107.1 s | 113.4 s | 6.4 s | power button |
| 450.9 s | 947.6 s | 8 min 17 s | `wake file` |

After the long one both the backlight's power and 72 pictures a second were back. Both eyes had a picture after it (confirmed by the owner). The battery's current went from about -1600 mA to about -200 mA in sleep, with the PC's 500 mA on the cable both times.

`wake file` is the request that `quest3s/wear.py` writes when the headset is picked up after lying still for 10 s. The owner confirmed it: picking it up woke it. So that works after a longer sleep, without the wear sensor. In the two short sleeps there were no 10 s to lie still.

The cable stayed in for the whole part of the log that was read.

**The wear sensor's numbers.** Found in the backup of Quest OS, on the PC. They are in `persist`, but one folder deeper than `steamos-own` looked (`calibration/prox/min_ipd/`), and under other names. Quest OS's `/system/etc/ueventd.rc` lets the kernel's requests look in `/odm/firmware`, and four links there say which file answers which request:

| The kernel asks for | Link in `/odm/firmware` goes to |
| --- | --- |
| `PROX_PS_CAL_VERSION` | `PROX_PS_CAL_VERSION_20mm` |
| `PROX_PS_CANC` | `PROX_PS_POFFSETL` |
| `PROX_PS_THDL` | `PROX_PS_THDH_30mm` |
| `PROX_PS_THDH` | `PROX_PS_THDH_20mm` |

The names mislead: there is also a `PROX_PS_CANC` and a `PROX_PS_THDL_20mm`, and Quest OS uses neither. The lower limit is the upper one of the 30 mm measurement. The kernel (`syncboss_powerstate.c`, `read_prox_cal`) hands the numbers to the sensor's chip unchecked, and reads them once per start. So `steamos-own` copies exactly these four under the kernel's names, and none at all if one is missing or too long. Look for `the wear sensor's numbers: PROX_PS_CAL_VERSION PROX_PS_CANC PROX_PS_THDH PROX_PS_THDL`, no more `returned -110` for `PROX_PS_*`, and `waking: put on`. Result below.

**Sleeping by itself.** The owner's choice: 60 s after it was taken off. `steamos-root` writes `60` into `/var/lib/q3s/autosleep` when the sensor's numbers are there and the file is not, so another value stays. `q2sleep watch` does the rest. It only counts after the sensor has seen the headset on a head once. Two changes for the Quest 3:

- It waits until head tracking runs (`META` in `/dev/shm/q2pose`). Before, it could have opened the sensor while the tracking drivers were still loading.
- It forgets the last state when it opens the sensor again after a sleep. The kernel repeats only its last event, and that can be "the chip woke up" instead of "put on". Then the old "taken off" counted on, and the headset would have gone to sleep on the head after 60 s. `tools/test_q2sleep.py` plays this, the program from before fails.

Off: `echo 0 | sudo tee /var/lib/q3s/autosleep`. Another time: a number of seconds instead of 0, at least 5. After it was off, it needs a restart. Messages in `kernel.log`: `headset put on`, `headset taken off`, `taken off 60 s ago - going to sleep`.

**Result, 02:23** (`steamos-own-20270101-022309`).

- **Waking by putting it on works** (confirmed by the owner). The log has all four numbers (`prox cal read:`), no `returned -110` for them, `wear sensor: free`, and 6.5 s later `waking: put on`.
- **It did not go to sleep by itself.** `q3s-autosleep.service` never ran: `quest3s/steamos-root.sh` removes every service of the port that is not in its list, and this one is not. `quest3/steamos-root` now switches it on again after that. So that the headset stayed awake while worn in this run says nothing about the watcher.
- **The replug works, the PC window did not come back.** Port off 3 s after the cable, back on with it, PC connected 1 s later, and the installer's log went on. The window had connected again too (port 10812, seen on the PC), but got no answer: `quest3s/remote.py` serves one window at a time and was still waiting for the old connection, whose end it never heard of. Both ends now ask whether the other is still there (TCP keepalive), the headset gives up after about 8 s.

**Result, 02:32** (`steamos-own-20270101-023238`), with these changes. All three confirmed by the owner: it goes to sleep by itself (`taken off 60 s ago - going to sleep`, twice), it stays on while worn, and the PC window comes back after a replug.

**Open: head tracking is a little odd after waking and clears up by itself** (reported by the owner). The cause is not known. What the logs rule out: Meta's tracker is neither stopped nor slowed by sleep. In the middle of the sleep of 8 min it gave 3970 to 3989 new states in 5 s, 2.2 ms old on average, the same as awake. What is left:

- The tracker loses its place while the headset lies with its cameras covered or in the dark, and finds it again when it is picked up.
- SteamVR is late right after waking: Wi-Fi starts again for about 5 s at that moment, sound after about 15 s.

The owner describes it as the world drifting or jumping, which fits the first. While the headset lies still its position stays within 1 mm in 10 s, so it does not drift in sleep: the error comes when it is picked up. Meta's tracker has a step that finds its place again (`num_relocalization_steps` in `libtrackingengines.so`) and states of its own for standby and sleep, which Quest OS sets and SteamOS does not. Whether that matters is not known.

In the next run, 02:44 (`steamos-own-20270101-024414`), the owner did not see it at all, after several sleeps of 19 to 41 s. Whether the cameras were covered in one of them is not known. So it does not come every time, and nothing was changed about tracking in between.

`steamos-tracking` now writes the head's position of the 30 s after each waking into the log (`== head position in the 30 s after waking`). Flags other than `8f`, a gap in the new states or a jump of `p=` speak for the first.

To measure it, `quest3/steamos-jumps` runs for 60 s after each waking. It only reads the head's position, 100 times a second, and compares how far it moved with the speed the tracker gives for it. What does not fit is a jump or a drift. Log: `== jumps of the head position after waking`, a line for every 5 s. Tested with made-up jumps and drifts (`quest3/test_jumps.py`). On the headset at 02:44 it found nothing after the first two wakings, which fits what the owner saw: at most 0.34 cm at once while the head moved 1 to 2 m in 5 s, and never without a position. Compare a sleep with the cameras facing a lit room with one where they are covered.

**Result, 02:44, the longer sleep.** After a sleep of 141 s the owner saw the world drift again. The measurement found nothing unusual in the tracker: at most 0.05 cm at once, never without a position, and the same 3 to 4 % without speed as after the sleeps without the problem. A slow error that the tracker itself also reports as speed would not show up. So the fault is probably after the tracker.

**A mistake in the count of the refreshes.** SteamVR asks the display layer for the number of the last refresh and its time (`vkGetSwapchainCounterEXT`, 0x7FFFFFFD). The layer's clock stands still in sleep, because SteamVR is stopped. Afterwards it counted one refresh for the whole sleep, while the time went on by 141 s, about 10170 refreshes at 72 Hz. Whatever SteamVR calculates from the two is then wrong until the old value has left its memory, the more so the longer the sleep. `q2vrdisplay.c` now counts all refreshes that passed. That this is the cause is not proven: SteamVR's side of the calculation cannot be seen. Log: `vblank ticks: nothing for 141.3 s, 10174 refreshes counted on`, 30 s after waking. Checked in `quest3/src/steady_check.c`, which runs when the programs are built.

**Result, 03:32** (`steamos-own-20270101-033214`), with the corrected count in the image. The owner still saw the drift after the first long sleep, 145 s. The tracker was smooth again: at most 0.11 cm at once, never without a position, one turn of 1.07 degrees at once 10 to 15 s after waking. Whether the refreshes were counted is not known: the log searched `vrcompositor-stdout.txt`, but SteamVR's compositor writes to `vrserver-stdout.txt`. So the count is neither confirmed nor ruled out as a cause.

| Seen | Found so far | Change |
| --- | --- | --- |
| Drift after a long sleep | See above | The right file is searched. For 60 s after each sleep `q2vrdash` compares the time of SteamVR's newest frame with the real clock. Log, 70 s after waking: `== SteamVR's clock after waking`. A number that is higher at first and then falls means SteamVR's clock is wrong, one that stays the same rules it out |
| No sound after the sleep | The sound was fine before. Afterwards the speakers got nothing until about 370 s, then 669 pieces with peak 0.00, none refused. So the way to the speakers works and what arrives is silent or nearly so. Sleep switches the sound off, and waking asked only once for it to come back, without checking. Whether that request got lost is not in the log | `q2sleep` checks that the sound is on again and asks up to three times. Log: `audio: sound is on again`, and `== sound after waking` with the volume and the programs that play |
| X and Y on the left controller do nothing in Gorilla Tag | Probably not the sleep. The game only has settings for Touch controllers, which ask for `x` and `y`. The Frame has those on the right and a direction pad on the left, and the left buttons were fed as that pad only (`not fed: ... /input/x /input/y`). The stick had the same kind of problem (test 31) | The left controller answers to both names, the right one does not, because A would then press X too. Needs a newly built `driver_q2hmd.so`. Log: `buttons pressed left X Y` once a minute |

## Test 52: why recording slows games down

Read from Steam's own log on the old disk on the PC and from the logs of 2026-12-31, nothing was tried on the headset:

| Question | Answer |
| --- | --- |
| Who encodes? | The processor: `Capture method set to VR OpenGL NV12 + libx264 high (3 threads)` |
| What size? | `Recording new resolution 3840x2160 using bitrate 38000kbps`, both times |
| What does it cost? | `CGameStreamVideo`, three encoder threads with 17 to 71 % of a core each, 23 to 36 % for a fourth, and `CVRStreamThread` with about 15 %. Together 1.5 to 2.5 cores |
| Why not the video chip? | Steam tries: `steamui.so` has an encoder for V4L2 and opens `/dev/video-enc0` first. Its log says `Failed to open device: /dev/video-enc0 [13 Permission denied]`, then it takes libx264. The name is a link that Valve's `steam-video-codec-setup.service` makes. The chip's driver `msm_video.ko` was not loaded |

**The bridge to the video chip.** Written and built for the next try, **not yet run on the headset**. Steam's calls were read from `steamui.so` on the old disk. They do not fit this driver in three places, and `quest3/src/recorder.c` stands between the two, in the Steam program only:

| | Steam | The chip's driver |
| --- | --- | --- |
| Memory | maps the driver's own buffers (`V4L2_MEMORY_MMAP`) | takes only dma-buf (found on the Quest 3S, `quest3s/q3video.c`) |
| Start of the colours | at the height the driver gives back | after a multiple of 32 rows (also from the Quest 3S) |
| Buffers | room for 8, without a check | may ask for more |

The bridge also joins a packet with only headers to the picture after it, because Steam counts each packet as a picture. Steam still copies each picture once with the processor.

| Command in SteamOS | What it does |
| --- | --- |
| `record chip` | Loads the driver, encodes 60 small and 120 large test pictures with the same calls as Steam, and only if that works lets Steam use the chip, now and after each start |
| `record check` | The large test again, with the time for each picture. The result is `/tmp/quest3-recorder.h264` |
| `record cpu` | Recordings use the processor, now and after each start |

**Since 1 January 2027 the chip is switched on at each start**, by `quest3-record.service` (`record auto`), 20 s after SteamVR runs. It makes the same test first. Tried in `steamos-own-20270101-184321`: switched on after 85 s, and a recording was made with it. After a second start `record` said the same; that start has no log on the PC. The note after a crash was only tested on the PC.

- **After a crash it stays off.** A note is on the disk while the chip is tested (`/var/lib/quest3/recorder.test`) and while Steam records with it (`recorder.busy`). When a start finds a note of an earlier start, it becomes `recorder.crashed`, and recordings use the processor until `record chip` is typed. `record` alone says which state it is in.
- **What counts as a crash:** everything that ends SteamOS in these moments without a shutdown, so also an empty battery or a held Power button during a recording. Outside of them it does not.
- **The side effect:** loading the driver sets `kernel.panic` to 0, now in each start. After any crash of the kernel the headset stands still and does not restart by itself. Power has to be held.
- `stream on` and `record` load the driver one after the other (`/run/quest3-video.lock`).

Before that the driver was not loaded at the start on purpose: nobody had loaded it on this headset yet, and after a crash the kernel restarts the headset, which starts Quest OS as long as SteamOS is not permanent. `record chip` switches that restart off first (`kernel.panic` 0). After a crash the headset then stands still, and Volume Down and Power lead to the boot menu.

The firmware `vpu33_4v.mbn` (the name is in the headset's device tree) was taken from the backup of `vendor`. `quest3/tracking.py` copies it from now on. It belongs to Qualcomm and is not in git.

`quest3/src/recorder_check.sh` runs the bridge against a made-up chip that refuses everything the real driver refuses, as far as that is known. It runs when GitHub builds the programs. In the log: `quest3-record:` and, with each recording, the lines of `/tmp/quest3-recorder.log`. With the chip, Steam's line should say `V4L2 H264` instead of `libx264`.

First step without any change: a smaller recording in Steam's settings. 1920x1080 has a quarter of the pixels. `steamos-status` now writes size and encoder of each recording into the log (`== recording`).

## Test 53: sleep, X and Y, the video chip, and what holds games back

**Result, 2027-01-01 03:56**, log `steamos-own-20270101-035624`:

| Question | Answer |
| --- | --- |
| X and Y | Work in Gorilla Tag before and after sleep |
| Drift after 167 s of sleep | None seen. 12042 refreshes were counted on, and SteamVR's clock stayed within 2 ms at its least for the minute after |
| Sound after sleep | Not muted, 80 % |
| Does the video chip encode? | Yes: 1280x720 in 3.7 ms, 3840x2160 in 16.5 ms a picture, 18.2 at most |
| Did Steam record with it? | Only the first 7 and 6 pictures. Then `call 0xc058560f: Invalid argument`, and Steam took `libx264` again, both times |

**Why Steam gave up.** After each packet Steam hands back the buffer after the one it just got, counted in a ring of 8 (`and x1, x20, #0x7` in `steamui.so`), whatever number of buffers there is. The bridge gave it 6, so after the last one Steam handed in one that does not exist. The bridge now always gives 8. The test program handed back the same buffer and so did not notice. It now does what Steam does, and so does the made-up chip on GitHub.

**What holds games back** (Gorilla Tag in a room, not recording):

| | |
| --- | --- |
| Pictures | Most shown for 2 refreshes of 72 Hz, so 36 a second, some for 3 and more, 30 a second on average |
| Graphics chip | Busy 41 % |
| Main thread | 3260 of 4000 ms in its own code, 248 ms waiting for a core, pushed off its core 7032 times |
| Fast cores | 2299 of 2361 MHz on average, so no speed is left |
| Memory | Some program waits for it 6 % of the time |

The main thread had priority -2, its own helpers -4 and -5, in every sample of every log, for Gorilla Tag and for Beat Saber. The base's `q2vraffinity` gives -4 to a game's threads, but leaves alone those that already have a priority, and the main thread does. So the thread that everything waits for came after its helpers.

| Change | What to look for in `kernel.log` |
| --- | --- |
| On the Quest 3 a game's main thread gets -8 when it is one of its three busiest: after the compositor (-10), before vrserver (-5) and its helpers. `touch /var/lib/q3s/nogamefirst` switches off all priorities for games | `main thread in 4 s: ... priority -8`, fewer times `pushed off its core`, less `waited for a core` |
| For one second a minute the kernel notes which program took the main thread's core | `who pushed the main thread off its core` |

**Result, 2027-01-01 04:24**, log `steamos-own-20270101-042400`. The wearer thinks it stutters less and feels smoother. Tracking, controllers and sound are normal. The run ended after 5 minutes because the battery was empty, so there are only two measurements in the game, and Beat Saber was not tried.

| | Before | After, 01:27 | After, 01:28 |
| --- | --- | --- | --- |
| Time between two pictures, on average | 33.3 ms | 35.4 ms | 26.4 ms |
| Of 128 pictures, shown for 3 refreshes or more | 29 | 37 | 13 |
| Main thread waited for a core, in 4 s | 248 ms | 298 ms | not measured |
| Pushed off its core, in 4 s | 7032 times | 7259 times | not measured |

The priority arrives (-8), and no helper of the game is among the programs that interrupt the main thread most. But it is interrupted as often as before, so the numbers do not prove a gain. It may be the place in the game. In one second in the room there were 1766 interruptions, by SteamVR's compositor (`RenderThread` 244, `vrcompositor` 124), the controllers' and sensors' chip (`syncboss:spi_th` 188), tracking (`q2metapose` 136, `IOTmotion` 85), the graphics driver (`kgsl_hwsched` 71) and sound (`data-loop.0` 68). All of them have to go first. What is left to try is to keep them on other cores than the main thread (test 54).

**The battery** started at 8 % (the other gauge said 15 %) and lost 2.3 to 2.9 A in the game. That other gauge fell from 12 % to 1 % within 83 s. SteamOS then stopped by itself, in order.

## Test 54: a core for the main thread alone

Tried on the headset, the result is below. Only on the Quest 3, in `q2vraffinity`:

| Change | What to look for in `kernel.log` |
| --- | --- |
| While a game's main thread is among its three busiest and uses 30 % of a core or more, it stays on core 5. Every other thread that may run on all cores, or on the four fast ones, loses core 5. Threads that chose other cores keep them, and so do the kernel's threads that are tied to one core | `quest3-cores: core 5 is for the main thread N alone, N threads moved`, `main thread in 4 s: ... on cores 5` |
| New threads of the game start on core 5 too, because they inherit it. They are moved away within a second | |
| When the main thread rests or the game ends, everything goes back | `quest3-cores: core 5 is for everyone again` |

`touch /var/lib/q3s/noowncore` switches it off within 5 seconds, also in a running game.

Good: `who pushed the main thread off its core` names far fewer than 1766 times in 1 s, and `waited for a core` is well below 298 ms. Bad: SteamVR's compositor has three fast cores instead of four, so watch `compositor CPU`, `dropped` and the tracking. Interrupts of the hardware itself are not moved.

**Result** (2027-01-01, log `steamos-own-20270101-045522`)

| | Before | Now |
| --- | --- | --- |
| Gorilla Tag, average time between pictures | 33.3 ms, with the priority alone 35.4 and 26.4 ms | 24.6 and 23.0 ms |
| The main thread waited for a core | about 7 % of the time | 0.8 % |
| It was pushed off its core | about 1800 times a second | about 320 times a second |
| Beat Saber, average time between pictures | | 15.7 to 18.5 ms |

The measurements are short (128 pictures each) and the places in the games differ.

**Recording** stayed on the video chip: 4095 pictures of 3840x2160 in 84 s, none went to the processor. The owner found it much smoother than before. One measurement of Beat Saber near its end had 29 ms between pictures on average, 83 ms at most.

**Open**

- Tracking glitched at times in Beat Saber. The log does not show why: jumps are only measured in the first minute after waking. "bad magic from MCU" comes 2 to 3 times a minute in every run, also before the own core. SteamVR has one fast core less now, to be compared with `/var/lib/q3s/noowncore`.
- Beat Saber's process ended with signal 11 in a helper thread (`TracingMuxer`) at 1152 s. Whether the game was being closed then is not known.

## Test 55: hands stay where they are through short gaps

In Beat Saber the sabers sometimes jumped or froze while the world stood still.

What the logs show:

- When Meta's tracker has no position for a hand, the SteamVR driver used a guessed arm position at once, and went back when the tracker had the hand again. In all logs together that happened 81 times in a way that can be measured: 58 gaps were shorter than 1.5 seconds, some only 2 ms.
- Several gaps lasted about 3 seconds. `q2metapose` looks through the tracker's memory every 15 seconds. A controller that could not be read at that moment was forgotten and only looked for again 3 seconds later.
- The gaps were seen in Gorilla Tag and in the menus. The log of the Beat Saber session does not hold the driver's lines of that time, so that they are the cause there is likely but not proven.

What changed:

- `driver_q2hmd.cpp`: a hand goes on in its direction for a moment, slows down and stays there, for up to 1.5 seconds. A controller that is switched off still goes at once.
- `metapose.c`: a known controller is kept for 10 seconds when the search does not see it.
- Both count the gaps. `q2metapose` also writes what the tracker's record said when a hand was lost, which should show why it happens.

Tests: `tools/test_controller_gaps.py` and `tools/test_q2_touch_loss.py`. Both fail with the code from before. They now run in the GitHub build.

Result: no jumping or frozen sabers in Beat Saber, and the hands in Gorilla Tag feel normal.

The log says what happens when a hand is lost: the flags of the tracker's record go from `8f` to `8d`, with the record still valid. In 10 minutes the left hand was lost 9 times and the right one 12 times. That includes the times the controllers lay still. What the missing bit means exactly is not confirmed.

## Streaming from a PC (right colours, two menus and not smooth yet)

What was there, read from SteamOS's disk, Steam's logs and the published source of the video driver:

- SteamVR on SteamOS has Valve's streaming client, `vrlink`. It was started on 31 December from Steam's menu and opened its sound and microphone streams.
- It asks `vrdevice_path video_decode` for the decoder. On a 5.10 kernel that script answers `/dev/video0`, which does not exist here. The Quest 3's decoder is `/dev/video32`.
- The client maps the driver's memory for the packets. The driver takes only dma-buf memory, as with the recordings.
- The client calls the packed 8-bit picture `Q08C`, the driver `Q12C`. Both know `Q10C`.
- The driver's rules are otherwise those of mainline Linux, so most of the Quest 2's bridge is not needed: size changes, restarts and events are the driver's own.

What was made:

| Part | What it does |
| --- | --- |
| `quest3/src/decoder.c` | The bridge, loaded into the client only. Gives it packet memory it can map, translates the picture format, and waits for the last picture of the old size before a new one starts |
| Settings in it | Pictures at once and one by one, real-time priority, 90 a second. They are set again after the codec is chosen, because the driver forgets them there |
| `quest3/src/decoder_check.c` | Decodes a file with the same calls as the client and looks at the pictures |
| `quest3/steamos-video` | Loads the driver, for `record` and `stream`, with the restart after a crash switched off first |
| `stream on` | Encodes test pictures as HEVC, decodes them and compares them. Only if they are right can the client use the decoder, until SteamOS restarts |
| `stream check` | The same with a size change in the middle of the stream |
| `stream off` | Back to before |

Two ideas are from the Quest 2's streaming in this repository's history: the line in Valve's `run_vrlink.sh`, and the cheaper lens shader, because only that one turns the PC's raw colours into a picture. The shader has a price: while `stream` is switched on, the lenses' colour fringes are not corrected, in normal games too. It is read when SteamVR starts.

First try on the headset (2027-01-01): `stream on` said that the test failed.

| Test picture | Result |
| --- | --- |
| 1280x736 | 60 of 60 right, 1.9 ms each from packet to picture, 4.2 ms at most |
| 2880x1600 | 180 packets for 60 pictures, all damaged. The chip's firmware reset the decoder three times. No kernel crash |

The likely cause is the test program, not the bridge: the encoder seems to write a large picture in three parts, and the program sent each part as if it were a whole picture. It now keeps the parts of a picture together. The made-up chip has pictures in two parts since then, and the old program fails with it.

Second try (2027-01-01): `stream on` passed.

| Test picture | Result |
| --- | --- |
| 1280x736 | 60 of 60 right, 1.9 ms each, 4.1 ms at most |
| 2880x1600 | 60 of 60 right, 6.5 ms each, 12.4 ms at most |
| 2880x1600, packed | 60 of 60 decoded, 6.2 ms each, 7.7 ms at most. Its contents are not compared |

SteamVR was then restarted for the colours, and the screens went black and stayed black. No stream was tried. That was not the decoder, but three older faults that a second start of SteamVR brings out:

| What happened | Why | Now |
| --- | --- | --- |
| The headset fell asleep 8 s into the start | It had been off the head for 60 s. The timer did not know that SteamVR was starting | The 60 s count from the moment SteamVR runs |
| The picture stayed black after waking | SteamVR asked for the display during the sleep, and `q3skms` refuses that while the screens are blank. SteamVR's display layer asks only once | `q3skms` accepts it, and its pictures appear after waking |
| No head tracking from Meta's tracker | `island-inner.sh` stops when a program uses the SyncBoss. The sleep timer holds the wear sensor's file open, which the check counted too | The check leaves out the wear sensor |

The last one would have hit every second start of SteamVR since sleeping by itself was switched on. Seen in the log: the times, the order, and the tracker ending 0.1 s after its start. The refusal and the sensor are from reading the code, not from a message. Steam crashed once at the same start and came back by itself, the cause is not known.

Tests: `tools/test_boot_memory.py` (start during sleep, waking, picture), `tools/test_q2sleep.py` and `quest3/test_tracking.py`. Each fails with the old code. Not tried on the headset yet.

**Third try: `stream check` passed too** (small, large, small again, 180 of 180 pictures right). A stream from the PC was started, but SteamVR there stayed at "waiting for a wireless headset". The headset gave up after 15 s and no picture was ever sent.

- The network and the decoder were not the reason: the PC received the headset's name and both controllers, and the headset had the decoder open and waiting.
- The PC's driver (`driver_vrlink`, SteamVR 2.19.7) activates a headset only if its list of refresh rates is not empty. Its log shows the list as empty. It does not name this condition: the line "Re-requesting static props" shows a 1 for everything it prints. Found by reading the program's code.
- Valve's client takes the list from the headset's own SteamVR. Our driver only filled it with the Quest 2's setting for streaming (`pcvr`), which is never on here.

Now `driver_q2hmd` always names the refresh rate in use (72 or 90 Hz) on the Quest 3. The same value was set by this project's earlier streaming for the Quest 2 (commit `8b25605`). Test: `tools/test_stream_rates.py`, fails with the old driver. The log now also keeps more lines of Valve's client.

**Fourth try (2027-01-01): the PC connects and its picture arrives.** It was pink, followed the head badly, was not smooth, and two Steam menus were open. Two streams of 36 s and 24 s.

| What was seen | What the logs and SteamVR's files show | Now |
| --- | --- | --- |
| Pink | The PC's picture is raw YCbCr. SteamVR's shader for a picture with a menu over it (`distort_ps_achromatic_layered`) does not convert it, and SteamVR complained at every picture (`S_SPATIAL_ENCODING == 0`). Its shader without a menu converts, but leaves out the step to linear light, so the picture would be too bright | `quest3/src/stream.frag` replaces both, only if their checksums are the known ones. `stream off` and a start of SteamVR bring the originals back |
| Two menus | The driver and `q2vrdash` keep the menus apart while `/dev/shm/q2pcvr.on` exists. Nothing on the Quest 3 made that file | `quest3/stream-watch` makes it while Valve's client runs. Right Oculus button: the headset's menu. Left Menu button: the PC's |
| Not smooth, first stream | The network was fine for 15 s (1 of 1080 pictures with a fault), but in that time about one picture in five was skipped or shown twice in the headset. The client ran among all other programs, like any of them | `stream-watch` puts it on the fast cores, before games and Steam, and its network threads before that. Whether this is the cause is not proven |
| Not smooth, second stream | The network: 176 of 1010 pictures were never sent, the rate fell from 199 to between 13 and 21 Mbit/s, and messages from the headset were lost, which carry the head's position | Wi-Fi does not save power during a stream. The PC was on Wi-Fi too, with a one-antenna card, so every picture went through the air twice. A network cable from the PC to the router should help most |

The first stream ended because Valve's client crashed (signal 11), after the PC had heard nothing from it for about 3 s. The cause is not known. `stream-watch` now writes the client's last lines and, if SteamOS kept one, the crash's call list into the log, with the busiest threads and lost packets.

The shader follows the Quest 2's (`q2pcvr.frag` in commit `e80e344`), with the layout of today's SteamVR, read from its own shaders. `quest3/test_stream_shader.py` draws with it and compares colours, both parts of the picture, a menu, and the headset's own games. It passes on the PC's graphics card. The shader is compiled on GitHub.

**Fifth try (2027-01-01, a stream of 2 minutes 39 seconds): the colours are right, with and without a menu.** Two menus were still there and it was not smoother. The owner ended the stream.

- **`stream-watch` ran but never noticed the stream**, so the menus, the priorities and the Wi-Fi setting were as before. It looked for a process named `vrlink`. The client has a thread name `vrlinkrunthread`, and its main thread probably takes that name. Now it goes by the command that was started. The test has such a process, and the old version fails with it.
- **The stream goes over the USB cable**, without anything made for it: the PC counted 4755 MB sent over the cable's network, and 1618 MB over Wi-Fi in all the days since its start. The client probably uses the cable's IPv6 addresses. The PC first names its Wi-Fi address as the "primary link", so a part may still go through the air. `stream-watch` now logs how much arrives each way. So the table above is wrong to blame Wi-Fi for the second stream: which way that one went is not known.
- For the first 2 minutes about 1 picture in 100 had a fault, at up to 350 Mbit/s. The PC often called the decoding slow. After a menu was opened it got much worse: in the last 15 s of the count 156 of 1093 pictures were not sent and 267 were drawn for a wrong head position. That fits a client that has to share the processor with Steam's menu, which `stream-watch` is meant to prevent. Not proven.
- At the end the client crashed again (`V4L2MediaThread`, signal 11).
- **Green lines on the floor after the stream.** SteamVR draws an empty room with a tiled floor and lines at the tiles' edges when no game runs, and that is probably what was seen. Not proven, nothing changed.

**Sixth try (2027-01-01, a stream of 55 seconds): still two menus, still not smooth, the green lines only after the stream.** The helper noticed the stream this time: 184 Mbit/s came over the cable, 22 over Wi-Fi, no packet was lost in the headset's network.

- **The way from the PC is good now.** The PC counted 1081 and 1080 pictures in two stretches of 15 s, "no problems" in both. Slow decoding went from 4457 of 11274 pictures to 8 of 4116. At the end 205 pictures were held back.
- **The stutter is made in the headset, in the last step.** Of 128 pictures SteamVR showed 25 not at all and 25 twice. It was 12 to 27 in all earlier streams too, and 0 without a stream. The client takes its newest picture as soon as SteamVR's wait ends and hands it over 0.1 ms later. By SteamVR's own times that is 5.1 ms before the start of a frame, and SteamVR picks pictures up 5 to 7 ms before it. So a small delay on either side decides whether a picture is missed. `decoder.so` now lets the client wait 5 ms longer (`quest3/src/decoder_pace.h`, `QUEST3_STREAM_WAIT` in `stream-env`), which puts it in the middle. The moment SteamVR picks up stays the same, so this should add no delay. `VRLINK_SUBMIT_DELAY_US` in Valve's start script does nothing: no program here reads it.
- **Two menus: the PC did not know this headset.** SteamVR has one shared menu for both (`SteamVRClientUnified`). The headset's side had it on already and sent its state. The PC's `driver_vrlink.dll` switches it on only for a headset with the model name `Steam Frame` or `deckard`; every other one is a `ThirdPartyClient` with a menu of its own. Read from the driver's code and from `vrwebhelper_systemui.txt`. The headset's driver now gives the name `Steam Frame` (`quest3/image.py`). Games and Steam on the headset see that name too. The PC then also expects eye tracking, which the Quest 3 does not have: if the sharp part of the picture is not in the middle, that is why.
- The two buttons for two menus are gone: both open the one menu, as without a stream. Otherwise the helper would close the shared menu again.
- While the headset's menu is open, the client asks the PC's game to pause and to draw less. That is Valve's own behaviour.
- **Green lines:** not explained yet. The log now says when SteamVR shows the edges of the play area ("measured: SteamVR shows the edges of the play area"). If it says no while the lines are there, they belong to SteamVR's empty room.

The wait is compiled on GitHub, the rest is not.

**Seventh try (2027-01-01, a stream of 70 seconds): one shared menu, but wrong colours and not smoother.**

- **One menu works.** The PC's SteamVR switched to `SteamVRClientUnified`, and its windows are in the headset's menu.
- **Wrong colours: 10-bit video.** The PC uses its "Steam Frame profile" now and says `Using 10bit mode: 1`; all earlier streams said 0. The chip's driver still calls the picture 8-bit, so the client takes its 8-bit way and shows 10-bit data wrongly. The client has a 10-bit way (`Q10C`, `G10X6_B10X6R10X6_2PLANE_420`), but Turnip (Mesa 26.3.0-devel, 4e1e46921e) handles the 8-bit format in 13 places of its code and this one in none, so 10 bits would need work in the graphics driver. SteamVR on the PC has a setting for it: `"driver_vrlink": {"10bit": false}` in `steamvr.vrsettings`. The owner chose to leave the PC alone.
- **First fix in the headset, was not enough (see the eighth try).** The bridge reads in the video itself whether it has 10 bits. If so, it asks the chip for plain 8-bit pictures (`NV12`) instead of packed ones, and tells SteamVR so: the client calls them packed, so the bridge corrects that description on its way to SteamVR (`quest3/src/decoder_hand.h`). That the chip turns 10 bits into right 8-bit ones in this format is an assumption. `stream on` tests it with a real 10-bit video (`ten.h265`, made in the GitHub build) and says what it got; if it is wrong, it also decodes the video with all 10 bits (`P010`), which was exact on the Quest 3S.
- **The wait of 5 ms was wrong and is removed.** It did what it should: pictures reached SteamVR at -1.3 ms instead of -5.1. Still 19 of 128 were not shown and 19 shown twice, later 25 and 26. The PC now counted 4 to 10 pictures in 15 s as not displayed, before it was none. So the moment of handing over is not the cause. The client asks SteamVR evenly, 720 times in 10.0 s.
- The cause of the stutter is open. During a stream the log now has the timing every 10 seconds instead of every 60, and for 48 pictures each on its own: how often it was shown, when it came in, when SteamVR picked, and the graphics chip's time ("measured pictures").
- **Green lines:** up to the end of the log SteamVR never showed the edges of the play area. Whether the lines were there in this run is not known.

**Eighth try (2027-01-01, log `steamos-own-20270101-134655`): the chip's 8-bit pictures are wrong, its 10-bit pictures are exact.**

- `stream on` decoded the 10-bit test video. As 8-bit pictures 0 of 60 were right: brightness 202 instead of 50, which is the lower 8 of the 10 bits (50 x 4 + 2). As `P010` with all 10 bits 60 of 60 were right, 1.9 ms each. The colours in the stream were wrong in the same way, the shapes were right, so SteamVR does take the plain pictures.
- **New fix, not tried on the headset yet.** The chip gives `P010` into the bridge's own memory, and the bridge turns each picture into 8 bits in the client's memory, with three threads (`quest3/src/decoder_ten.h`). How long that takes for 1216x4864 is not known; the log says it ("10 bits turned into 8").
- **Stutter, no better and no worse with the menu open.** In the 13 measurements from 10:51 to 10:55, 15 to 25 of 128 pictures were not shown. The single pictures show two states. Normally SteamVR is done picking at about 12.3 ms. When it shows a picture twice it is done at about 11.0 ms, and stays so until one picture is left out. It looks like a limit at about 11 ms that the newest picture just makes or just misses. What holds the picture up until then is not known, and this reading is not proven.
- Green lines on the floor again after the stream, cause open.
- The client crashed again when the stream ended (segmentation fault). A second stream started 15 s later.

**Ninth try (2027-01-01, log `steamos-own-20270101-141553`, a stream of 49 seconds): the colours are right, in the game and in the menu.**

- `stream on`: 60 of 60 pictures of the 10-bit test video were right, 2.3 ms each. In the stream turning one picture of 1216x4864 into 8 bits took 1.8 to 2.0 ms on average after the first second, 3.4 at most.
- The PC now calls most pictures `DecodeSlow` (1030 of 1073 in 15 s), which it did not before. It still counted none as not displayed in the second and third stretch.
- The buttons, sticks and the lens wheel work with the merged pull request 1.
- **Stutter:** 14 to 23 of 128 pictures not shown, as before. The wearer was not sure, perhaps a little smoother.
- **New, not tried yet:** the bridge looks for the best moment itself (`quest3/src/decoder_steady.h`). After 5 s it tries waits of 0 to 12 ms for 3 s each, asks SteamVR each time how many of the last 128 pictures were not shown, and keeps the best one. It stays at 0 if none is clearly better. If it gets much worse later it looks again. The log has all seven numbers ("pictures left out"), also if none helps.
- **The picture froze for a while until the Steam menu was opened.** Cause open. Before the menu was opened at 14:18:53 the PC counted 1073 pictures in 15 s and none as not displayed, so they kept coming; whether the game itself stood still is not known.
- **Green lines:** a photo shows a green rectangle whose lines lie on the tiles of SteamVR's empty room. It looks like the play area marked on that floor, and not like a fault of the picture. What switches it on after a stream is not known; SteamVR says the edges of the play area are not shown.

**Tenth try (2027-01-01, log `steamos-own-20270101-143151`, a stream of 174 seconds): the colours stay right, waiting does not help against the stutter.**

- The search for the best moment ran twice. Pictures not shown of 128, for waits of 0, 2, 4, 6, 8, 10 and 12 ms: 21, 21, 20, 10, 11, 20, 17 and later 23, 14, 24, 27, 21, 21, 26. The 6 ms it kept first then gave 18 to 26, the 2 ms it kept later 12 to 28. That is chance, so the search is taken out again.
- **The stutter is not caused by streaming.** Gorilla Tag on the headset itself shows the same pattern in the log `steamos-own-20270101-123310`: 12 of 128 pictures not shown and 12 shown twice. SteamVR without a game has none. So pictures get lost between any program and SteamVR, and this also explains at least part of the stutter in the headset's own games.
- During the stream the display layer's own numbers were not logged, so whether every refresh got a picture is not known for it.
- **The world stood still while the Steam menu did not**, before a game was started on the PC. The wearer says it still followed the head. In the first stretch the PC counted 583 of 996 pictures as mispredicted, later almost none. Cause open.
- The green grid is only there after a stream, not before. What switches it on is not known.

**New, not tried yet, measurements only:**

- The display layer (`image/src/layer/q2handover.h`) counts at each refresh how many new pictures another program finished since the last one, and how long before. The log has it as "hand-over". If a picture is missing there, the program or the graphics chip was late; if none is, SteamVR leaves it out itself.
- The bridge (`quest3/src/decoder_same.h`) counts pictures from the PC that show the same as the one before. With a moving head this tells whether the PC sends a still world.

**Eleventh try (2027-01-01, log `steamos-own-20270101-151511`, Gorilla Tag on the headset, then a stream of 169 seconds): the changed display layer runs without trouble, but it measured the wrong program.**

- All "hand-over" lines belong to one of SteamVR's own menu programs, which draws rarely. At most four lines were written every 10 seconds, in the order of the counters, and the menus come first. Now the three programs with the most new pictures are written down, menus that draw rarely are left out, and a program that only counts (Android's driver) is shown too. New as well: how long the graphics chip took from being asked until it was done.
- Gorilla Tag on the headset stuttered differently from the stream, says the wearer. SteamVR agrees: a new picture came every 24 to 34 ms on average, unevenly, while the stream's come every 13.9 ms and 17 to 28 of 128 are not shown. So the headset's own game was too slow here, which is another fault than the stream's. In the tenth try's comparison the game drew at full speed.
- The world froze again before a game ran on the PC. It stayed in place when the head turned and recovered by itself. Of the PC's pictures in the 20 seconds before the menu was opened 156 and 111 of 720 showed the same as the one before, otherwise 0 to 18. So the PC kept sending new pictures, with more repeats than usual; a still head gives repeats too.
- The PC's SteamVR lists no game during this stream.

**Twelfth try (2027-01-01, log `steamos-own-20270101-154054`, Gorilla Tag on the PC, a stream of 294 seconds): the pictures get lost in the headset, and SteamVR changes its mind about when to show them.**

- The PC is not the cause. Its SteamVR counts 72 pictures a second from Gorilla Tag, no packets were lost, and for most of the game no picture was a repeat. In the headset 12 to 29 of 128 were not shown and as many were shown twice. The wearer saw it stutter the whole time.
- The display is not the cause either: 720 presents and 720 flips every 10 seconds, each exactly one refresh apart.
- SteamVR switches, every 2 to 20 pictures, between showing a picture at the refresh it predicted and one refresh earlier. Each switch leaves a picture out or shows one twice. Why it switches is not known. From `vrcompositor` (read only): it takes the newest picture only if that was predicted for exactly the coming refresh, otherwise an older one.
- The "hand-over" lines cannot show the stream: `stream-env` switches the display layer off for Valve's client, so its pictures are not counted there.
- The refresh numbers our layer gives SteamVR were read again in the source and look right. That they never jump is not measured.
- The world froze again, after the game had started, the wearer thinks. Around that time 318, 60 and 68 of 720 pictures were repeats. That fits in part, the cause is open.

**Thirteenth try (2027-01-01, log `steamos-own-20270101-160048`, Gorilla Tag on the PC, a stream of 123 seconds): planning ahead does not help.** SteamVR has a setting for each program, `additionalFramesToPredict`. During the stream `q2vrdash` tried 0, 1 and 2 and would have kept another value than 0 only if it was clearly better. The counts for each value are lost: `steamos-status` only passes on lines with certain words, and the new ones had none of them. But SteamVR's own numbers show 16 to 28 of 128 pictures not shown from the first to the last measurement, so none of it cured the stutter. The wearer saw no change and felt the hands late; whether the setting caused that is not known. It is taken out again. The world did not freeze this time.

- Read again in the log of the tenth try: a wait of 6 ms moved SteamVR's "frame ready" from -5.2 to -0.2 ms, and as many pictures were lost. So the moment of handing over is not the cause.

**Built for the next try: the client with our display layer.** Programs tell SteamVR through a shared signal (a timeline semaphore) that the graphics chip has finished a picture. The graphics driver cannot share such a signal between programs; the display layer does it instead, for SteamVR, Steam and the headset's games. Only Valve's streaming client ran without the layer, since the Quest 2 version. So SteamVR may never learn when its pictures are finished. That is a suspicion, not proven. `stream-env` now switches the layer on, without its changes to the layout of pictures. If the client ends within 20 seconds, the next stream runs without the layer again. The log now also gets the client's messages about these signals, and the "hand-over" lines should show the stream's pictures.

**Fourteenth try (2027-01-01, log `steamos-own-20270101-161540`, Gorilla Tag on the PC, a stream of 82 seconds): the client runs with our display layer. Smoother, says the wearer, but not proven.**

- It connected at the first try, the colours are right, the hands no longer feel late.
- Pictures not shown of 128: 20, 17, 10 and 12, on average 15. The eight streams before with three or more measurements had 19 to 21 on average, single ones as low as 12. Four measurements are too few to tell this from chance.
- **Something else was different too.** The PC measured a ping of 0.0 ms and a bandwidth of 0.0 Mbit/s, and sent only about 20 Mbit/s over cable and Wi-Fi together instead of 134 to 263 over the cable. It counted 5709 of 6100 pictures as mispredicted (35 to 621 a stream before) and 145 as not displayed (8 to 71 before). A ping of 0.0 was also measured once in the tenth try, without the layer, in the stream whose world stood still at first. So it is open whether the layer causes this.
- The suspicion about the signals is not confirmed: the "hand-over" lines still show no pictures of the stream, and the client's log has no message about signals.

Next: the same start image once more, for longer. If the ping is 0.0 again, the layer is the likely cause.

**Fifteenth try (2027-01-01, log `steamos-own-20270101-162426`, the same start image, 67 seconds and a second short stream): the display layer does not help.**

- Pictures not shown of 128: 24, 19, 26 and 21, as many as without the layer. The wearer saw it stutter again. The PC measured a normal ping (1.1 to 6 ms) and sent 237 Mbit/s over the cable, so the layer is not the cause of the ping of 0.0 in the fourteenth try either.
- So the smoother stream before was not the layer's doing. It was the one in which the PC sent about 20 Mbit/s; whether that made it smoother is not known.
- No "hand-over" lines and no messages about signals this time either. The layer is taken out of the client again.
- **The world froze around the start of Gorilla Tag on the PC.** The game connected to the PC's SteamVR at 16:26:42, and in the 10 seconds up to about 16:26:58 the PC sent 209 of 720 pictures that were the same as the one before; in most other stretches it was 0. So the freeze looks like the PC repeating its last picture while the game loads, not like a fault in the headset. That it is the same for every freeze is not proven.
- The stream ended because the wearer opened the menu and closed it, not by a crash.
- Open suspect: with `enableLinuxVulkanAsync` the graphics chip itself chooses late which picture to show. Switching it off (`vrasync` 0) is no way to test that: without it SteamVR ended at its start on this headset (test 10).

**What SteamVR decides for each picture, as built for the next try.** During a stream `q2vrdash` writes every 10 seconds, for the last 128 pictures: how often each was shown, for which refresh it was planned, when it was first seen and whether that was wrong ("measured choice"). The times of the pictures are put side by side for steady stretches and for the moments before a picture is shown twice or left out. Beside it runs a check of SteamVR's refresh counter ("measured refreshes"): whether the number and the time it gives ever disagree. It changes nothing about the stream. The old list of single pictures is gone; only 40 lines a minute reached the log and a stream wrote about twice as many, so parts of the earlier measurements were missing. Now it is 90.

**Sixteenth try (2027-01-01, log `steamos-own-20270101-163355`, three minutes of Gorilla Tag): SteamVR draws twice in some refreshes, and each stutter is that second drawing starting or stopping.**

- 12 to 29 of 128 pictures were not shown in 18 of 20 measurements. In the first and the last one the stream gave no pictures of its own and nothing was lost. The wearer saw it stutter the whole time.
- There are two steady states. In one SteamVR calls each picture wrongly shown (`1001`), in the other rightly (`1110`). Going from the first to the second shows a picture twice (`2111`), going back leaves one out (`0000`). Nothing else ever happens, and each state lasts 1 to 54 pictures.
- In the right state SteamVR's drawing is finished at 11.2 ms, as planned. In the wrong state it is finished later by exactly the time of one drawing (12.3 ms with 1.1 ms of work, 13.5 with 2.1). So there it draws a second time.
- The moment a picture arrives does not separate the two states, in this log or in the tenth try, where it arrived 5 ms later.
- From `vrcompositor` (read only): its loop `UpdateAsync` waits for new pictures and ends that wait early ("running start"), by an estimate from its own last times. What makes it draw a second time was not found in the code.
- The check of the refresh counter wrote nothing: it only looked for SteamVR's older interface when the newest was missing. Repaired.

**Seventeenth try, 2027-01-01 16:50: SteamVR without that early end does not help.** Log `steamos-own-20270101-165034`. SteamVR's command `async_mode_running_start_toggle` was switched to and fro every 30 seconds during a stream. Not shown: 721 of 4568 pictures with the early end (15.8 %), 714 of 4427 without (16.1 %). The trial is taken out again. The refresh counter is fine too: number and time never differed by a whole refresh, 1.8 ms at most.

**What Quest1-SteamOS found, compared with the Quest 3.** Its `docs/performance.md` describes a SteamVR that drew 74 times a second on a 71.8 Hz screen, because the layer answered the wait for the next refresh at once. That is not so here: 720 waits in 10 s are registered and answered, all at the refresh. The thread that waits wakes up too late up to 66 times in 10 s, but pictures also get lost in streams where that never happens. Its stream got smooth with its own program in place of SteamVR's last step (Monado) and with changes to the times the client tells the PC.

**The times the client tells the PC are not the cause.** Quest1-SteamOS made its client take each picture later and tell the PC that time. There it cured 2.6 left-out pictures a minute. Here it is 12 to 29 of every 128, and the PC's pictures arrive evenly, 5.0 to 5.3 ms before the start of a frame, also when SteamVR leaves one out. So nothing was changed there.

**New suspicion: SteamVR hears that its own picture is finished right at the start of the next refresh.** SteamVR waits for that message (`vkWaitForPresentKHR`). Our display layer sends it when the graphics chip has copied the picture, not when the picture is on the screen (`Q2VR_PWFLIP` 0, from the Quest 2 version). SteamVR hands over 10.9 ms after a refresh. In games and streams the copy mostly takes 2.6 to 3.3 ms, so the message comes at about 13.8 ms and the next refresh at 13.9. Chance then decides before or after, which would give the two states of the sixteenth try. Without a game the copy takes 6 to 8 ms and nothing is lost. But the graphics chip also runs slower without a game, and no game gives SteamVR pictures to lose, so this is not proof. One measurement (`steamos-own-20270101-181142`) has 19 lost pictures beside a copy time of 6.7 ms; the two were not measured at the same moment.

**Tried in `steamos-own-20270101-193029`: the moment of that message is not the cause.** During a stream it came as before, 2 ms after the next refresh, or at once, 10 seconds each, four rounds. Not shown: 406 of 2366 pictures as before (17.2 %), 385 of 2352 after the refresh (16.4 %), 462 of 2350 at once (19.7 %). The message did move, to 15.9 and to about 12 ms. The wearer saw it stutter all the time. The trial is taken out again, and the display layer built before it is back.

**Frozen a few times in that stream, in Gorilla Tag: most likely the PC sent no new picture.** In the first half minute, while the game started, pictures were missing and repeated:

| Seconds since SteamOS started | Time for 720 pictures (10.0 s is right) | Same as the one before |
|---|---|---|
| 121 to 132 | 10.73 s | 31 |
| 132 to 143 | 10.38 s | 40 |
| 143 to 153 | 10.03 s | 0 |
| 153 to 163 | 10.19 s | 1 |
| 183 to 193 | 10.12 s | 0 |
| the other ten | 9.99 to 10.07 s | 0 to 2 |

The PC's own count fits: 1006 pictures in 15 seconds at the game's start instead of 1080, 15 of them with the game too slow, later 1075, 1062, 1074, 1077 and then 1080 to 1082. No packet was lost. The headset showed no measured picture longer than 3 refreshes, but that covers only part of the later stream. Why the PC stood still, and whether these are the freezes the wearer saw, is open. The wearer says the whole picture froze.

**A check that misses no stop** (`Stops` in `q2vrdash`). SteamVR keeps its last 128 pictures, 1.8 seconds. During a stream they are now read every half second, so every picture is looked at. The log gets a line "measured stop" with the time since the start of the stream when

- a picture stays for 5 refreshes or more, or SteamVR starts none for more than 70 ms;
- an old picture is shown again, or the head's position is lost, for 10 refreshes or more;
- hardly any data comes from the PC, or the video chip hardly works, for a quarter of a second (bytes received on cable and Wi-Fi, and the chip's interrupts);
- SteamVR does not answer the check itself for half a second.

Once a minute "measured stops" says how many pictures were looked at and how many were missed, so silence means something. It does not see a picture that the PC repeats at full speed; the decoder bridge counts those (`show the same as the one before`). It changes nothing in the stream and needs no GitHub build. The video chip's interrupts carry `vidc` in their name on the headset: 162 to 176 a second.

**Tried in `steamos-own-20270101-195637`: the freeze at the start of the game comes from the PC.** All 7805 pictures of the 107 s were looked at, none missed. After the first seconds of connecting it found:

- At 6.8 s hardly any data for 0.79 s, and the same old picture again for 57 refreshes, which is 0.79 s too. At 8.7 s hardly any data for 0.51 s. In the 10 seconds around it 80 of 690 decoded pictures were the same as the one before.
- In the same seconds SteamVR on the PC handed the picture over to Gorilla Tag (19:58:48 to 19:58:50 on the PC's clock, about 1 s ahead). The PC counted 906 pictures in those 15 seconds instead of 1080.
- At 46.7 s an old picture again for 17 refreshes (0.24 s). Nothing else until the end.

The motion sensors went on all the time and no packet was lost, so the headset only showed what it got. The wearer saw the picture stick to the head; why it was not held in place in the room is open. Nothing was changed on the PC. The short stutters, 10 to 20 % of the pictures not shown, are another matter and still open.

In that log the check still called an old picture "the head stood still or was lost". Now it says which of the two it was.

**Tried in `steamos-own-20270101-214230`: no freeze, but worse, most likely because of the cable.** A stream of 131 s. The wearer saw no freeze, found it worse than the last one, and saw the green grid again after the stream.

| | Last stream (`195637`) | This one |
|---|---|---|
| Pictures not shown | 15.5 % | 16.6 %, the same within chance |
| Data over the cable during the game | 199 to 244 Mbit/s | 252 to 296 Mbit/s |
| Slow on the connection, the PC's count in its worst 15 s in play | 21 of 1081 | 527 of 1079 |
| Slow to decode, the same 15 s | 91 of 1081 | 589 of 1079 |
| Pictures drawn for a wrong head position, the most in 15 s in play | 16 | 26 |

- Both streams ran over USB 2 (`link: high-speed`). Its 480 Mbit/s are the raw speed, less gets through. The PC raises its rate by itself and came close to what the cable carries. That explains slow pictures; that it is what the wearer felt is likely, not proven.
- It does not explain the constant small stutter: streams over USB 3 lost as many pictures.
- At the start of the game the PC sent hardly anything for 0.52 s and 0.83 s, as last time, and 108 of 720 pictures were repeats. The wearer did not see that as a freeze.

**The cable is USB 3 in some runs and USB 2 in others.** All logs together: 127 reports of USB 3, 150 of USB 2, and it also changes within a run after the connection is made anew. **Better explanation, found afterwards: the port on the PC.** Windows showed the headset in a port that can only do USB 2. In another port it came up as USB 3. The plug's direction may still matter, that is open. First idea, not proven: a USB-C plug fits both ways round, and USB 3 uses other wires in each. Qualcomm's driver (`dwc3-msm`) has a file `orientation` for that; if nobody tells it how the plug sits, only one way round would work. To find out, `stream on` now says which speed the cable has and asks to turn the plug over at USB 2, and the log of a stream has the speed and that file's content. Nothing is written to it.

**The green grid is still open.** At the end of each stream SteamVR logs about 40 times `S_SPATIAL_ENCODING == 0` within 0.3 s, while the last picture fades out, then no more. So that message does not belong to the grid that stays. SteamVR says the edges of the play area are not shown.

The stop check called the time before the stream a stop of 66 s. Repaired.

**Tried in `steamos-own-20270101-215446`, over USB 3: a little smoother, still not playable.** The wearer's words. The log:

- 21 to 30 of 128 pictures were not shown, from the first measurement on, while the cable was USB 3. So the constant stutter does not come from the cable.
- After 26 s **the headset went to sleep in the middle of the stream.** The wear sensor said "taken off" since before the stream began, though buttons were pressed and the headset was in use. The power button woke it 6 s later; 64 s after that it slept again. Why the sensor does not see the wearer is open.
- After 62 s the cable's connection broke and came back as USB 2 (`Abnormal USB Reset received`). Hardly any data came for 6.5 s, and little from then on. Cause open.

**New: no sleep while the head moves during a stream.** When the time is up, `q2sleep` looks at the head's positions of the last 20 s (`/dev/shm/q3heads`). Did the head turn by more than about 4 degrees, it waits 15 s and looks again. Only during a stream, so a headset in a bag still goes to sleep.

**New: a trial of SteamVR without its late second drawing.** Each stutter is a second drawing starting or stopping (sixteenth try). It belongs to SteamVR's async mode. Switching that off before the start was no way, SteamVR then ended for want of the second queue (test 10). Read in `vrcompositor`: it asks before every picture whether to draw async or plain, and the command `async_mode_toggle` changes only the answer, so the queue is there and it can go back. During a stream `q2vrdash` changes every 15 s for 90 s, counts the pictures not shown in both, and keeps plain drawing only if it loses less than 0.7 times as many ("measured drawing"). After the stream it is switched back. If SteamVR ends while it draws plain, it is not tried again until the next `stream on`.

**Tried in `steamos-own-20270101-222851`, over USB 3 for the whole 94 s: plain drawing loses no picture at all, but the PC's picture is pink.**

| | SteamVR as before | Plain |
| --- | --- | --- |
| Pictures not shown | 507 of 2932 (17 %) | 0 of 2840 |
| The wearer | stutters | "a little smoother", pink |

So the late second drawing is the cause of the constant stutter. The headset did not fall asleep, and the cable stayed USB 3. There was one freeze while the game loaded: an old picture for 230 refreshes, 1.4 s into the stream.

Pink means the PC's YCbCr picture reaches the screen unconverted. The sharp middle seems to be missing too; the same shader step adds it. So in plain mode SteamVR draws with another lens shader than the two replaced ones, or the menu shader does not get the mark that says "a PC's video". Reading `vrcompositor` did not settle which.

**New: a count of the lens shaders.** During a stream `libq2vrdisplay.so` writes every 5 s which shaders drew, from which picture into which ("lens: ..."), with a fingerprint (FNV-1a over the words) of the vertex and the fragment shader. Ours are `63490553` (`se2`) and `1ea2764e` (`layered`). It changes nothing in the picture, so plain drawing is still pink in the next try. Needs a GitHub build.

**Tried in `steamos-own-20270101-225027`: the shader behind the pink is found.** Plain lost 0 of 1990 pictures again, as before 397 of 2429. The count shows, once plain drawing has been switched on:

- Our menu shader (`1ea2764e`) draws the PC's picture (1216x4864, two-plane YCbCr) into the screens' picture, as before.
- New: `distort_ps_achromatic_nd_gamma` (`e6557365`) draws the same raw picture into the menus' picture (1520x1644), twice per frame, once per eye. It does not convert it. Our shader then puts the menus' picture on top, so the raw one covers the right one. It also lacks the sharp middle. This stays when SteamVR goes back to drawing as before, so the picture stayed pink.

**New: the raw video is kept out of the menus' picture.** During a stream `libq2vrdisplay.so` leaves out every draw of a two-plane YCbCr picture into anything but the screens' picture. If it is the first draw of the pass, the picture is cleared to transparent in its place, so the menus still have a clean ground. SteamVR's shader file is not touched. The log says "raw video kept out of the menus' picture". Needs a GitHub build.

**New: plain drawing from the start of a stream**, 3 s in, in place of changing every 15 s. It lost no picture in two streams. The guard stays: if SteamVR ends meanwhile, it draws as before until the next `stream on`. The log tells every 30 s how many pictures were not shown.

The headset went to sleep 72 s into this stream: "taken off" for 60 s, and the head had turned less than 4 degrees in 20 s. It woke up by "put on". Whether it was worn meanwhile is open; the log now tells how far the head turned. Data from the PC also stopped several times for 0.4 to 2 s between 22 and 27 s, cause open. The wearer confirmed later that the headset was taken off then, so going to sleep was right.

**Tried in `steamos-own-20270101-232244`: the colours are right and sharp, with the menu open and closed, and no picture is lost (0 of 6518 in 92 s). The wearer still does not find it playable, and it froze.** The log shows two causes that are left:

- **The head is predicted for the wrong moment.** With plain drawing SteamVR hands a picture over 0.8 ms after the refresh, before it was 10.9 ms. That misses the next refresh, so a picture reaches the screens 42 ms after the tick it belongs to in place of 28 (`tick -> on the panel`). The poses were still meant for 25 ms (22 to 34 measured). The world is therefore drawn about 14 ms behind the head: 1.4 degrees at a turn of 100 degrees per second.
- **The cable connection broke off.** 28.8 s into the stream the PC's port suspended and reset the USB connection ("Abnormal USB Reset"). No data came for about 7 s, and the PC counted 467 of 1093 pictures as not received. Nobody touched the plug as far as known. It is the second time (first in `215446`). Whether the cable, the plug or the PC's port causes it is open. In the last 40 s the PC counted almost no loss.

Also seen: the PC calls the headset's decoder slow for about two thirds of the pictures ("DecodeSlow") at about 300 Mbit/s. That adds delay but loses no picture; not looked at yet.

**Tried in `steamos-own-20270101-234038`: a longer prediction is not needed.** For this run `q2vrdash` was to have the head predicted 14 ms further ahead during plain drawing. It was not allowed to write the setting ("Permission denied"), so everything stayed at 25 ms. The wearer still says the world stays in place when turning the head. The change is taken out again.

No picture was lost again (0 of 6205 in 105 s). The world froze when connecting, and the PC's Steam menu did not work. The log shows an old picture without a head position for 186 refreshes at the start, and SteamVR starting no picture several times for 83 to 153 ms just as plain drawing was switched on. Cause open. The wearer sets PC streaming aside here.

**Built for the next try: Quest games (Android apps).** SteamOS runs Android apps with Lepton, Valve's Android in a container, which Steam has already put on this headset. What was missing for the Quest 3:

- **The graphics driver for Android.** `image/prebuilt/q2gpu-android.tar.gz` (Mesa for Android with Turnip, made for the Quest 2 version) lists the Adreno 740 too, but was not in the Quest 3's image; the log said "Valve's Android GPU files in use". It is in now. The start image grows from 88.7 to 95.3 of 96 MiB.
- **The link to SteamVR.** `steamos-root` had switched `q3s-leptonlog` off. It hands SteamVR's sockets to the container and keeps Android's log. It is on now, with a log of at most 20 MB, because the log lies in memory.
- **The starter.** `tools/q2apps/apk.py` only ran on a Quest 2. It runs on the Quest 3 too and tells apps "Quest 3".
- **A command, `apk`:** `apk check` says what is there, `apk get hello` downloads Khronos' small VR test, `apk get brush` Open Brush (both from their makers' GitHub releases), `apk start NAME`, `apk stop`. Everything lands in the log as `quest3-apps`.

The kernel has what Lepton needs: user namespaces, binder with binderfs, ashmem, FUSE, no "paranoid network", no sdcardfs. Not tried on the headset yet.

Limits: games from Meta's store check with Meta's system whether they were bought. That system is not here, so those will mostly not start, and this project does not get around the check. Apps offered as an APK by their makers are the ones to try.

Known gap: in an Android app the left menu button opens Steam's menu in place of the app's, because the compiled driver looks for the Quest 2's name of the service.

**Tried in `steamos-own-20270101-235705`: Android starts, then its main process crashes.** `apk check` finds everything. Lepton 3.3.11 starts Android, the link mirrors SteamVR's three sockets, and after about 10 s `system_server` crashes, in both tries. At that moment it has threads of the OpenGL driver (`libgallium_dri.so`), so graphics had been set up. Without `system_server` Android ends, before the app is installed. The reason is not in the log: `apk` passed on only the last 80 lines, and a crash report begins with the thread that crashed.

**New: `steamos-crash` picks the right lines.** For up to three crashes it passes on the thread that crashed, with signal, message and backtrace, the last 45 lines of that process, and each different error before it once. The whole log is kept in `/var/lib/quest3/apps-logcat.gz` on the headset.

**Found in `steamos-own-20270102-000919`: Android's drawing of its own windows ends the programs.** `com.android.settings` (twice) and `com.android.systemui` ended with "Failed to set damage region on surface …, error=EGL_BAD_ACCESS". Android's `libhwui` calls `eglSetDamageRegionKHR` for each picture and ends the program if that fails. Mesa refuses the call when the buffer's age was not asked for since the last picture, or when a region was already set. Which of the two happens here is not known. `system_server` ended six seconds later; its own message was not in the log, so the same cause is likely but not proven.

**Tried in `steamos-own-20270102-001821`: that error was only a consequence.** With `debug.hwui.use_buffer_age=false` the call was gone, and `com.android.settings`, `com.android.systemui` and `system_server` ended with "GL errors!" instead. The lines before it give the cause: `Failed to allocate (1 x 1)` and `dequeueBuffer failed`, and from Turnip `Unable to open neither /dev/dma_heap/system nor /dev/ion`. Android gets no graphics memory at all. The Quest 2 has `/dev/ion` (kernel 4.19), the Quest 3 has `/dev/dma_heap/system` (kernel 5.10). `init` lists the heaps in podman's settings, but they do not arrive in the container.

**New: Lepton's `mounting.sh` passes `/dev/dma_heap/system` into Android**, in the same place where the script for the Quest 2 already passes `/dev/ion`. The property is removed again. `steamos-crash` now tells each crashed program once, up to six.

**Works in `steamos-own-20270102-002912`: the first Android VR app runs.** `hello_xr` appears about 20 s after `apk start hello`. Its cubes follow the head and the hands as they should. No program crashed.

| | |
|---|---|
| Android's start | 6 s, the app's first window 3 s later |
| Pictures | one every 13.6 ms (72 Hz), 2.3 ms on the graphics chip |
| Pictures shown once, twice, never | 33, 13, 14 of 60 |
| Memory free for programs while it runs | 2448 MB |

Not solved: the uneven showing of pictures, as in the headset's other games. A large app was not tried yet; the next is Open Brush.

**New: extra data files (OBB).** Valve's page for developers (`steamframe/apk_upload`) wants them in a folder `obb` beside the APK. `apk.py` reads the app's package name from its manifest, collects its files and puts them there, in the folder Lepton gets as the app's install path. It takes, from the APK's own folder:

- `*.<package>.obb`, beside the APK or in `obb`
- every `.obb` in `<package>`, `obb/<package>` or `Android/obb/<package>`
- every `.obb` in `obb`, if only one APK is in that folder

Files of an older version are removed from the copy, never from the user's folder. `/home` lies on the btrfs partition, the only one for data in the log, so a copy should take no extra room. Lepton's scripts on the headset have lines for it: they copy `obb/*.obb` into the container, to `/data/steam_app/obb`. No game with such files was tried yet.

**Tried in `steamos-own-20270102-004230`: Open Brush starts, its picture is broken into blocks.** It reaches VR about 25 s after Android's start and needs 5 to 9 ms on the graphics chip per picture, with 1298 MB of memory free. No faults of the graphics chip.

**The blocks, a conclusion and not yet measured.** They look like Gorilla Tag's and Beat Saber's (see "The stripes"). Beat Saber, also made with Unity and OpenXR, showed how SteamVR stores a picture that may be seen in another format: plain rows, because SteamVR gives the driver no list of formats, while the game's side has a list and is compressed. Steam's games have the display layer, which adapts their side. Android apps do not. `hello_xr` does not show it; probably it does not ask for such pictures.

**New: SteamVR's side adapts while an Android app runs.** The watcher of the containers makes `/run/android-app`. As long as it is there, the layer in SteamVR's compositor adds the missing list (RGBA or BGRA, each plain and sRGB) to shared pictures that may change their format and have none. Only on the Quest 3. `quest3/src/android_check.c` tests it in the GitHub build. In `kernel.log`: `shared images: of an Android app` with the size, and `q2quest : swapchain` with what the app asked for. Needs the GitHub build.

**Tried in `steamos-own-20270102-005839`: the blocks are still there.** Open Brush asks for one picture of 1440x1556 with two layers, sRGB, samples 1, and not for a changeable format (usage 0x21). Whether the change above took effect is not known: SteamVR's server starts the compositor itself, so the compositor's lines are in `vrserver-stdout.txt`, and the report only read `vrcompositor-stdout.txt`. It reads both now. In the photo large even areas are right, only detail is scrambled, with noise at the ends of the blocks. That fits compressed data that is incomplete or old when SteamVR reads it better than two different layouts; not proven.

**New: `apk start NAME trial`.** It switches the app's graphics driver while the app runs, 20 s for each setting, and as many beeps as the number of the part: 1 as always, 2 `flushall` (caches), 3 `sysmem` (no tiles), 4 `nolrz`, 5 `noconcurrentresolves,noconcurrentunresolves`. Afterwards it is as always again. Turnip watches the file `/run/android-switch/switch`, which Lepton passes on as `/vendor/etc/turnip/switch`; the Android property `debug.mesa.tu.debug.file` names it. No GitHub build needed.

**Tried in `steamos-own-20270102-011833`: the picture is right in part 3, `sysmem`.** Not in the others. So Turnip's drawing in tiles breaks the picture inside the app; which step of it is not known. The change in the layer for Android apps was never used for Open Brush (no line of it in the log, and the log does show the compositor's pictures now), so different layouts were not the cause. `hello_xr` still looks right.

**New: Android apps started with `apk` draw without tiles** (`debug.mesa.tu.debug=sysmem`). What it costs is not measured: no speed line fell into part 3. In the other parts the app needed 8.8 and 9.8 ms of the 13.9 ms. `apk start NAME SETTING` starts with another setting of Turnip; `apk start brush nofdm` keeps the tiles and switches foveation off, because foveation is one suspect. Not tried yet.

**Tried in `steamos-own-20270102-012941`: Open Brush is right and very smooth, also with `nofdm`.** So foveation in tiled drawing breaks the picture, not the tiles. The app needed 7.8 ms with `sysmem` and 5.2 ms with `nofdm` of the 13.9 ms. `apk` therefore starts apps with `nofdm` now: tiles on, foveation off.

**Found with a game of the owner's, 2021Tag: it opens, but not in VR.** Made with an older Unity, it has `libvrapi.so` and no OpenXR loader: Meta's old VR system. SteamVR only offers OpenXR. Such a game would need a translation from VrApi to OpenXR, see below. `apk start` also no longer waits up to 5 minutes for VR: it gives up 90 s after the app opened.

**New, not tried yet: a translator for games made for Meta's old VR system.** `quest3/src/oldvr.c` is a `libvrapi.so` of our own. It answers the calls of VrApi 1.1.40 and passes them on to SteamVR's OpenXR. Lepton puts it in place of the game's own file by build ID (`ro.lepton.soreplace`), as it does with the OpenXR loader; the game's APK stays as it is. Written from the public headers of 1.1.40 ([NicholasBlaskey/vrapi](https://github.com/NicholasBlaskey/vrapi)), which were used for sizes, numbers and signatures only. 2021Tag's plugin needs 55 functions; all are there.

What it does: OpenGL ES, head, both eyes, controllers with buttons and simple vibration, tracking spaces, the play area's size. The game draws into pictures of ours, and each one is copied into SteamVR's, because VrApi lets the game choose the picture and OpenXR does not. What it leaves out: Vulkan, layers other than the eyes' picture (menus or videos laid on top), hand tracking, vibration patterns, foveation. Games from Meta's store that check the purchase will still not start.

`WaitFrame`, `BeginFrame`, `UpdateFoveation` and `CreateAndroidSurfaceSwapChain3` are not in the headers. Checked in the game's plugin: it calls them with the session and the picture's number, the last one with width, height and flags, which fits. Not certain: the controllers use OpenXR's grip position with the aim direction; whether the hands sit as on Quest OS has to be seen.

`quest3/src/oldvr_check.c` plays a game on one side and SteamVR on the other, in the GitHub build. In the log the lines start with `q3oldvr`. Needs the GitHub build; without it `apk start` says that the translator is missing.

**Tried in `steamos-own-20270102-020507`: 2021Tag runs, but still not in VR.** There is no line of `q3oldvr`, so the translator was never called. Two reasons are possible: Lepton did not put it in place, or Unity or Meta's plugin stopped before the first call. The report left out what the game itself says. It now passes on the game's first lines, everything about VR after that, the VR files the game has loaded, and the setting for the swap as Android sees it.

**Tried in `steamos-own-20270102-021552`: the reason is found.** The translator is mounted and Android has the setting for the swap. The game loads none of the VR files and Unity writes nothing about VR. Read from the game's Unity 2019.3: before it loads Meta's plugin it asks Android for `com.samsung.android.vr.application.mode`, which the game has, and for the package `com.oculus.systemactivities`, Meta's own system app. When that is missing, VR stays off without a message.

**A stand-in for that package.** An APK without code and without rights that only has the name (`quest3/src/systemactivities`). The GitHub build makes and signs it once, with a key that is thrown away. Lepton shows it to Android as `/vendor/app/Q3OldVr`, only for games with the old VR system. The report says whether Android knows it.

**Tried in `steamos-own-20270102-022934`: the game starts VR, but shows no picture.** Android knows the stand-in, the game loads the translator, SteamVR accepts it and the session runs; "Older Quest game" was seen in the headset. Then the game's main thread hangs: Meta's plugin (OVRPlugin 1.55.1) calls `vrapi_PollEvent` until the result is not 0, and the translator always gave 0. That made about 50000 calls a second.

**The repair:** with no event waiting, `vrapi_PollEvent` gives `ovrSuccess_EventUnavailable` (1002) and still writes "no event". The public header describes 0 for this, but has the code, and the plugin needs it. `apk start` now says "in VR" only after the first picture of the game, and `apk stop` writes a report first, with the pictures a second.

**Tried in `steamos-own-20270102-024128`: 2021Tag works in VR.** The world stays in place, buttons, sticks and triggers work, the colours are right, 66 to 72 pictures a second, none empty. Only the hands are slanted.

About the angle: the translator gives the position of OpenXR's grip and the direction of its aim. The laser is set to 0 degrees, so the aim should be the direction Meta's tracking gives. One developer who compared both systems found the old angle equal to [OpenXR's aim](https://discussions.unity.com/t/openxr-controller-positions-incorrect/857439); Meta says that the old pose and the grip differ, but not [by how much](https://developers.meta.com/horizon/documentation/unreal/unreal-controllers-troubleshooting/). So the right numbers are not known.

**A command, `apk hands`.** It turns and moves the hands while the game runs: `up`, `roll`, `turn` in degrees, `forward`, `raise`, `inward` in millimetres, mirrored for the left hand, kept for the next start. It works for all games with the old VR system. The translator also writes once per hand where SteamVR's aim lies, seen from the grip. When the owner has found good numbers, they become the default.

**Tried in `steamos-own-20270102-025809`:** the numbers reach the game while it runs, but the owner found no good angle with `up` -20 to 20 and `roll` -10 to 20; `turn` and the position were not tried. Measured on both hands: SteamVR's aim points 60 degrees below the grip's forward, without roll or turn, and lies 67 mm below and 73 mm ahead of it. That is what the driver's points add up to (39.4 and 20.6 degrees), so SteamVR adds no tilt of its own. Open: which angle and position the game expects.

**The PC version's point was the wrong guess.** In `steamos-own-20270102-035232` the owner tried `up 39` and `raise 66`, without `forward 78`: still wrong. The idea was that both versions of the game place their hands the same way. Read from the two versions: they do not. The game has one set of numbers for SteamVR and one for Meta's old system.

**The hands are right with numbers worked out from both sets.** The hand should stand in the same place on the controller as in the PC version, run on this headset, which the owner says is right. From what the translator gives that is up -12, roll 17, turn 8 degrees, forward 52, raise 29, inward 2 mm, the same for both hands. Calculated, the hands were 23 degrees and 68 mm off before, and are 0.5 degrees and 0.6 mm off with these. In `steamos-own-20270102-040205` the owner says the hands look like in the PC version, and climbing and pushing off feel right. At the owner's wish these are now the numbers for all old VR games, in `apk hands` and in the translator itself. They were only tried in 2021Tag; `apk hands` keeps changed numbers for each game apart, and `reset` goes back to these.

**Vibration works in old VR games.** The owner felt none in 2021Tag. Meta's system knows two kinds: one strength until the next call, and a pattern of strengths. The translator passed on only the first, told games the second is not there, and threw patterns away. Now it offers patterns too (25 steps of 2 ms, our own choice) and turns each into one vibration of its strongest step, at least 30 ms long. The translator logs the first vibrations of each hand. In `steamos-own-20270102-043318` 2021Tag asked for patterns only, strength 0.50 for 50 ms on both hands, so the missing patterns were the cause. The owner says both controllers vibrate and it feels perfect, it also works in the Gorilla Tag from Steam, and the hands still sit right. The game ran at about 72 pictures a second.

**Android apps start without commands.** A page "Android apps" in the SteamVR menu (`quest3/steamos-page`) lists the `.apk` files that `apk` also finds, with their icon where the app has a plain one. A press starts an app, Stop ends it, and a line below says how far it is or what went wrong. The page runs as the normal user and only leaves a note; `apk ask` reads it and does the same as `apk start` and `apk stop`. When the app is in VR the page asks SteamVR to close the menu. The call numbers of SteamVR's menu and the way to close it come from this repo's Quest 2 page, which cannot run here because python-cairo is missing; ours uses libcairo directly. Tested on the PC: list, presses, messages and a drawn preview. In `steamos-own-20270102-044854` the owner says it works. The cable was unplugged 25 s after the start, so the log shows nothing of the page, and flicker and the menu closing by itself were not reported on separately. Needs only Prepare.

**Recordings are dark: the brightness curve was undone twice.** `q3view.frag` (test 45) turns the screens' picture into the picture for screenshots and recordings. It was written for a source without a curve of its own (`f44`, `B8G8R8A8_UNORM`, all logs up to 04:24). In `steamos-own-20270101-141553` the source is `f50`, `B8G8R8A8_SRGB`. The graphics chip then undoes the curve when it reads, and the shader did it again: dark colours get much darker, and colours shift. The display layer now prepares the step for both kinds and chooses by the source. Tried in `steamos-own-20270101-174135`: the recording went through the new step (`into 1920x1080 f43 as f43 from 3264x1744 f50 as f50`) and was still dark, so this was not the only cause.

**Recordings are still dark: the video did not say which brightness range it has.** Steam's recorder turns the picture into full-range BT.709 (0 to 255) when the session allows it, which is its first choice. For the processor's encoder it writes that into the video. For the video chip it leaves `colorspace`, `ycbcr_enc`, `xfer_func` and `quantization` at 0. Meta's driver (`msm_venc_set_colorspace` in `msm_venc.c`) then names no range, and a player takes the narrow one (16 to 235): dark parts turn black and colours shift. `recorder.so` now fills in BT.709 with full range for NV12 pictures when Steam leaves all four empty, on both sides, because the driver would otherwise convert the colours itself (`msm_venc_csc_required`). Read from Steam's program and the driver, not measured in a recording. `quest3/steamos-clips` now reads the range out of the recording (`recording: colours`), so the next log shows it for old and new ones. Tried in `steamos-own-20270101-175924`: both new recordings name `full range, primaries 1, curve 1, matrix 1`, an older one names nothing, and colours and brightness look right. So do screenshots. Recordings made before stay dark.

**Recordings stopped while they were played back.** Solved by recording 1920x1080, see the end of this list. What is known:

- SteamVR draws the recording's picture with 1920x1080, Steam stores it with 3840x2160. The larger size brings no detail, but four times the pixels to play back.
- Steam's pages try the video chip once at the start: `Could not open /dev/video-dec0: Permission denied`. So they most likely play with the processor. In `steamos-own-20270101-174135` one thread named `Media` used 86 % of a core during playback, close to all one thread can get.
- Storage is not the cause there: 26 pieces of 3 s, none missing, written every 2.9 s, 3.0 s at most.
- In `steamos-own-20270101-175924` the picture also slowed down and ran apart from the sound, in recordings of 8 s with no piece missing. Steam's pages used 111 % of a core. That fits a processor that cannot keep up with 3840x2160.
- Steam limits the size itself: Settings, Game Recording, `Maximum video height` (`gamerecording_video_maxheight`, 0 is `No Limit`, the default). 1080 is a quarter of the pixels and the size SteamVR draws. Tried in `steamos-own-20270101-181142`: Steam recorded 3840x1080, so the picture is stretched, and playback still stops. The `Media` thread stays at 81 to 84 % of a core, as with 3840x2160.
- Why it is stretched: in VR Steam records with exactly its largest size. Its program takes 3840x2160 when `gamestream_enable_video_h265` is on and 1920x1200 when it is off. The height limit then cuts the height only. Off and 1080 together should give 1920x1080.
- `quest3/steamos-recording` now sets both in Steam's `localconfig.vdf` before Steam starts (`GameRecording/VideoMaxHeight` 1080, `GameStream/EnableVideoH265` 0). It keeps what is set already and leaves the file alone when it does not look as expected. Once recordings were changed in Steam's menu the part it looks for is there. Needs no GitHub build. Tried in `steamos-own-20270101-182844`: Steam recorded 1920x1080 with 6000 kbit/s, the picture is not stretched, it plays smoothly and the sound is in sync.
- The `Media` thread uses 57 to 58 % of a core with 1920x1080, before 81 to 86 %. The clip was 49 s long.
- Open: in `steamos-own-20270101-184321` playback sped up at times. The recording has 878 pictures for 14.5 s, which is right. The battery was at 3 %, the hottest point at 89 to 92 degrees and the load at 17 to 19, so the player may have fallen behind and caught up. Not proven. `quest3/steamos-clips` now writes how long each picture of a recording lasts (`recording: pictures`): when they are even, the recording is fine and the player is the cause.
- Answer, from `steamos-own-20270101-193029`: the player is the cause. With 60 pictures a second the recording itself is even (505 pictures in 8.4 s, each 16 to 19 ms), yet playback sped up at times. With 30 (257 in 8.6 s, each 28 to 35 ms) it played well and did not speed up.
- So `quest3/steamos-recording` now also sets 30 (`GameRecording/MaxFPS`), unless a value was chosen already. The name is from Steam's own library for Windows (`gamerecording_max_fps`); the headset's Steam uses it too: after 30 was chosen in its menu, `MaxFPS 30` was found in its file at the next start. Needs no GitHub build. The wearer wants 30 as the default. With 60 chosen again in `steamos-own-20270101-195637` playback slowed down, though that recording is even as well (259 pictures in 4.3 s, each 9 to 24 ms).
- `steamos-status` now also writes the cores' speed and the cores and priority of the player's thread while Steam's pages are busy.
- Quest1-SteamOS has no answer for this: its notes speak of recording only for Remote Play, which uses the same steps as our `recorder.so`.

`quest3/steamos-clips` now writes for the last three recordings what Steam's player reads (size, codec, length of the pieces, missing pieces), without names. `steamos-status` writes how much of the processor Steam's pages use when it is more than 90 % of a core (`Steam's pages use`).

Not known yet: whether the PC then sends a picture, whether the colours are right, also behind an open menu (SteamVR's shaders are newer than the ones the Quest 2 version replaced), and how smooth it is over Wi-Fi.

Tests: `quest3/src/decoder_check.sh` with a made-up chip, which also runs in the GitHub build, and `quest3/test_stream.py`.

## Test 27: the USB port after a replug

**Later the same night** the connection broke by itself 226 s after a start, in SteamVR. It was back within a second, as USB 2 instead of USB 3, 13 open requests were asked again, and SteamVR went on. In SteamVR the hottest point was 67 to 75 degrees (73 to 83 before test 25), the cores ran at 57 to 80 % of their highest speed, 890 to 898 pictures came in 10 s. No coloured edges were seen, red and blue stay at 0.

**Result.** SteamOS came back 42 s after the PC had noticed the lost connection (`pc.log`, 01:27:22 to 01:28:04) and went on. `kernel.log` did not: the program that sends it opened `/dev/kmsg` again, and after `switch_root` that path is gone for it. It keeps the file open now and starts from its beginning. So it is not known yet what the 42 s were spent on.

**Why.** In test 26 the cable was pulled and plugged in again, and SteamOS did not come back. `pc.log` ends with the lost connection at 00:20:33, nothing came from the headset after that. `quest3/init` writes `peripheral` to `a600000.ssusb/mode` once. In Quest OS the USB-C manager (`ucsi_glink`) sets that role to none and back at each replug (`ucsi_handle_connector_change`), which restarts the port and its two PHYs. It is not loaded here, so nothing did.

`q3nbd` does it now (`care_for_usb`): when the port is not `configured` for 4 s, then every 12 s, and when it is configured but the PC does not come for 25 s. It runs from memory, so it works while SteamOS waits for its disk.

| Light | Meaning |
| --- | --- |
| Red | The port has no connection to a PC |
| Blue | The PC sees the headset, its program has not connected yet |
| Green | The disk is there |

`pc.log` now also says when network connections come and go on the PC, and when somebody pressed Stop.

## Test 26: the connection to the PC may break

Test 25 stopped 133 s after the start, 1.4 s into a head turn of 97 degrees a second, in the middle of the log and without an error, although an error in the kernel no longer stops everything. Test 23 had ended the same way. What both have in common is not known for certain, but one cause looks exactly like this: `q3nbd` restarted the headset into Quest OS as soon as the connection to SteamOS's disk on the PC was gone, and could not say so, because the log goes the same way.

| Change | Where |
| --- | --- |
| A lost connection no longer ends SteamOS. Open requests are kept and asked again, for up to 5 minutes | `quest3s/q3nbd.c`, only for a PC that says `Q3SDISK2` |
| The PC connects again by itself and continues `kernel.log` | `quest3/steamos.py` |
| `pc.log` beside `kernel.log` says how it ended: "Only the USB connection was gone" or "the headset itself restarted" | `quest3/steamos.py` |
| SteamOS no longer restarts after 2 hours, but after 24 | `quest3/steamos-start` |

`quest3/test_link.py` cuts the connection again and again while blocks are read and written, and compares every byte.

The average speed was not written in test 25: a line that is no number ended `steamos-status`. Such lines are left out now.

## Test 25: the processor's speed, and coloured edges

**Result.** The cores were switched to `schedutil` 10 s after the start. SteamVR drew 896 and 894 pictures in 10 s, as before. Too short for a judgement of the heat.

**Speed.** The bootloader starts the kernel with `cpufreq.default_governor=performance` (Kernel command line in `kernel.log`), so all cores ran at their highest speed all the time. The base changes that in `quest3s/hardware.sh`, which the Quest 3's image leaves out. `quest3/steamos-power` now does it: `schedutil`, and at least 40 % of the highest speed while SteamVR runs, a chosen value against late pictures. `vr speed full` goes back for comparing. `average speed` in `kernel.log` says every minute how fast the cores really ran.

To compare with, in SteamVR before the change: 73 to 83 degrees, fan 4400 to 5000 rpm, 1.7 to 2.2 A out of the battery, 900 pictures in 10 s. Meta's device tree raises the fan at 60, 75, 80 and 85 degrees and slows the cores at 110.

**Colours.** `xrs-hmdconfig.capnp.bin` has no colour numbers: all its fields are the names, the panel, the field of view, five refresh rates, the curve, its inverse and three picture sizes. So red and blue are set by eye, in tenths of a percent of green's size, 0 at the start:

| Colour that sticks out away from the middle | Key | Command |
| --- | --- | --- |
| Red | Ctrl+Alt+Right (back: Left) | `vr red 5` |
| Blue | Ctrl+Alt+Page Up (back: Page Down) | `vr blue 5` |

The driver sends SteamVR `LensDistortionChanged`. Whether SteamVR then redraws at once has to be seen, otherwise the numbers count from its next start.

The check for a Bluetooth sound output every 3 s no longer opens a login session each time.

## Test 24: what happens when known headphones connect

**Result.** No stop. The key was stored, the headphones connected 0.5 s after the request, the sound followed 2 s later, no error in the kernel. The stop of test 23 did not come back, its cause stays unknown. `bt forget` said that nothing was paired. Whether they had been removed in SteamVR before is not known, `bt forget` now logs how many devices it sees. SteamVR's own Bluetooth page did everything that was asked of it.

In test 23 SteamOS stopped when headphones from an earlier start were clicked in SteamVR. The log ends without an error 442 s after the start, so the cause is not known. `bt` had said that nothing was paired, SteamVR that they were.

| Change | Why |
| --- | --- |
| `panic_on_oops` is 0 | `quest3/steamos-start` had set it to 1: the first error in the kernel stopped everything before the log left the headset. Meta's own setting is 0 |
| `quest3-bluetooth: step ...` in `kernel.log` | The steps of a connection from `btmon`, without addresses and names |
| `quest3-bluetooth: kept device ...` | Which kinds of keys are stored for each known device, never the keys |
| `bt list` and `bt forget` | Also show devices that are trusted but have no key, which `bluetoothctl devices Paired` leaves out |

Crash records in the headset's memory do not help: `pstore` was empty at each start so far.

## Test 23: recentering and the floor

**Result.** Recentering works when the headset is put on and with the button. The floor measured with the left controller matches the real one, eyes at 1.49 m. SteamOS stopped when known headphones were connected, see test 24.

Until now the tracking's start decided where straight ahead is, and put the eyes at 1.6 m whatever the headset lay on.

| What | How |
| --- | --- |
| Recenter | Happens once when the headset is put on. Again: hold the menu or Meta button for 1.2 s, or `vr center` |
| Floor | Ctrl+Alt+F in VR or `vr floor`: both controllers buzz, lay one on the floor and squeeze its side button for a second, two short buzzes say that it is set |
| Height | The next 70 s after that measure how high the eyes are, `/var/lib/q3s/eyeheight` keeps it for later starts. By hand: `vr height 165` |

`q2metapose` does both: `/run/q2metarecenter` is the base's way for the Quest 3S (`quest3s/wear.py`), `/run/q2metafloor` is new and puts the lower controller 3 cm above the floor. The 3 cm are an estimate of how high a lying controller's tracked point is, and matched the real floor. Recentering keeps a measured floor.

`bt` keeps searching while it pairs, shows a name once and prefers the entry with a device class: headphones announce themselves twice, and the Low Energy entry of test 22 had already vanished when it was chosen.

## Test 22: headphones

The headphones connected and played after they were paired on SteamVR's Bluetooth page, which lists devices. `bt` had failed before that with "not available" and left them half paired. The chip did not hang once in 7 minutes. Log: `sound goes to Bluetooth` 385 s after the start.

## Test 21: the Bluetooth chip stays awake

**Result.** The chip answered all the time (200 s), and the search at the start found 27 devices. `bt` said "Nothing found" twice: its own mistake, it asked `bluetoothctl devices` with an empty word, which that refuses. Repaired, and `quest3/test_bluetooth.py` now runs `bt` against a stand-in that refuses the same. Pairing has not been tried yet.

Steam did not load on the flat desktop with `-steamdeck -steamos3` (test 20's change), and the log has nothing after its start. The change is taken back. Bluetooth is in the settings while SteamVR runs, and `bt` works on both.

**What test 20 showed:** SteamVR's settings have the Bluetooth page. A search in it found nothing, because the chip stopped answering at its first command after a pause (`command 0x2005 tx timeout`, 85 s after it was ready). The script ended the link before the driver's crash, SteamOS went on, and 42 s later the adapter was back. Steam's page still showed no devices.

**Why.** `msm_geni_serial.c` switches the serial line off after 150 ms without traffic. When the chip then speaks, the driver throws away everything before the wake-up byte, the chip's answer to our own wake-up call included. Quest OS's Bluetooth service keeps the line on with an `ioctl`, the kernel's driver does not know it. Quest1-SteamOS had the same kind of loss with its serial driver. `quest3/steamos-bluetooth` now sets the line's `power/control` to `on` as they do, and searches once by itself for 10 s after a pause, so that the log says how many devices it finds.

## Test 20: Bluetooth in Steam's settings

In test 19 Steam's settings on the flat desktop had no Bluetooth entry, although the adapter was ready 15 s before Steam started. The port gives Steam the switches `-steamdeck -steamos3` only while SteamVR runs. Without them Steam takes itself for a program on an ordinary desktop, which would explain the missing entry. In this test the flat desktop's Steam got them too, and did not load (test 21). The entry in SteamVR's settings was not looked at.

`bt` in the terminal looks for devices and pairs one without Steam, `bt list` and `bt forget` do the rest. Three settings come from Quest1-SteamOS, where they were found on a headset: BlueZ stays pairable (else the key is thrown away after pairing), WirePlumber offers sound to Bluetooth devices without a logged-in seat, and Steam may open game controllers. The sound moves to a connected headphone by itself and back.

## Test 19: charging, Bluetooth, the installer

**Result.** The installer went all the way to the desktop. Bluetooth: ready after 10 s, firmware loaded, powered, no hang in 3 minutes, nothing paired because Steam did not show it. Charging: the charger was at 100 mA and took 500 mA, and 453 mA at 4.7 V arrived. The cable ran at USB 2 speed, so 900 mA were not asked for. The quiet desktop still took 0.6 to 0.7 A from the battery. SteamVR's use was not measured.

**Charging.** The log of test 18 says "Charging" while the battery lost 1 % a minute at 2.5 to 2.9 A, so the charger's driver works, and the PC's port gives less than SteamVR takes. On the Quest 3S the charger starts at 100 mA. `quest3/steamos-power` raises that to what USB allows a device on a PC: 500 mA, or 900 mA on a fast (USB 3) link. It only does so when the charger sees a normal PC port. At 3 % it stops SteamOS the way `off` does, so that the headset does not go dark in the middle of writing.

**Bluetooth.** `quest3/steamos-bluetooth` starts the chip's second half once Wi-Fi is connected, as on the 3S. When the chip hangs, Meta's driver collects its memory and hands it to `&hu->serdev->dev`. Here the chip hangs on a serial line without a `serdev`, so that address is nothing and the kernel stops (`qca_controller_memdump` in `drivers/bluetooth/hci_qca.c`). The script ends the link at the first sign of a hang, seconds before that point. `patches/q3s-bluetooth-memory-dump.patch` repairs it in the next kernel.

**The installer** (`quest3/installer.py`, as one program: workflow `build-quest3-installer`). Idea and the reader for Valve's update bundle are from nicolas-riera's [Quest1-SteamOS](https://github.com/nicolas-riera/Quest1-SteamOS) (MIT, `quest3/licences`). Theirs installs on the headset. This one gets the Android tools, the kernel, SteamOS from Valve's server and the files from the headset, builds the image and starts it from memory. It has no command that writes to the headset, and a test makes sure of that. On a clean Windows machine of GitHub it starts, and Valve's server gives the pieces it asks for. The whole way, with a headset, has not been tried.

## Test 18: lasers and sound

**Result: all three work.** The test tone was heard on the desktop, Steam and SteamVR have sound, and the lasers point where the controllers aim, with `vr aim` at 0. From the log: the audio processor ran 6 s after its drivers were started, the sound card was there at once, SteamVR took all seven points of both controllers, and there were no graphics memory errors. No buffer was refused in the 18 s of sound that were counted. Ten of the amplifiers' settings were refused: eight only because `tinymix` wants 1 and 0 instead of On and Off (corrected, not run yet), two because it does not know the value `-6dBFS`.

The battery went from 89 to 84 % in five minutes with SteamVR (2.5 to 2.9 A, chip at 70 to 78 °C), although the cable was connected.

**What test 17 showed.** "A lot better": the head's timing is right. 30 seconds of motion with eight usable pieces also give the point Meta reports: 10 cm above and 11 cm in front of the axis the head turns around, 2 mm to the side. That is between the eyes, so leaving out the base's 7 cm was right.

**The lasers** start at the controllers but point the wrong way. SteamVR asks for a point called `/pose/tip`. Our driver never said where that is and left it to SteamVR to find out. It is not known what SteamVR used instead. Now the driver gives all seven points of the Touch Plus controller (`Points()` in `driver_q2hmd.cpp`), with the numbers from SteamVR's own model of it. The laser gets exactly the direction Meta's tracker reports. `vr aim 10` turns it up by 10 degrees, Ctrl+Alt+Up and Ctrl+Alt+Down by 2, at once.

**Sound.** Nothing had started the audio processor so far. `quest3/steamos-sound` does what the 3S port's `sound.sh` does, with this headset's files:

| Step | What |
| --- | --- |
| Files | 151 files and the audio processor's firmware, copied by `quest3/sound.py`, sent to SteamOS together with the tracking's |
| Drivers | 37, after the desktop is up. If SteamOS stops while they start, the next start leaves the sound out once. Off: `touch /var/lib/quest3/nosound` |
| Audio processor | `pd-mapper`, then the processor, then `audioadsprpcd` |
| Amplifiers | Meta's settings from `mixer_paths_anorak_max98388.xml`, the thermal limits included |
| Test | One second of a quiet tone, then the desktop's sound through `/run/q3s-sound` |

It plays at 10 % at most, as on the 3S: the part that measures the speakers' heat is not set up. The headphone socket and the microphones are not started.

## Test 17: drawn too far ahead

**What test 16 showed.** The world still came along in every fast head movement, and it was worse than before. The 30 seconds of motion in the log say: the tracker's turn rate is right (100.1 to 100.2 % of the real turn in all three axes, up to 343 degrees per second). There were no graphics memory errors in this run either.

**The mistake.** Test 16 took SteamVR's time as counted from the current tick. [Valve's formula](https://github.com/ValveSoftware/openvr/wiki/IVRSystem::GetDeviceToAbsoluteTrackingPose) is "length of a refresh, minus the time since the last tick, plus the time to the light", so it counts from the **next** tick, 11 ms later. The recorded motion, drawn with each setting and compared with where the head really was 37 ms after the tick:

| Setting | Mean error in turns over 60 degrees per second | Along the turn |
| --- | --- | --- |
| Test 15: 27 ms, 75 % | 1.6 degrees | 1.4 behind |
| Test 16: 37 ms, 100 % | 2.1 | 2.0 ahead |
| Test 16 with 40 ms | 2.6 | 2.6 ahead |
| Now: 26 ms, 100 % | 0.75 | 0.1 ahead |
| Now, with 60 % of the change of the turn rate | 0.41 | 0.1 ahead |

It is calculated from SteamVR's documentation and one recording, and fits what was seen both times. The light's 37 ms after the tick are still calculated too. The change of the turn rate (`Q2VR_ANGACC=2`, `Q2VR_ACCMS=22`) is off on the Quest 2, whose tracker gave a rougher turn rate.

**The point it turns around** could not be told from this recording: with a walking or leaning head the four usable pieces give 6 to 10 cm, with 6 cm to the side, which cannot be. The 7 cm stay off.

**Sound.** `quest3/sound.py` copies what the audio processor and its programs need from the headset, only reading. The next step is to start them.

## Test 16: the world comes along when the head turns

**What test 15 showed.** No picture is missing any more, and the graphics chip had no memory error before or after the tracking drivers were loaded. By the table below it was the caches. That is one run of five minutes, so the count stays in the log. Turning the head still pulled the world along for a moment.

**The time.** SteamVR has to draw for the place where the head will be when the picture is seen. That time was the Quest 2's, and too short:

| Part | Time | From |
| --- | --- | --- |
| SteamVR's tick to the start of the refresh | 26 ms | Measured in test 15, 900 of 900 pictures |
| The panel takes the picture in and waits for its liquid crystals (7.3 ms at 25 °C, 5.1 at 45 °C) | 10 to 12.5 ms | `dsi_panel_handle_dfps_pwm_fifo_tokki_a`'s calculation in Meta's `dsi_panel.c`, with the Sharp panel's values from the device tree |
| The backlight flashes, both eyes at once | 0.9 ms, its middle counts | The same, 8.2 % of the refresh |
| **Together** | **about 37 ms** | Calculated, not measured with a light sensor |

SteamVR was told 27 ms, and got 75 % of the turn rate (a setting against the Quest 2's jitter), which makes about 20 ms. At 100 degrees per second the world was 1.7 degrees behind. Now it is 37 ms (`photonms`) and 100 % (`predict`).

**The point it turns around.** The base moves Meta's head position up by 7 cm, because newer trackers are said to report a point in the neck. Six positions from the logs of tests 14 and 15 say otherwise for this headset: the reported point is about 11 cm in front of the axis the head turns around, and above it, so it already is between the eyes. The 7 cm are gone (`meta_eye_offset`). Six positions are few, so the next run writes 30 seconds of head motion into the log (`quest3/steamos-motion`), and `python quest3\motion.py <kernel.log>` works out the point and checks the turn rate.

**To correct it while looking** (test 17's value is 26, not 37): Ctrl+Alt+= draws 3 ms further ahead, Ctrl+Alt+- 3 ms less, `vr ahead 26` sets it. It works at once, and `vr ahead` says the value.

| What is seen while turning the head | Then |
| --- | --- |
| The world still comes along | More |
| The world runs against the turn, or shakes | Less |
| It only moves when tilting or nodding, not when turning | Not the time. The motion in the log is needed |

## Test 15: the picture's angle, and Steam's missing pictures

**The angle.** `GetProjectionRaw` of SteamVR's drivers names its values the wrong way round: in [Valve's formula](https://github.com/ValveSoftware/openvr/wiki/IVRSystem::GetProjectionRaw) "bottom" is how far the eye sees **up**, "top" minus how far it sees down. The driver had them as the names say. The Quest 2 sees 48 and 50 degrees up and down, so there it is a small error (the middle is 5 degrees off, left as it is). The Quest 3 sees 44 and 55: the picture was 27 degrees off, and the world turned around the wrong point. `quest3/src/vr_lens_check.cpp` had made the same assumption. It now uses Valve's formula.

**The missing pictures.** `steamwebhelper` reads memory at address 0 or memory it has already given back (`GPU PAGE FAULT` in `kernel.log`): 4 and 24 times in the two runs with all tracking drivers, never in the seven before. That is the only thing known. Two things could be behind it: one of `qcom_q6v5_pas`, `frpc_adsprpc`, `msm_eva`, `camera`, or graphics caches damaged when the headset was switched off while it wrote. The kernel's hand-over of the graphics chip's clocks (`gpu_cc-anorak: sync-state`) is not it, one of the two runs did not have it. So this image empties Steam's graphics caches once, and loads the tracking drivers only when SteamVR starts (`quest3/steamos-tracking-load`):

| What happens | Then it is |
| --- | --- |
| No errors at all | The caches |
| Errors only after SteamVR was started | One of the drivers |
| Errors before that | Neither, Mesa has to be looked at |

`kernel.log` counts them every minute. `off` in the terminal ends SteamVR and Steam, writes everything to the PC and restarts, so nothing is cut off.

## Test 12: head tracking

Meta's own tracking service runs beside SteamOS, the way the base does it on a Quest 3S (`quest3s/island-inner.sh`): in a small Android root in memory, with only the device files it needs and a read-only `/sys`.

| Part | What it does |
| --- | --- |
| `quest3/tracking.py` | Copies 691 files (369 MB) and the calibration from the headset, only reading. `quest3/steamos.py` packs them and sends them to SteamOS over the cable when SteamOS does not have them yet |
| `quest3/steamos-tracking` | Runs in SteamOS as `quest3-tracking.service`: receives the files, loads 22 drivers (cameras, motion chip, tracking processor), sets the distance between the eyes from the wheel's sensor, writes the tracker's report into the log. If SteamOS stops while the drivers load, the next start leaves them out once |
| `q3svrtest` | Starts the tracking together with SteamVR, as on the 3S |

Values for this Quest OS build (53145330037100520), read from this headset's files:

| What | Where | How it was checked |
| --- | --- | --- |
| Thread priority check in `libtrackingengines.so` (sha256 `77d74d1e...`) | `0xa61d30`, message at `0xe08de` | The two instructions `d63f0100 360010a0` occur once in the file. The branch leads to the code that reports "Failed to set thread priority" |
| Flag in `libsyncboss.so` (`0e5205f2...`) that lets controller data through | `0xc3a01`, read at `0x1ba04`, asked at `0x57dfc` | The same addresses as on the 3S |
| 10 s wait in `libripcclient.oculus.so` (`1570a4db...`) | `0x1d97fc` | The instruction occurs once: milliseconds times 1000000 |

What keeps the motion chip, the camera chip and the controllers from getting other firmware: the kernel refuses such packets and the update file (`patches/q3s-no-mcu-flashing.patch`), and `image.py` refuses drivers without that block. The library in front of Meta's programs refuses the functions. No firmware file for these chips is copied, and a message about an update ends everything. Of the dangerous functions Meta's sensor service only imports `syncboss_input_update_firmware` and `syncboss_input_unpair`, and both are refused.

## Test 9: SteamVR's picture

Only the picture. Nothing tells SteamVR yet how the head moves, so the world is fixed to the head, and there are no controllers. Type `vr` in the terminal, `vr stop` ends it.

| Part | What is different on a Quest 3 (`Q2VR_QUEST3=1`) |
| --- | --- |
| SteamVR's driver, `image/src/hmd/driver_q2hmd.cpp` | The eyes lie side by side, the left eye in the right half. Lens correction with the numbers of `quest3/src/lens.h`: curve, tilt, shift. Field of view 44/55/54/40 degrees as in Meta's file, drawn 10 % larger as on the Quest 2 |
| Display layer, `image/src/layer/q2vrdisplay.c` | Accepts pictures up to 4128x2208. Its own late correction (`Q2VR_TW`) stays off, it only knows the Quest 2's lenses |
| `q2vrtest` in `image/src/init/init` | SteamVR draws 3264x1744 (80 %) at 90 Hz, the display hardware enlarges it. `vr size 100` draws every pixel |
| `quest3/steamos-root` | SteamVR's service runs again but starts nothing by itself. `stayawake` is set: without head tracking SteamVR would take the headset for unused after a minute |
| `quest3/steamos-status` | Every minute heat, fan and battery, and the important lines of SteamVR's logs while it runs |

`quest3/src/vr_lens_check.cpp` compares the driver with the formula that drew the picture of test 4, for 97x97 points in each eye. The workflow `build-quest3-programs` runs it before it puts driver and layer into `quest3/prebuilt`.

Open: the lens file must also have the colour correction (red and blue bend differently), the numbers for it are not identified. Until then edges far from the middle can have coloured fringes. The distance between the eyes is 63 mm for SteamVR until the wheel's sensor is read.

## Test 8: Wi-Fi and Steam

| Part | What it does |
| --- | --- |
| `quest3/firmware.py` | Copies the files for graphics, Wi-Fi and Bluetooth from the headset, 25 or so. The headset's own Wi-Fi address (`wlan_mac.bin`) is left out |
| `quest3/steamos-wifi` | Runs in SteamOS as `quest3-wifi.service`: loads the drivers (`qrtr`, `cnss2`, `wlan`, ...), keeps Bluetooth's half of the chip off, tells `cnss2` that its files can be read, waits for a connection and the right time, then starts Steam. Off: `touch /var/lib/quest3/nosteam` |
| `wifi` in the terminal | Lists the networks and asks for the password (`quest3/steamos-wifi-choose`) |
| `quest3/prebuilt/libq3sdirect.so` | The base's `quest3s/q3sdirect.c`: Steam's pictures go to the lenses without the processor. Built as in `docs/BUILDING.md` of commit `e80e344` with Vulkan-Headers 1.4.335 |

The board's calibration is `qca6490/eureka_pvt1.1_bdwlan.elf`: the device tree has the first part of the name (`cal-file-prefix`), and Meta's `cnss2` puts it in front (`cnss_get_bdf_file_name`). The supply of the antenna amplifier is the `sgm62110` buck, which loads with the first 150 drivers.

The mouse's traces: Xvfb draws the pointer into the desktop's picture, and `q2gpuwarp` copied only a square from 4 pixels before to 40 after its tip. Shapes that reach further, and a pointer that moved during the copy, left pieces behind (about 30 in a 6 second test on the PC). On a Quest 3 the pointer is now hidden in the picture and drawn by the GPU.

## Test 7: SteamOS's desktop

`quest3/image.py --steamos` now makes the desktop's image. It uses the base's own start script (`image/src/init/init`) and its Quest 3S settings (`quest3s/steamos-root.sh`), with these differences:

| Part | What it does |
| --- | --- |
| `/etc/quest3` in the image | The mark by which the base's programs know a Quest 3 |
| `quest3/steamos-start` | Takes a btrfs feature that Linux 5.10 cannot write (`block-group-tree`) out of SteamOS's disk with SteamOS's own `btrfstune`, once, then starts `init` |
| `quest3/steamos-root` | Runs after `quest3s/steamos-root.sh`. Switches off what is not adapted yet: Steam, SteamVR, Wi-Fi, Bluetooth, sound, adb. Unpacks Mesa |
| `q2kms serve` in `init` | Owns the display. On a Quest 3: 4128x2208, four planes of 1032 pixels, and the connector in every commit |
| `q2gpuwarp` in `init` | Draws the desktop for the lenses, with the numbers of `quest3/src/lens.h` |
| `quest3/steamos.py` | Serves the disk. Changes go to `quest3/steamos/rootfs.img.changes`, Valve's image is never changed. Delete that file for a fresh SteamOS |
| `quest3/window.py` | The desktop in a window on the PC, with mouse and keyboard (the base's `tools/q3s_remote.py`) |
| `quest3/parts/q2gl-Quest3.tar.gz` | Mesa for the desktop, workflow `build-mesa-gl` at Mesa `4e1e469`, the version the base was tested with |

Why the connector is in every commit: Meta's driver forgets at each commit which plane belongs to which panel (`sde_plane_duplicate_state` sets `layout` to none), and works it out again only when the commit has a connector whose topology uses four mixers (`_sde_crtc_check_plane_layout`, `sde_rm_topology_is_group`). `quest3/test_display.py` holds the display program to that rule.

The desktop is 1832x1920 and 67 degrees wide, about one pixel of it on one pixel of the panel in the middle.

## Test 6: SteamOS starts

Only the question whether Valve's SteamOS 0.5.12 starts on this kernel: systemd and its services, no desktop. The disk was read-only, with a RAM disk over it for all changes. Test 7 replaced that way of starting.

The log goes to `quest3/logs/steamos-<date>/kernel.log` on the PC.

## Test 5: the graphics chip

Needs two more things on the PC: `quest3/firmware` (`python quest3\firmware.py` copies 8 files of Qualcomm's from the headset, never put them into the repository) and `q3sgputest.tar.gz` in `quest3/parts` (workflow `build-quest3s-gputest`: the base's Mesa, its test program `tools/q2gputest.c`, `vulkaninfo`). `image.py` says whether both are in the image.

After the picture is up, `init` loads `gpucc-anorak` and `msm_kgsl` and runs the base's checks: Vulkan on the Adreno 740, OpenGL through it, memory shared with the display. The result shows in the headset and is in `graphics.txt`.

## Test 4: the lenses

`quest3/src/lens.h` has Meta's numbers, read from `/system/etc/xrs-hmdconfig.capnp.bin` of this headset (`probe.py` saves it as `lenses.bin`):

| Number | Value | Byte in the file |
| --- | --- | --- |
| Metres on the panel per tangent, in the middle | 0.0301937 | 100 |
| Curve, 11 values for squared radius 0 to 1 | 1.0 to 2.3636 | 568 to 608 |
| Panel, width and height | 43.0344 x 46.0368 mm, so 20.85 um a pixel | 264, 268 |
| Middle of the panel, from the lens, left eye (right eye: the other sign) | -3.068 mm, 147 pixels towards the ear | 252 |
| Field of view, left eye | up 44, down 55, out 54, in 40 degrees | 224 to 236 |

How the shift was checked: with it and the tilt of 21 degrees, the panel's edge on the nose's side lies at 40 to 41 degrees, as Meta states. Without it at 49. The file has no tilt in it, so whether the shift runs level or along the tilted panel is open. That moves both eyes' pictures up or down together by 2 degrees at most, so it cannot cause double vision. Level is used, because then the panels reach further down than up, as Meta's numbers do.

The picture has a grid with a line every 10 degrees. Seen through the lenses the lines have to be straight, and there has to be one cross.

## Test 3: the tilt

The picture is turned upright by a tilt that the volume buttons change in steps of 0.5 degrees. The left line is only in the left eye, the right line only in the right one, so a wrong tilt shows as a kink in the middle. `picture.txt` cannot have the final number, because the report is made after 35 seconds: the wearer reads it in the headset.

## Test 2: a picture

It drew a dial with the numbers 0 to 23 for each eye, A on blue in the left half of the picture and B on green in the right half. Meta's driver uses four mixers for this screen (display topology `4 4 2`) and sorts the planes into a left and a right panel only when the commit names the connector (`_sde_crtc_check_plane_layout`). So there are four planes of 1032 pixels, with rising numbers from left to right (`_sde_crtc_validate_src_split_order`), in one commit with connector, mode and pipe.

To note, one eye at a time: the letter and colour, the number at the very top, whether the writing is mirrored, and whether the letter is straight ahead or to one side.

## What is made where

| Step | Result |
| --- | --- |
| GitHub workflow `build-quest3-kernel` | Artifact `quest3-kernel`: `Image-Quest3`, `modules-Quest3.tar.gz`, `release-Quest3.txt`, `SHA256SUMS`. Unpack it into `quest3/parts` |
| `python quest3\image.py` | `quest3/ram-test.img` |
| `python quest3\boot.py` | Checks headset and image, asks, starts it from RAM, saves the report in `quest3/logs` |

## What should happen

| Sign | Meaning |
| --- | --- |
| Blue light | The kernel runs and its drivers are loaded |
| Green light | USB runs too |
| Red light | No USB. Hold Power for 10 seconds |
| No light for a minute | The kernel did not get that far. Hold Power for 10 seconds |

The headset restarts into Quest OS 10 minutes after the start.

## What the report has to show

- `picture.txt`: which planes were taken, and `the picture is up`
- `shown.txt`: pictures per second, and errors of the display engine
- `dmesg.txt`: how many drivers loaded, which did not
- `display.txt`: a connected display with the mode 4128x2208
- `cmdline.txt`: the panel's maker
- `regulators.txt` and `regulators-later.txt`: whether the panels' supply `display_panel_vsp_en` has a user, and whether it is still on after 35 seconds
- `heat.txt`, `power.txt`: temperatures and battery

## The commands that reach the headset

| Command | What it does |
| --- | --- |
| `adb reboot bootloader` | Restarts into the bootloader. Changes nothing |
| `fastboot getvar product`, `unlocked`, `max-download-size` | Reads |
| `fastboot boot quest3/ram-test.img` | Loads the image into memory and starts it. The bootloader may clear the slot's "unbootable" flag, see `Quest3-Gap.md` |

`quest3/boot.py` knows no other `fastboot` command than `getvar` and `boot`.
