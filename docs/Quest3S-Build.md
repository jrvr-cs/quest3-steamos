# Building for the Quest 3S

**Untested at the moment.** The Quest 3S parts worked on a Quest 3S in December 2026. They were taken out and put back on 2027-01-01, and the files that both headsets share have changed since. Only their tests on a PC have run again.

The image is only for `fastboot boot`, never for `fastboot flash`. Quest OS stays untouched, except with `--storage copy`, which erases its apps and data.

## The image

1. Run the workflow `build-quest3s-kernel`. Its artifact has `Image-Quest3S` and `q3smodules-Quest3S.tar.gz`.
2. Get `boot.img` and `vendor/firmware` out of the Quest OS firmware that is installed on the headset.
3. Use `quest3/prebuilt/q3nbd`, or compile `quest3s/q3nbd.c`.
4. Take `boot_steamos_usb.img` from a release of [the Quest 2 port](https://github.com/Pubert-CS/quest2-steamos). It is not in this repository.

```
python quest3s/pack_ramtest.py --stock boot.img --base boot_steamos_usb.img --out boot_q3s_ramtest.img --kernel Image-Quest3S --modules q3smodules-Quest3S.tar.gz --firmware <vendor/firmware> --steamos quest3/prebuilt/q3nbd
```

`tools/q3s_serve.py` then gives the headset its disk over the USB cable. The other options are at the top of `quest3s/pack_ramtest.py`.

## Meta's tracking test

Four small programs, built with the Android NDK (its `clang`), then the archive. `<firmware>` is the extracted Quest OS firmware. The archive holds Meta's and Qualcomm's files: keep it out of git and off the internet.

```
export MSYS_NO_PATHCONV=1    # Git Bash on Windows would change /system/bin/linker64
F="--target=aarch64-linux-android30 -O2 -w -DQ3S -nostdlib -fuse-ld=lld -Wl,-z,max-page-size=4096"
S="-Limage/src/island/stub -l:libc.so -l:libdl.so"
clang $F -fPIC -shared -Wl,-soname,libq2island.so -Wl,--hash-style=both -o libq2island.so image/src/island/shim.c $S
clang $F -fPIE -pie -Wl,-dynamic-linker,/system/bin/linker64 -Wl,-z,now -Wl,--hash-style=gnu -o q2islandhost image/src/island/host.c $S
clang --target=aarch64-linux-android34 -O2 -Wall -o q3camera quest3s/q3camera.c -ldl
clang --target=aarch64-linux-gnu -O2 -static -nostdlib -ffreestanding -fno-stack-protector -fno-builtin -fuse-ld=lld -fno-math-errno \
  -DQ3S -o q2metapose image/src/island/metapose.c    # -DQ3S: with recentering. Without it the Quest 2's, the same as before
python -I quest3s/pack_island.py <firmware> libq2island.so q2islandhost q3camera q2metapose q3s-meta.tar.gz
```

After a change to `native_handle_clone()` in `shim.c`: build `tools/test_handle.c` (command at its top) and run it with the new library on a headset, as the plain adb user.

What to do with it on the headset: "Meta's tracking" in `docs/Quest3S-Drivers.md`.

## Gamescope's pictures straight to the lens warp

A Vulkan layer for gamescope, built like the port's own ("Rebuilding the Vulkan layer by hand" in `docs/BUILDING.md` of commit `e80e344`, which also explains `<vulkan headers>` and `libc.so.6`):

```
clang --target=aarch64-linux-gnu -O2 -fPIC -shared -nostdlib -ffreestanding -fno-stack-protector -fvisibility=hidden \
  -I<vulkan headers> -fuse-ld=lld -Wl,-soname,libq3sdirect.so -Wl,--no-undefined -o lib/libq3sdirect.so quest3s/q3sdirect.c libc.so.6
tar -czf direct.tgz --mode=755 lib/libq3sdirect.so
```

Give `direct.tgz` to `quest3s/pack_ramtest.py` with `--add`. Without it the desktop works too, with the pictures going through Xvfb.

gamescope's own Vulkan layer comes from the workflow `build-q3s-gamescope-layer.yml` (release 3.17.4, only the layer; SteamOS's gamescope 3.16.30 stays). Put its file, `libVkLayer_FROG_gamescope_wsi_aarch64-Quest3S.so`, into an archive as `lib/libVkLayer_FROG_gamescope_wsi_aarch64.so` and give that to `pack_ramtest.py` with `--add` too. `quest3s/steamos-root.sh` puts it into `/opt/q3s/vulkan/wayland`, only for Wayland programs, which crash with SteamOS's: `VK_IMPLICIT_LAYER_PATH=/opt/q3s/vulkan/wayland <program>`. SteamOS's stays the normal one, because Steam's desktop screen is black with the newer one. Why: the old layer handles the program's window events in the middle of `vkQueuePresentKHR`, so a program that then makes new pictures loses the ones the layer is still using.

`build-q3s-xrtest.yml` builds `hello_xr`, Khronos' OpenXR sample, to test SteamVR without a Steam account. It is in no image.

## Backup of Quest OS

Not yet tried on a real Quest 3S. Put `Image-Quest3S` and `q3smodules-Quest3S.tar.gz` into `quest3s/parts/`, connect the headset in Quest OS, run `python quest3/installer.py` and press **Back up Quest OS**. It is the Quest 3's backup (`quest3/backup.py`) with an image built by `python quest3/image.py --backup --quest3s`: it only reads, and every partition is locked against writing first. Nothing can write a Quest 3S's backup back yet.
