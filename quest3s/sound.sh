#!/bin/sh
# /opt/q3s/sound (q3s-sound.service): starts the ADSP with the two Meta programs its audio part waits for, then plays
# what comes into the pipe /run/q3s-sound (48 kHz, stereo, 16 bit).
A=/opt/q3s/android
in_android() { LD_LIBRARY_PATH=/vendor/lib64:/system/lib64 exec chroot $A "$@"; }
mkdir -p $A/dev $A/sys $A/proc $A/data/vendor/audio
for d in dev sys proc; do mountpoint -q $A/$d || mount --rbind /$d $A/$d; done
mkdir -p $A/vendor/firmware; cp /opt/q3s/firmware/*.jsn $A/vendor/firmware/
chmod 666 /dev/adsprpc-smd* /dev/dma_heap/*
# the kernel holds the sound card back until the microphones' lock has a driver: give it one that does nothing
D=/sys/bus/platform/devices/vendor:sensorlock
[ -e $D/driver ] || { echo alarmtimer > $D/driver_override; echo vendor:sensorlock > /sys/bus/platform/drivers_probe; }

in_android /vendor/bin/pd-mapper & sleep 1
grep -q running /sys/class/remoteproc/remoteproc0/state || echo 1 > /sys/kernel/boot_adsp/boot
sleep 3
in_android /vendor/bin/audioadsprpcd audiopd &
i=0; until grep -q '^ *0 ' /proc/asound/cards; do i=$((i+1)); [ $i -gt 20 ] && { echo "no sound card"; exit 1; }; sleep 1; done
mix() { ( in_android /system/bin/tinymix "$@" ) > /dev/null; }
for s in Left Right; do mix "${s}Spk DAI Sel Mux" $s; mix "${s}Spk Speaker Volume" 3; mix "${s}Spk Digital Volume" 127; done
P=/run/q3s-sound; [ -p $P ] || mkfifo -m 666 $P
echo "ready: $P"
while :; do ( in_android /vendor/bin/q3stone - 0.1 ) < $P 2>&1 | grep -E "refused|: -"; done
