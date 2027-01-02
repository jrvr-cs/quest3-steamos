# Quest 3 port: gap analysis

Files named here that are no longer in the repository belong to the Quest 2 or the Quest 3S. They are in commit `e80e344`.

Written 2026-12-30. Base: `Pubert-CS/quest2-steamos`, branch `3S`, commit `a95d9e8`. Reference: `nicolas-riera/Quest1-SteamOS`, commit `44d8a1d`.

Nothing of the port was run on the headset yet, only `quest3/probe.py`. Where a value comes from:

| Mark | Source |
| --- | --- |
| K | Meta's kernel source for the Quest 3, `facebookincubator/oculus-linux-kernel` commit `68d9bc7a4b90` (build 5314533.4450.520) |
| 3S | Code or notes in this repository, measured on a Quest 3S |
| OLD | An observation from the retired project `quest3-steamos-old`. A hint about what to look for, not a source: see below |
| P | Read from the headset with `quest3/probe.py` on 2026-12-30 |
| ? | Unknown, `quest3/probe.py` or the first RAM boot has to answer it |

**No code from `quest3-steamos-old` goes into this project** (the owner's decision, 2026-12-30). That covers scripts, patches, tables and settings copied from it. A row marked OLD has to be found again before anything is built on it: in Meta's kernel source, in the files on the headset, or by measuring.

## Result

The right base is the **Quest 3S** code, not the Quest 2 code. The Quest 3 (`eureka`) and the 3S (`panther`) are the same platform, `qcom,anorak`, and Meta's two kernel trees differ in 75 files, mostly drivers for small chips. All four `q3s-*` kernel patches apply to the Quest 3's tree unchanged (checked with `git apply --check`, not compiled).

The work is in five places: two panels instead of one, the lenses, the sound path, the list of drivers, and files and binary patches that belong to one Quest OS build.

## What the headset answered (2026-12-30)

| Question | Answer (P) | What it means |
| --- | --- | --- |
| Quest OS build | 53145330037100520, Android 14, slot `_a`, unlocked | Meta published the kernel source of exactly this build: `68d9bc7a4b90` |
| Board | `eureka-pvt1.1` | Its device tree overlay is in that source |
| Kernel | 5.10.252, clang r450784e | The same compiler as in the build |
| Kernel configuration | Readable. Contains every line of `oculus_eureka_defconfig` | It is `config/quest3-kernel.config` now, so mistakes 1 and 2 below do not come up |
| Drivers Quest OS loads | 269 | `config/quest3-modules.txt`. The build fails if one is missing |
| Display | One mode, 4128 x 2208, 72 to 240 Hz listed, also 60 | The two panels act as one wide screen |
| Lens sensor | Only `ak09973` has a chip, `as5510` has none | As on the 3S |
| GPU, Wi-Fi, Bluetooth, sound files | Readable without root | No root needed for these parts |
| Tracking files, calibration | Readable without root, except three folders not looked into | The same |
| Camera settings library | `com.qti.settings.halliday.so` | The same name as on the 3S |
| Depth calibration | No `dtof_calibration.bin` | Not needed for the port |

## What the base consists of

| Part | Quest 2 | Quest 3S, the one to build on |
| --- | --- | --- |
| Kernel | Meta 4.19, `config/kernel.config`, `patches/oculus-*`, `patches/q2-*` | Meta 5.10.252, `config/quest3s-kernel.config` + `ramonly`, `steamos`, `quest3s` fragments, `patches/q3s-*` |
| Kernel build | `build-steamos.yml`, `image/build.sh` | `.github/workflows/build-quest3s-kernel.yml`, clang r450784e, gives `Image-Quest3S` and `q3smodules-Quest3S.tar.gz` |
| Device tree | In the boot image, patched by `tools/patch_dtb.py` | In the headset's own `vendor_boot`. Not built and not changed |
| Boot image | Header v2, 80 MiB | Header v4, made by `quest3s/pack_ramtest.py` |
| First program | `image/src/init/init` | `quest3s/init-ramtest`, which then starts the same `image/src/init/init` |
| Differences in SteamOS | | `quest3s/steamos-root.sh`, `hardware.sh`, `sound.sh`, `wear.py` |
| SteamOS's disk | Internal storage or USB drive | On the PC: `tools/q3s_serve.py` serves it, `quest3s/q3nbd.c` fetches it over the USB cable |
| Tracking | `image/src/island/` | The same helpers with `-DQ3S`, plus `quest3s/pack_island.py` and `island-inner.sh` |
| SteamVR | `image/src/hmd/driver_q2hmd.cpp`, `image/src/layer/q2vrdisplay.c`, `q2warp.comp` | The same files |
| Test without a headset | | `tools/test_quest3s.py`. Passes on this commit (with bash as `sh`) |

## Quest 2 assumptions that must not reach a Quest 3

| Assumption | Where | On a Quest 3 |
| --- | --- | --- |
| Kona, 8 cores, 4.19, Adreno 650 (`a650_*`) | `config/kernel.config`, `patches/q2-*`, `kernel/q2msm`, `image/build.sh` | Not used. Anorak, 6 cores, 5.10, Adreno 740v3 |
| Boot image v2 with a device tree | `tools/inject_boot.py`, `flatten_boot.py`, `rebase_boot.py`, `patch_dtb.py` | Not used, v4 |
| `boot_a` is written | `flash_boot_a_*.py`, `q1_on_q2/*flash*`, `tools/q2apps/q2update.py` | Forbidden |
| `userdata` is formatted | `q2install` in `image/src/init/init`, `steamos-install/q2install.sh` | Forbidden |
| Picture memory at `0x9c000000` | `q2logo`, `q2charge`, `qscreen -S` | **Must never run**: they write to a fixed physical address. The Quest 3's is `0xbfc00000`, 111 MB (K), like the 3S's |
| QCA6390 Wi-Fi and Bluetooth | `patches/q2-bt-*`, Bluetooth part of `init` | QCA6490, as on the 3S |

## Quest 3S against Quest 3

| Part | Quest 3S | Quest 3 | Work | Risk |
| --- | --- | --- | --- | --- |
| Names | `panther` | `eureka` (K). Retail boards: `eureka-pvt1.0`, `pvt1.1`; which one: ? | Check for `eureka` before anything is sent | Low |
| Panels | One, 1920x3664, eyes stacked, turned by 270 degrees | **Two, 2064x2208 each**, 90 Hz at the start, 72 Hz and up, `panel-orientation = "180"`, display topology `4 4 2` instead of `2 2 2` (K). Makers: Sharp, JDI, BOE (K); which one: ? | Every `1920`, `1832` and `3664` in `init`, `q2vrdisplay.c`, `q2warp.comp`, `driver_q2hmd.cpp`, `qscreen.c`, `remote.py` | **High** |
| Mode and planes | Two planes | One mode of 4128x2208 on four planes. The connector has to be in every commit, and the width has to be divisible by 32 (OLD) | `q2kmsd` in `init` | **High** |
| Panel supply | No problem known | `display_panel_vsp_en` (K). If `msm_drm` loads before it, both screens go dark after 30 s (OLD) | `init-ramtest`: load `msm_drm` last | Medium |
| Lenses | The Quest 2's model | Read again from this headset, see `quest3/src/lens.h` and `Quest3-RAM-Test.md`: other curve, 0.0301937 m per tangent, 44/55/54/40 degrees up/down/out/in, tilt 21.0 degrees (measured), shift 147 px | New lens model in driver, layer and shader | **High** |
| Projection | Up and down nearly equal | 44 and 55 degrees: the wrong order bends the world (OLD) | `GetProjectionRaw` | Medium |
| Lens distance sensor | `ak09973` | `ak09973` **and** `as5510` in the device tree (K); which one answers: ? | `island-inner.sh`, `hardware.sh`, driver list | Medium |
| Speakers | MAX98388 | The same (K). The sound service has to be started after the charger, and needs a kernel fix for a RAM boot (OLD) | `sound.sh`, a patch for `gpr-lite.c` and `spf-core.c` | Medium |
| Headphone socket | None | AK4333 (K) | Driver and mixer settings in `sound.sh` | Low |
| Charging | PMIC | A CYPD3177 as well (K) | Its driver. Leave out `pdfu_initiator`, it updates chargers | Medium |
| Wi-Fi, Bluetooth | QCA6490 | The same. Needs the regulator SGM62110 (K) loaded before `cnss2` (OLD) | Driver list | Low |
| Bluetooth stops answering | Restarted by `hardware.sh` | The kernel crashed instead (OLD) | A patch for `hci_qca.c` | Medium |
| Motion sensor | 3S sample format | 22-byte samples (OLD). Only matters for our own reader, Meta's tracker reads them itself | Fallback reader | Low |
| Tracking service | `ro.hardware=panther` | `eureka`, and the lens sensor's path as a property (OLD) | `island-inner.sh` | Medium |
| Head position | Offset from the 3S | Already the point between the eyes (OLD) | `metapose.c` | Low |
| Depth sensor | None | Has one: projector `nautilus` (K), a `dtof` calibration file (OLD) | Left out | None |
| Controllers | Touch Plus | Touch Plus | SteamVR model already right | Low |

## Bound to one Quest OS build

These patch or read Meta's programs at fixed addresses. They only fit the build they were made for, so **the build on the headset decides how much works at once**.

| What | Where | Known for |
| --- | --- | --- |
| Two instructions in `libtrackingengines.so` | `TE_CALL`, `TE_MSG` in `image/src/island/shim.c` | 3S: `0x9a1820`. Quest 3, build 53145330037100520: `0xa61d30` (OLD) |
| Controller firmware check in `libsyncboss.so` | `syncboss_init` in `shim.c` | 3S only |
| 10 s wait in `libripcclient.oculus.so` | `RIPC` in `quest3s/pack_island.py` | 3S. Quest 3: ? |
| Camera library `com.qti.settings.halliday.so` | `quest3s/pack_island.py` | 3S. The Quest 3's name: ? |

## Mistakes the base would make

1. **`scripts/kernel-config.sh` drops every `=m`.** It only understands `=y` and `is not set`. Meta's `oculus_eureka_defconfig` has 13 options with `=m`, among them `AS5510`, `SND_SOC_AK4333` and `REGULATOR_SGM62110`. Given to the script as a fragment, those drivers would be missing without an error. It has to learn `=m`, and check the result.
2. **`config/quest3s-kernel.config` has the Quest 3's chips switched off**, for example `CHARGER_CYPD3177` and `META_SWD_STM32G0`. The Quest 3 needs its own: `oculus_anorak_defconfig` + `oculus_eureka_defconfig`, or `/proc/config.gz` from the headset if it is readable.
3. **The Quest 3's own drivers are in no list.** `modules.load.late` has no `ak4333` and no `sgm62110`, so they would never be loaded, and `config/quest3s-modules.txt`, which the build checks against, lacks them and `as5510` too.

## Safety: what "RAM only" covers

- **`fastboot boot` is not completely free of writes.** On the 3S its one write is clearing the active slot's "unbootable" flag (`docs/Continue-Here.md`, from the bootloader's machine code). The Quest 3's bootloader was not looked at; expect the same.
- **`--storage copy` and `--storage run`** of `pack_ramtest.py` erase `userdata`, and `quest3s/storage.sh boot` writes the boot partition, all of it from an image that was started with `fastboot boot`. A Quest 3 image must not contain `storage.sh` and must refuse `--storage`. `ufs_qcom.ko` is in three images: `quest3/install.img` and `quest3/steamos-own.img` (see "SteamOS on the headset" in `Quest3-Status.md`), and `quest3/backup.img`, which reads the storage for the backup: `q3keep` locks every disk and partition against writing first (`BLKROSET`), serves nothing if one is still open, opens them for reading only, and has no code that writes.
- **`q3s-no-mcu-flashing.patch` leaves two doors to the motion chip.** It closes the `update_firmware` file and `/dev/syncboss0`. It does not touch the driver's device file (`META_SWD_DIRECTFD`, which has a chip-erase call) or its debugfs files (`META_SWD_DEBUG`: `erase_chip`, `force_write_all`). Both are off in Meta's Quest 3 configuration. The build has to stop if either is ever on.
- **Leaving our storage driver out is not enough.** The bootloader puts Meta's `vendor_boot` drivers into the same memory, `ufs_qcom.ko` among them, and with `CONFIG_MODVERSIONS` a stock driver can load into our kernel when its symbols match. `quest3/init` deletes the storage, charger-update and secure-processor drivers before it loads anything, and restarts if one is still there.
- `persist` holds this headset's calibration and keys. Read only, never mounted for writing.

## Taken from Quest1-SteamOS

| Idea | Does it fit the Quest 3? |
| --- | --- |
| Boot only with `fastboot boot`, written down as a hard rule (`AGENTS.md`) | Yes. `quest3/probe.py` only knows `getvar`, and the boot tool will only know `getvar` and `boot` |
| `recon/`: the stock headset's state saved before the first test | Yes. `quest3/probe.py` does it, without serial numbers |
| A time limit on every test, one change at a time | Yes |
| Meta's files stay out of the repository and are read from the owner's headset | Yes, same rule |
| Small stand-in services for Meta's tracker (`src/ovrstub`) | Already in the base in another form (`island/host.c`) |
| Its start video plays while the rest loads | Yes, later |
| Meta's partitions mounted read-only on the headset | **No.** That needs the storage driver. Without it nothing can write to the storage at all, so the files come from the PC |
| libhybris, Monado, the Adreno 540 layer, kernel 4.4 | **No.** Turnip supports this GPU, and SteamVR drives the panels through the base's own layer |

## Open questions, and the command that answers each

All of these only read. `quest3/probe.py` runs the `adb` ones together and saves them without serial numbers. With the headset in its bootloader it also reads the `fastboot` ones.

| Question | Command | Blocks |
| --- | --- | --- |
| Which Quest OS build? | `adb shell getprop ro.build.version.incremental` | Tracking, sound |
| Is it `eureka`, which board? | `adb shell cat /proc/device-tree/compatible` | Everything |
| Unlocked, which slot? | `adb shell getprop ro.boot.flash.locked`, `adb shell getprop ro.boot.slot_suffix` | RAM boot |
| How large may an image be? | `fastboot getvar max-download-size` | RAM boot |
| Stock kernel configuration? | `adb pull /proc/config.gz` | Kernel |
| Are GPU, Wi-Fi and sound firmware readable without root? | `adb shell ls -lL /vendor/firmware` | GPU, Wi-Fi, sound |
| Is the calibration readable without root? | `adb shell ls -l /persist/calibration` | Tracking |
| Which lens sensor? | `adb shell ls -l /sys/bus/i2c/drivers/as5510 /sys/bus/i2c/drivers/ak09973` | Distance between the eyes |
| Which panel maker? | Not visible without root: `cmdline` in the first RAM boot's report | Display |

## Order of work

1. Kernel: own configuration, `=m` in `kernel-config.sh`, the build stops when a needed driver is missing or a flash door is open.
2. `quest3/` image without storage: starts, LED, USB console, report. First RAM boot.
3. Two panels: planes, turn by 180 degrees, shift and tilt.
4. Wi-Fi, charging, sound.
5. SteamOS's desktop from the PC's disk.
6. Lens model in SteamVR, then tracking.
