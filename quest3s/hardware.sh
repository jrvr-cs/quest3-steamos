#!/bin/sh
# /opt/q3s/hardware (q3s-hardware.service): battery, Wi-Fi and Bluetooth.
for p in /sys/devices/system/cpu/cpufreq/policy*; do echo schedutil > $p/scaling_governor; done   # it starts at full speed, always

# Wi-Fi and Bluetooth are one chip. It starts with Bluetooth's half powered, and then the router does not confirm any of Wi-Fi's
# messages. Once Wi-Fi has connected with that half off, both work together.
bt() { for r in /sys/class/rfkill/*; do [ "$(cat $r/name)" != bt_power ] || echo $1 > $r/soft; done; }
bt 1

# Without this file the driver makes up a new address at every start. Steam ties a saved network to the address, so it never joined
# again. (The driver's other way in, debugfs cnss_utils/mac_address, refuses every address.) It starts like the driver's own: from 02,
# which it keeps for its other interfaces, it would make 00.
M=/var/lib/q3s/wlan_mac.bin
[ -s $M ] || printf 'Intf0MacAddress=00037f%s\nEND\n' "$(od -An -N3 -tx1 /dev/urandom | tr -d ' ')" > $M
cp $M /opt/q3s/firmware/wlan/qca_cld/

# Bluetooth's address is in this file, and it is 00:00:00:00:5A:AD in every headset. Its own: Wi-Fi's with the last bit the other way.
B=/opt/q3s/firmware/qca; m=$(sed -n 's/.*=00037f//p' $M)
if [ ${#m} = 6 ] && [ "$(od -An -tx1 -j80 -N4 $B/hpnv21.bin)" = " 02 00 06 00" ]; then   # setting 2 (the address), 6 bytes, last byte first
  cp --remove-destination $B/hpnv21.bin $B/htnv21.bin
  printf "\\x$(printf %02x $((0x${m#????} ^ 1)))\\x$(echo $m | cut -c3-4)\\x$(echo $m | cut -c1-2)\\x7f\\x03\\x00" | dd of=$B/htnv21.bin bs=1 seek=92 conv=notrunc 2>/dev/null
fi

# Android tells the Wi-Fi driver this way that its firmware can be read now
[ -e /sys/class/net/wlan0 ] || echo 1 > /sys/devices/platform/soc/b0000000.qcom,cnss-qca6490/fs_ready
i=0; until [ -e /sys/class/net/wlan0 ]; do i=$((i+1)); [ $i -gt 30 ] && { echo "no wlan0"; break; }; sleep 1; done

i=0; until nmcli -t -f DEVICE,STATE dev 2>/dev/null | grep -q '^wlan0:connected'; do i=$((i+1)); [ $i -gt 30 ] && { echo "Wi-Fi is not connected"; break; }; sleep 1; done

# What a PC's USB port gives; the charger starts at 100 mA. The ADSP makes this file, 17 s after the start. A wall charger agrees on more.
u=/sys/class/power_supply/usb
[ "$(cat $u/online)" = 1 ] && [ "$(cat $u/input_current_limit)" -lt 500000 ] && echo 500000 > $u/input_current_limit

bt 0; sleep 1
# When the chip hangs, only its power off and on helps, and the driver does that only for chips it powers itself. So the first command
# without an answer ends this program, and systemd starts it again.
{ dmesg -W | grep -m1 -q 'Bluetooth: hci.* tx timeout'; echo "Bluetooth's chip does not answer: starting it again"; pkill -KILL -x q3sbtattach; } &
/usr/bin/q3sbtattach /dev/ttyHS0 8
case $? in 0|143) exit 0;; esac   # ended on purpose (deep sleep does)
exit 1
