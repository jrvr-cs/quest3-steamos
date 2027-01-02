#!/usr/bin/env python3
"""light.py: reads the Quest 3S light sensor (ST VD6283, /dev/vd6281) once. More light is a higher number.

The registers and their order are the ones Meta's libstals.so uses (STALS_Init, STALS_SetExposureTime, STALS_Start, STALS_GetAlsValues).
"""
import fcntl, os, sys, time

dev = os.open("/dev/vd6281", os.O_RDWR)


def reg(index, value=None):
    b = bytearray([index, value or 0])
    fcntl.ioctl(dev, 0xC0027202 if value is None else 0x40027201, b)   # VD6281_IOCTL_REG_RD, VD6281_IOCTL_REG_WR
    return b[1]


if (reg(0), reg(1) & 0xF8) != (0x70, 0xB8):
    sys.exit("no VD6281 or VD6283 there")
reg(0xFE, 1); reg(0xFE, 0); reg(0x58, 0)   # restart; it loads its factory values
for _ in range(100):
    if reg(0x5A) & 10 == 10:
        break
    time.sleep(0.001)
else:
    sys.exit("the sensor does not start")
for i in range(6):
    reg(0x25 + i, 0x0D)   # gain
reg(0x32, 3)
reg(0x1E, 62); reg(0x1D, 0)   # 62 x 1.6 ms
reg(0x2E, 0x1F); reg(0x2D, 1)   # all six channels
reg(3, 1)   # one measurement
end = time.time() + 1
while reg(2) & 2:   # 0: ready
    if time.time() > end:
        sys.exit("no measurement after 1 s")
    time.sleep(0.005)
print(" ".join(f"{n}={int.from_bytes(bytes(reg(6 + 4 * i + k) for k in range(3)), 'big')}" for i, n in enumerate(("ch1", "ch2", "ch3", "ch4", "ch5", "ch6"))))
reg(3, 0)
