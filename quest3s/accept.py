#!/usr/bin/env python3
"""accept.py: the acceptance test of SteamOS on a Quest 3S that needs no person (check.py is the one that does).

As root on the headset, while SteamVR runs with /var/lib/q3s/stayawake:

    accept.py state     one look at everything: tracking, picture, sound, Wi-Fi, Bluetooth, services, faults
    accept.py path      known movement in all directions in, what SteamVR gives to programs out
    accept.py buttons   the same for the buttons, as a game with SteamVR's menu closed; the menu button opens and closes it
    accept.py vibrate   a game makes each controller vibrate: its motion sensor feels it (the controllers have to be awake)
    accept.py center    menu button held, extra button: the head is straight ahead at 1.6 m again
    accept.py sleep     power button, lying still, picked up; power button twice; then state
    accept.py wifi      Wi-Fi off and on again
    accept.py bluetooth Bluetooth off and on 60 times; its chip loses power and is started again
    accept.py settings  72 and 120 Hz and SteamVR's own menu, chosen as the settings page does it; then as before
    accept.py restart   SteamVR stopped and started, then state
    accept.py all       all of them
    accept.py record SECONDS FILE   writes real movement down;   accept.py judge FILE   looks for jumps, gaps and wrong axes in it

One line for each check: "ok" or "BAD", the numbers. The exit code is the number of BAD ones.
"""
import ctypes as C
import json
import math
import mmap
import os
import re
import signal
import struct
import subprocess
import sys
import time

POSE, CTL, VRFILE = "/dev/shm/q2pose", "/dev/shm/q2ctl", "/run/user/1000/q3s-accept"
HEAD, LEFT, RIGHT = 0, 1, 2
bad = []


def check(ok, what, numbers=""):
    print("ok  " if ok else "BAD ", what, numbers, flush=True)
    if not ok:
        bad.append(what)
    return ok


def sh(cmd, timeout=30):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, errors="replace").stdout.strip()
    except subprocess.TimeoutExpired:
        return ""


def steamos(cmd):
    return sh("runuser -u steamos -- env XDG_RUNTIME_DIR=/run/user/1000 " + cmd)


def until(what, seconds, step=.5):
    """Seconds until what() is true, or None."""
    t = time.monotonic()
    while time.monotonic() - t < seconds:
        if what():
            return time.monotonic() - t
        time.sleep(step)


# Rotations are 3x3 row lists, places are lists of 3.

def matrix(axis, angle):
    n = math.sqrt(sum(a * a for a in axis)) or 1
    x, y, z = (a / n for a in axis)
    c, s = math.cos(angle), math.sin(angle)
    d = 1 - c
    return [[c + x * x * d, x * y * d - z * s, x * z * d + y * s], [y * x * d + z * s, c + y * y * d, y * z * d - x * s],
            [z * x * d - y * s, z * y * d + x * s, c + z * z * d]]


def mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def turned(a, v):
    return [sum(a[i][k] * v[k] for k in range(3)) for i in range(3)]


def back(a):
    return [list(r) for r in zip(*a)]


def quaternion(m):
    w = math.sqrt(max(0, 1 + m[0][0] + m[1][1] + m[2][2])) / 2   # the test never turns by half a circle
    return w, (m[2][1] - m[1][2]) / 4 / w, (m[0][2] - m[2][0]) / 4 / w, (m[1][0] - m[0][1]) / 4 / w


def rotation(q):
    w, x, y, z = q
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]]


def degrees(a, b):
    return math.degrees(math.acos(max(-1, min(1, (sum(a[i][k] * b[i][k] for i in range(3) for k in range(3)) - 1) / 2))))


def apart(a, b):
    return math.dist(a, b)


# ---- the known movement: rest, then 3 s for each axis, then all at once. Everything returns to where it was.

MOVES = [("rest", (0, 0, 0), (0, 0, 0)), ("left and right", (.3, 0, 0), (0, 0, 0)), ("up and down", (0, .3, 0), (0, 0, 0)),
         ("forward and back", (0, 0, .3), (0, 0, 0)), ("turning", (0, 0, 0), (0, 60, 0)), ("nodding", (0, 0, 0), (40, 0, 0)),
         ("tilting", (0, 0, 0), (0, 0, 30)), ("all at once", (.2, .1, -.2), (25, 40, 15))]
EACH = 3.0


def path(t, base):
    """Rotation, place, speed (world) and turn rate (world) of something at base = (rotation, place), t seconds into the movement."""
    n = min(int(t / EACH), len(MOVES) - 1) if t >= 0 else 0
    _, way, angles = MOVES[n]
    f = 2 * math.pi / EACH
    s, c = math.sin(f * (t - n * EACH)), f * math.cos(f * (t - n * EACH))
    size = math.radians(math.sqrt(sum(a * a for a in angles)))
    local = matrix(angles, size * s)
    rate = [a / (math.sqrt(sum(a * a for a in angles)) or 1) * size * c for a in angles]
    return mul(base[0], local), [p + w * s for p, w in zip(base[1], way)], [w * c for w in way], turned(base[0], rate), rate


class Feeder:
    """Writes the head, both hands and the controllers' buttons instead of Meta's readers, which are stopped meanwhile."""
    def __enter__(self):
        self.pids = [int(p) for name in ("[q]2metapose", "[q]2ctlinput.py") for p in sh(f"pgrep -f '{name}'").split()]
        for p in self.pids:
            os.kill(p, signal.SIGSTOP)
        time.sleep(.05)
        self.pose, self.ctl = (mmap.mmap(os.open(f, os.O_RDWR), 4096) for f in (POSE, CTL))
        d = self.pose[:]
        self.head = rotation(struct.unpack_from("<4d", d, 8)), list(struct.unpack_from("<3d", d, 72))
        self.before = d[256:512]
        self.n = 0
        return self

    def __exit__(self, *_):
        self.pose[256:512] = self.before
        for p in self.pids:
            os.kill(p, signal.SIGCONT)

    def hands(self):
        """20 cm to each side, 30 cm lower and 40 cm in front of the head, pointing where it looks."""
        return [(self.head[0], [p + o for p, o in zip(self.head[1], turned(self.head[0], (x, -.3, -.4)))]) for x in (-.2, .2)]

    def write(self, head, hands=(), buttons=((), ())):
        """head and hands: what path() gives. buttons: for each hand {place in the record: value}."""
        self.n += 1
        now, m = time.monotonic(), self.pose
        s = struct.unpack_from("<I", m, 0)[0] | 1
        struct.pack_into("<I", m, 0, s)
        r, p, v, w, local = head
        struct.pack_into("<8d", m, 8, *quaternion(r), now, *local)
        struct.pack_into("<3dII4d", m, 72, *p, 0x4154454d, self.n, now, *v)
        struct.pack_into("<6d", m, 136, *[0] * 6)
        for h, (r, p, v, w, _) in enumerate(hands):
            struct.pack_into("<IId13d", m, 256 + 128 * h, 0x4c54434d, self.n, now, *quaternion(r), *p, *v, *w)
        struct.pack_into("<I", m, 0, (s + 1) & 0xffffffff)
        c = self.ctl
        s = struct.unpack_from("<I", c, 0)[0] | 1
        struct.pack_into("<I", c, 0, s)
        for h in range(len(hands)):
            rec = [1e6 + self.n, 1] + [0] * 12 + [80, 0]
            for i, value in dict(buttons[h]).items():
                rec[i] = value
            struct.pack_into("<16d", c, 8 + 128 * h, *rec)
        struct.pack_into("<I", c, 0, (s + 1) & 0xffffffff)


# ---- what SteamVR gives to a program. SteamVR only talks to its own user, so this part runs as steamos and writes to a file.

def openvr(kind):
    """kind: 1 is a game, 2 an overlay."""
    h = open("/opt/steamvr/tools/hellovr_vulkan_linux/src/openvr/headers/openvr_capi.h", errors="replace").read()
    v = C.CDLL("/opt/steamvr/bin/linuxarm64/libopenvr_api.so")
    e = C.c_int()
    v.VR_InitInternal2.restype = C.c_uint32
    v.VR_InitInternal2(C.byref(e), kind, None)
    if e.value:
        sys.exit(f"SteamVR answers {e.value}")
    v.VR_GetGenericInterface.restype = C.c_void_p
    v.VR_GetGenericInterface.argtypes = [C.c_char_p, C.POINTER(C.c_int)]

    def functions(name):
        i = h.index(f"struct VR_{name}_FnTable")
        names = re.findall(r"OPENVR_FNTABLE_CALLTYPE \*(\w+)\)\(", h[i:h.index("};", i)])
        version = re.search(rf'{name}_Version = "([^"]+)"', h)[1]
        t = C.cast(v.VR_GetGenericInterface(b"FnTable:" + version.encode(), C.byref(e)), C.POINTER(C.c_void_p))
        return lambda f, res, *args: C.CFUNCTYPE(res, *args)(t[names.index(f)])
    return functions


def watch_steamvr(seconds, kind):
    vr = openvr(1 if kind > 2 else kind)   # 3, 4: a game that makes the left, right controller vibrate
    f, menu = vr("IVRSystem"), vr("IVROverlay")("IsDashboardVisible", C.c_bool)
    hand = f("GetTrackedDeviceIndexForControllerRole", C.c_uint32, C.c_int)
    get = f("GetDeviceToAbsoluteTrackingPose", None, C.c_int, C.c_float, C.c_void_p, C.c_uint32)
    state = f("GetControllerState", C.c_bool, C.c_uint32, C.c_void_p, C.c_uint32)
    pulse = f("TriggerHapticPulse", None, C.c_uint32, C.c_uint32, C.c_uint16)

    class M34(C.Structure):
        _fields_ = [("m", C.c_float * 12)]
    zero = [f(n, M34) for n in ("GetSeatedZeroPoseToStandingAbsoluteTrackingPose", "GetRawZeroPoseToStandingAbsoluteTrackingPose")]
    poses, st, end = (C.c_ubyte * (80 * 64))(), (C.c_ubyte * 64)(), time.monotonic() + seconds
    with open(VRFILE + ".new", "w") as out:
        while time.monotonic() < end:
            get(2, 0., poses, 64)   # 2: the driver's own space
            line = {"t": time.monotonic(), "menu": menu(), "d": []}
            for i in 0, hand(1), hand(2):
                if i >= 64:
                    line["d"].append(None)
                    continue
                v = struct.unpack_from("<12f6fI??", bytes(poses[i * 80:i * 80 + 80]))
                size = next((s for s in (60, 64) if i and state(i, st, s)), 0)
                b = struct.unpack_from("<QQ10f", bytes(st), 4 if size == 60 else 8) if size else None
                line["d"].append({"m": [round(x, 5) for x in v[:12]], "ok": bool(v[19]), "result": v[18], "b": b and [b[0], b[1], [round(x, 3) for x in b[2:]]]})
            line["zero"] = [[round(x, 4) for x in z().m] for z in zero]
            out.write(json.dumps(line) + "\n")
            out.flush()
            if kind > 2:
                pulse(hand(kind - 2), 0, 3999)
            time.sleep(.01)
    os.replace(VRFILE + ".new", VRFILE)


class SteamVR:
    """with SteamVR(5) as v: ...; afterwards v.lines has what it said in those 5 s."""
    def __init__(self, seconds, kind=2):
        self.seconds, self.kind = seconds, kind

    def __enter__(self):
        sh(f"rm -f {VRFILE} {VRFILE}.new")
        self.p = subprocess.Popen(["runuser", "-u", "steamos", "--", "env", "HOME=/home/steamos", "XDG_RUNTIME_DIR=/run/user/1000", sys.executable,
                                   os.path.abspath(__file__), "watch", str(self.seconds), str(self.kind)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        until(lambda: os.path.exists(VRFILE + ".new") or self.p.poll() is not None, 15, .05)
        return self

    def __exit__(self, *_):
        err = self.p.communicate(timeout=self.seconds + 30)[1]
        self.lines = [json.loads(l) for l in open(VRFILE)] if os.path.exists(VRFILE) else []
        if not self.lines:
            print("     SteamVR gave nothing:", err.strip()[-200:])


def compare(lines, base, start, what):
    """The largest difference between what went in and what came out of SteamVR for one thing, for each movement."""
    got = [(l["t"] - start, [l["d"][what]["m"][i:i + 3] for i in (0, 4, 8)], [l["d"][what]["m"][i] for i in (3, 7, 11)], l["d"][what]["ok"])
           for l in lines if l["d"][what] and 0.5 < l["t"] - start < EACH * len(MOVES) - .1]
    if not got:
        return None
    r, p = path(got[0][0], base)[:2]   # at rest: what the driver adds (a hand is not held at its middle) is the same at all times
    turn, off = mul(back(r), got[0][1]), turned(back(r), [a - b for a, b in zip(got[0][2], p)])

    def errors(late):
        out = {}
        for t, gr, gp, _ in got:
            r, p = path(t - late, base)[:2]
            name = MOVES[min(int(t / EACH), len(MOVES) - 1)][0]
            a, b = degrees(mul(r, turn), gr), apart([x + y for x, y in zip(p, turned(r, off))], gp)
            o = out.get(name, (0, 0))
            out[name] = max(o[0], a), max(o[1], b)
        return out
    late = min((x / 1000 for x in range(0, 60, 2)), key=lambda x: sum(a / 2 + b * 100 for a, b in errors(x).values()))
    return late, errors(late), sum(1 for g in got if not g[3]), len(got)


# place in the record of /dev/shm/q2ctl, value; who has it
BUTTONS = {"X/A": (12, 1), "Y/B": (12, 2), "stick pushed": (12, 4), "trigger": (8, 1.), "grip": (9, 1.), "stick right": (10, 1.), "stick up": (11, 1.)}


def movement():
    with Feeder() as f, SteamVR(EACH * len(MOVES) + 1) as v:
        base, start = [f.head] + f.hands(), time.monotonic()
        while (t := time.monotonic() - start) < EACH * len(MOVES):
            f.write(path(t, base[0]), [path(t, b) for b in base[1:]])
            time.sleep(.002)
    for what, name in (HEAD, "head"), (LEFT, "left hand"), (RIGHT, "right hand"):
        c = compare(v.lines, base[what], start, what)
        if not check(c is not None, f"{name} reaches SteamVR"):
            continue
        late, worst, lost, n = c
        check(lost == 0, f"{name}: valid all the time", f"{n - lost} of {n}")
        for m, (a, b) in worst.items():
            check(a < 2 and b < .015, f"{name}, {m}", f"{a:.2f} degrees, {b * 1000:.1f} mm off")
        check(late < .03, f"{name}: delay", f"{late * 1000:.0f} ms")


def buttons():
    def rest(seconds, hand=0, keys=()):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            both = [{}, {}]
            both[hand] = dict(keys)
            f.write(path(0, base[0]), [path(0, b) for b in base[1:]], both)
            time.sleep(.004)

    def menu():
        return json.loads(open(VRFILE + ".new").read().split("\n")[-2])["menu"]
    with Feeder() as f, SteamVR(32, 1) as v:
        base = [f.head] + f.hands()
        rest(4)
        turns = []
        for hand in 1, 0, 1, 0:   # the menu button of each hand, twice; then the menu has to be closed for the game to get anything
            before = menu(); rest(.15, hand, {12: 8}); rest(2); turns.append((hand, before, menu()))
        if menu():
            rest(.15, 1, {12: 8}); rest(2)
        presses = []
        for hand in 0, 1:
            for name, (at, value) in BUTTONS.items():
                begin = time.monotonic()
                while (t := time.monotonic() - begin) < .5:
                    both = [{}, {}]
                    if .1 < t < .35:
                        both[hand] = {at: value}
                    f.write(path(0, base[0]), [path(0, b) for b in base[1:]], both)
                    time.sleep(.004)
                presses.append((hand, name, begin))
        rest(1)
    for hand in 0, 1:
        t = [(a, b) for h, a, b in turns if h == hand]
        check(all(a != b for a, b in t), f"{'right' if hand else 'left'} hand: menu button opens and closes the menu", str(t))
    seen = {}
    for hand, name, begin in presses:
        for other in 0, 1:
            rows = [(l["t"] - begin, l["d"][1 + other]["b"]) for l in v.lines if 0 < l["t"] - begin < .5 and l["d"][1 + other] and l["d"][1 + other]["b"]]
            off = [b for t, b in rows if t < .09]
            on = [b for t, b in rows if .2 < t < .33]
            if off and on:
                keys = off[-1][0] ^ on[-1][0]
                axes = [i for i in range(10) if abs(off[-1][2][i] - on[-1][2][i]) > .5]
                if keys or axes:
                    seen.setdefault((hand, name), []).append((other, tuple(k for k in range(64) if keys >> k & 1), tuple(axes)))
    for hand in 0, 1:
        got = {name: seen.get((hand, name)) for name in BUTTONS}
        missing = [n for n, g in got.items() if not g]
        wrong = [n for n, g in got.items() if g and [x[0] for x in g] != [hand]]
        same = len(set(map(str, got.values()))) < len(got) - max(0, len(missing) - 1)
        check(not missing and not wrong and not same, f"{'right' if hand else 'left'} hand: buttons",
              f"{len(got) - len(missing)} of {len(got)}, missing {missing}, other hand {wrong}; " + ", ".join(f"{n}={g[0][1:]}" for n, g in got.items() if g))


# ---- one look at everything

def updates(seconds=2.):
    """Updates a second of the head's pose and the longest time without one, from the file itself."""
    m, seen, last, gaps, end = mmap.mmap(os.open(POSE, os.O_RDONLY), 4096, prot=mmap.PROT_READ), 0, None, [0], time.monotonic() + seconds
    t0 = None
    while (now := time.monotonic()) < end:
        n = struct.unpack_from("<I", m, 100)[0]
        if n != last:
            if t0 is not None:
                gaps.append(now - t0); seen += 1
            last, t0 = n, now
        time.sleep(.0003)
    return seen / seconds, max(gaps)


def sink():
    return steamos("pactl get-sink-mute @DEFAULT_SINK@"), steamos("pactl get-sink-volume @DEFAULT_SINK@")


def online():
    gate = sh("ip -4 route show default dev wlan0 | awk '{print $3; exit}'")
    return bool(gate) and "bytes from" in sh(f"ping -c 1 -W 1 -I wlan0 {gate}")


def state():
    check(sh("q3svr status") == "running" and sh("systemctl is-active q3s-meta") == "active", "SteamVR and Meta's tracking run")
    rate, gap = updates()
    check(rate > 600 and gap < .05, "head pose, new ones", f"{rate:.0f} a second, longest gap {gap * 1000:.0f} ms")
    with SteamVR(3) as v:
        pass
    heads = [l["d"][0] for l in v.lines if l["d"][0]]
    check(heads and all(h["ok"] and h["result"] == 200 for h in heads), "SteamVR has the head", f"{sum(h['ok'] for h in heads)} of {len(heads)} looks valid")
    log = "/var/log/q3s/vrlogs/vrserver-stdout.txt"
    until(lambda: int(sh(f"grep -c flips/10s {log}") or 0) > 1, 25)   # the first 10 s have SteamVR's start in them
    flips = [float(x) for x in re.findall(r"\((\d+\.\d)/s\)", sh(f"grep flips/10s {log} | tail -1"))]
    check(flips and min(flips) > 88, "pictures a second on the panel", str(flips))
    lit = sh("cat /sys/class/backlight/*/brightness | sort -n | tail -1")
    check(lit not in ("", "0"), "panel lit", lit)
    check(online(), "Wi-Fi answers")
    mute, volume = sink()
    check(mute.endswith("no") and " 0%" not in volume, "sound on", mute + " " + "".join(volume.split("\n")[:1])[:60])
    t = time.monotonic(); steamos("timeout 8 sh -c 'head -c 384000 /dev/zero | pacat --raw --format=s16le --rate=48000 --channels=2 --latency-msec=100'"); t = time.monotonic() - t
    check(1.5 < t < 4, "sound flows (2 s of silence)", f"{t:.1f} s")
    bt = sh("timeout 5 bluetoothctl show")
    check("Powered: yes" in bt and "5A:AD" not in bt and "SupportedInstances: 0x00" not in bt, "Bluetooth on, with its own address, can advertise")
    seen = sh("upower -e | grep -o 'battery_.*' | tr '\\n' ' '").split()   # what Steam and the desktop show; the charger's driver and the gauge are the same cell
    shown = re.search(r"percentage:\s+(\d+)", sh("upower -i /org/freedesktop/UPower/devices/DisplayDevice"))
    real = int(sh("cat /sys/class/power_supply/battery/capacity") or -99)
    check(len(seen) == 1 and shown and abs(int(shown[1]) - real) <= 3, "one battery, with the right level", f"{' '.join(seen)}: {shown and shown[1]} %, really {real} %")
    low, high, now = (float(sh(f"cat {f}") or "nan") for f in ("/var/lib/q3s/ipdcal/IPD_MIN_ADC", "/var/lib/q3s/ipdcal/IPD_MAX_ADC", "/sys/bus/i2c/drivers/ak09973/*/iio:device*/in_magn_z_raw"))
    check(min(low, high) - 200 < now < max(low, high) + 200, "lens slider", f"{now:.0f} between {low:.0f} and {high:.0f}")
    model = sh("cat /var/lib/q3s/ctlmodel")
    check(model == "frame_controller_" or "plus" in model and all(os.path.exists(f"/opt/steamvr/resources/rendermodels/{model}{s}/{model}{s}.json") for s in ("left", "right")), "the 3S's controller models", model)
    w = sh("runuser -u steamos -- env DISPLAY=:1 xwininfo -root -tree 2>/dev/null | grep 'SteamVR - Keyboard' | grep -oE '[1-9][0-9]+x[0-9]+' | head -1")
    check(w in ("", "1281x419"), "keyboard's window", w or "not open yet")
    down = sh("systemctl --failed --no-legend --plain | awk '{print $1}' | grep -v q3s-accept | tr '\\n' ' '")
    check("q3s" not in down, "no service of the port failed", down)
    faults = sh("dmesg | grep -E 'Oops|BUG:|Kernel panic|kgsl.*(hang|page fault)|gmu.*(timeout|fault)|soft lockup|blocked for more' | grep -v 'Command line' | tail -3 | cut -c1-160")
    check(not faults, "no kernel or GPU fault", faults)
    dumps = sh("coredumpctl list --since -1h --no-legend 2>/dev/null | awk '{print $(NF-1)}' | sort | uniq -c | tr '\\n' ' '")
    print("     crashes in the last hour:", dumps or "none")
    free = int(re.search(r"MemAvailable:\s+(\d+)", open("/proc/meminfo").read())[1]) // 1024
    check(free > 1000, "memory free", f"{free} MB")
    hot = {n: int(sh(f"cat $(dirname $(grep -lx {n} /sys/class/thermal/thermal_zone*/type | head -1))/temp") or 0) / 1000 for n in ("surf-virt-usr", "batt-virt-usr", "soc-usr")}
    check(hot["surf-virt-usr"] < 50 and hot["soc-usr"] < 90, "heat", str(hot))
    print("     battery", sh("cat /sys/class/power_supply/battery/capacity"), "%, up", sh("cut -d. -f1 /proc/uptime"), "s")


# ---- sleep, Wi-Fi, SteamVR again

def asleep():
    return sh("cat /run/q3ssleep/state") == "standby"


def awake():
    return sh("cat /run/q3ssleep/state") in ("", "idle")


def tap(key=116, name="pmic_pwrkey"):
    """A press of a button, put into its input device."""
    e = re.search(rf'Name="{name}"[^\0]*?Handlers=[^\n]*?(event\d+)', open("/proc/bus/input/devices").read())[1]
    with open("/dev/input/" + e, "wb", buffering=0) as f:
        for value in 1, 0:
            f.write(struct.pack("<qqHHi", 0, 0, 1, key, value) + struct.pack("<qqHHi", 0, 0, 0, 0, 0))
            time.sleep(.12)


def vibrate():
    m = mmap.mmap(os.open(POSE, os.O_RDONLY), 4096, prot=mmap.PROT_READ)

    def turning(at, seconds=1.5):
        """How much the controller turns to and fro, as its tracker says, in radians a second; None if nothing new comes from it."""
        w, last, end = [], None, time.monotonic() + seconds
        while time.monotonic() < end:
            n = struct.unpack_from("<I", m, at + 4)[0]
            if n != last:
                w.append(struct.unpack_from("<3d", m, at + 96)); last = n
            time.sleep(.001)
        return len(w) > 50 and (sum(sum((x - sum(v[i] for v in w) / len(w)) ** 2 for i, x in enumerate(v)) for v in w) / len(w)) ** .5 or None
    for name, at, kind in ("left", 256, 3), ("right", 384, 4):
        still = turning(at)
        with SteamVR(3, kind):
            moved = turning(at)
        if not still or not moved:
            print(f"     {name} controller is asleep: not tried")
            continue
        check(moved > 3 * still, f"{name} controller vibrates", f"{still:.4f} at rest, {moved:.4f} rad/s while it should")


def center():
    log = "/var/log/q3s/metapose.txt"
    count = lambda: int(sh(f"grep -c recentered {log}") or 0)
    pid = [int(p) for p in sh("pgrep -f '[q]2ctlinput.py'").split()]
    c = mmap.mmap(os.open(CTL, os.O_RDWR), 4096)
    for what in "menu button held", "extra button":
        n = count()
        if what == "extra button":
            tap(227, "gpio-keys")
        else:
            for p in pid:
                os.kill(p, signal.SIGSTOP)
            before = c[104:112]
            c[104:112] = struct.pack("<d", 8)
            time.sleep(1.6)
            c[104:112] = before
            for p in pid:
                os.kill(p, signal.SIGCONT)
        time.sleep(1)
        d = mmap.mmap(os.open(POSE, os.O_RDONLY), 4096, prot=mmap.PROT_READ)[:512]
        q, p = struct.unpack_from("<4d", d, 8), struct.unpack_from("<3d", d, 72)
        yaw = abs(math.degrees(2 * math.atan2(q[2], q[0])))
        check(count() == n + 1 and min(yaw, 360 - yaw) < 1 and apart(p, (0, 1.6, 0)) < .01, f"{what}: recentered", f"{yaw:.1f} degrees, {[round(x, 3) for x in p]}, {count() - n} times")


def sleep():
    sound = sink()
    tap()
    t = until(asleep, 20)
    if not check(t is not None, "power button: asleep", f"after {t or 0:.1f} s"):
        return
    time.sleep(2)
    check(sh("cat /sys/class/backlight/*/brightness | sort -n | tail -1") == "0", "asleep: panel dark")
    time.sleep(14)
    check(asleep(), "lying still: stays asleep")
    with Feeder() as f:
        begin = time.monotonic()
        while awake() is False and (t := time.monotonic() - begin) < 8:   # lifted and turned by 50 degrees in a second
            r = min(1, t)
            f.write((mul(f.head[0], matrix((1, .3, 0), math.radians(50 * r))), [f.head[1][0], f.head[1][1] + .2 * r, f.head[1][2]], (0, 0, 0), (0, 0, 0), (0, 0, 0)))
            time.sleep(.005)
    check(awake(), "picked up: awake", f"after {time.monotonic() - begin:.1f} s")
    if not awake():
        sh("q3ssleep wake"); until(awake, 15)
    t = until(online, 40)
    check(t is not None, "Wi-Fi again", f"{t or 0:.0f} s after waking")
    check(sink() == sound, "sound as before", str(sink()[0]))
    time.sleep(12)
    state()
    for name, args in ("power button", ()), ("volume button", (115, "gpio-keys")):
        tap(); until(asleep, 20); time.sleep(4)
        tap(*args)
        t = until(awake, 15)
        check(t is not None and not asleep(), f"{name} wakes it", f"after {t or 0:.1f} s")
        if t is None:
            sh("q3ssleep wake"); until(awake, 15)
        time.sleep(4)
        check(awake(), "and it stays awake")


def wifi():
    for off, on in ("nmcli radio wifi off", "nmcli radio wifi on"), ("nmcli device disconnect wlan0", "nmcli device connect wlan0"):
        sh(off); time.sleep(4)
        gone = not online()
        begin = time.monotonic(); sh(on, 60)
        t = until(online, 60)
        check(gone and t is not None, f"Wi-Fi: {off[6:]}, then on", f"answers after {time.monotonic() - begin:.0f} s")


def bluetooth(times=60):
    """Off and on again as often as Steam does it, and a chip that does not answer any more: its power is cut under the driver."""
    on = lambda: "Powered: yes" in sh("timeout 5 bluetoothctl show")
    lost = lambda: sh("dmesg").count("tx timeout")
    before, good = lost(), 0
    for _ in range(times):
        sh("timeout 8 bluetoothctl power off"); sh("timeout 8 bluetoothctl power on")
        good += until(on, 5) is not None
    check(good == times and lost() == before, "Bluetooth off and on again", f"{good} of {times} times, {lost() - before} commands without an answer")
    sh('for r in /sys/class/rfkill/*; do [ "$(cat $r/name)" != bt_power ] || echo 1 > $r/soft; done')
    begin = time.monotonic()
    sh("timeout 8 bluetoothctl power off")
    gone = until(lambda: not on(), 30)
    t = until(on, 120, 2)
    check(gone is not None and t is not None, "Bluetooth's chip hangs: it is started again", f"on after {time.monotonic() - begin:.0f} s")
    check(online(), "Wi-Fi stays (the same chip)")


def settings():
    """The file the settings page writes: the choice arrives, SteamVR and Steam come back with it, the controllers stay the 3S's."""
    page, kept = "/run/user/1000/q2-set", "/var/lib/q3s/"
    rate, style = sh(f"cat {kept}vrhz") or "90", sh(f"cat {kept}uistyle 2>/dev/null")

    def choose(line, hz):
        with open(page + ".new", "w") as f:
            f.write(line + "\nrestart now\n")
        os.chown(page + ".new", 1000, 1000); os.rename(page + ".new", page)
        t = until(lambda: not os.path.exists(page) and sh("systemctl is-active q3s-settings.service") != "activating", 180, 2)
        if t is None and os.path.exists(page):
            os.unlink(page)
        log = "/var/log/q3s/vrlogs/vrserver-stdout.txt"
        until(lambda: int(sh(f"grep -c flips/10s {log}") or 0) > 1, 40)
        flips = [float(x) for x in re.findall(r"\((\d+\.\d)/s\)", sh(f"grep flips/10s {log} | tail -1"))]
        check(t is not None and flips and all(abs(x - hz) < .02 * hz for x in flips), f"settings page: {line}", f"{flips} pictures a second")
        check(sh("q3svr status") == "running" and sh("pgrep -x steam"), "SteamVR and Steam are back")

    for hz in (72, 120):
        choose(f"vrhz {hz}", hz)
    choose(f"vrhz {rate}\nuistyle steam", int(rate))
    model = sh(f"cat {kept}ctlmodel")
    check("plus" in model or os.path.exists(kept + "ctlstyle"), "still the 3S's controllers", model)
    if not style:
        sh(f"rm -f {kept}uistyle")
    elif style != "steam":
        choose(f"uistyle {style}", int(rate))


def restart():
    sh("q3svr stop", 60)
    t = until(lambda: sh("q3svr status") != "running", 40)
    check(t is not None, "SteamVR stops")
    time.sleep(40)
    begin = time.monotonic()
    sh("q3svr start", 60)

    def there():
        if sh("q3svr status") != "running":
            return False
        with SteamVR(1) as v:
            pass
        return any(l["d"][0] and l["d"][0]["ok"] for l in v.lines)
    t = until(there, 150, 3)
    check(t is not None, "SteamVR starts, with the head", f"{time.monotonic() - begin:.0f} s")
    time.sleep(25)
    state()


# ---- real movement

def record(seconds, name):
    m = [mmap.mmap(os.open(f, os.O_RDONLY), 4096, prot=mmap.PROT_READ) for f in (POSE, CTL)]
    end, last = time.monotonic() + seconds, None
    with open(name, "ab", 1 << 16) as out:
        while time.monotonic() < end:
            d = m[0][:512]
            n = struct.unpack_from("<I", d, 100)[0]
            if n != last and not d[0] & 1 and m[0][:4] == d[:4]:
                last = n
                out.write(d + m[1][:264])
            time.sleep(.004)


def track(data, what):
    """time, rotation, place, speed (world), turn rate (world) from the recorded file, once for each new pose of the head or a hand."""
    out, last = [], None
    for i in range(0, len(data) - 775, 776):
        d = data[i:i + 776]
        if what == HEAD:
            t, q, p, v = struct.unpack_from("<d", d, 104)[0], struct.unpack_from("<4d", d, 8), struct.unpack_from("<3d", d, 72), struct.unpack_from("<3d", d, 112)
            w, known = turned(rotation(q), struct.unpack_from("<3d", d, 48)), d[96:100] == b"META"
        else:
            at = 128 + 128 * what
            t, *x = struct.unpack_from("<14d", d, at + 8)
            q, p, v, w, known = x[:4], x[4:7], x[7:10], x[10:13], d[at:at + 4] == b"MCTL"
        if known and t != last:
            last = t
            out.append((t, rotation(q), list(p), list(v), list(w)))
    return out


def fits(pairs):
    """How well b follows a (1 = the same direction and shape) and by what factor, for pairs (a, b)."""
    aa, bb, ab = (sum(x * y for x, y in l) for l in ([(a, a) for a, _ in pairs], [(b, b) for _, b in pairs], pairs))
    return (ab / math.sqrt(aa * bb), ab / aa) if aa * bb > 0 else (0, 0)


def judge(data):
    for what, name in (HEAD, "head"), (LEFT, "left hand"), (RIGHT, "right hand"):
        r = track(data, what)
        if len(r) < 200:
            print("     ", name, "not tracked in this recording,", len(r), "poses")
            continue
        steps = [(a, b) for a, b in zip(r, r[1:]) if 0 < b[0] - a[0]]
        gaps = [b[0] - a[0] for a, b in steps]
        far = [max(x[2][i] for x in r) - min(x[2][i] for x in r) for i in range(3)]
        ahead = [[-x[1][i][2] for i in range(3)] for x in r]
        pitch = [math.degrees(math.asin(max(-1, min(1, a[1])))) for a in ahead]
        widest = max(degrees(r[0][1], x[1]) for x in r[::10])
        print(f"      {name}: {len(r)} poses in {r[-1][0] - r[0][0]:.0f} s; moved {far[0]:.2f} x {far[1]:.2f} x {far[2]:.2f} m, up/down {min(pitch):.0f} to {max(pitch):.0f} degrees, turned up to {widest:.0f} degrees")
        jumps = [(round(b[0] - r[0][0], 2), round(apart(b[2], [p + v * (b[0] - a[0]) for p, v in zip(a[2], a[3])]), 3)) for a, b in steps if b[0] - a[0] < .05]
        big = [j for j in jumps if j[1] > .05]
        check(len(big) <= len(steps) // 5000, f"{name}: no jumps over 5 cm", f"{len(big)}, largest {max([j[1] for j in jumps] or [0])} m {big[:3]}")
        check(sum(g > .1 for g in gaps) <= 1 + (r[-1][0] - r[0][0]) / 60, f"{name}: no gaps over 0.1 s", f"{sum(g > .1 for g in gaps)}, longest {max(gaps):.2f} s")
        pairs = [(r[i], r[i + 5]) for i in range(0, len(r) - 5, 5) if 0 < r[i + 5][0] - r[i][0] < .1]
        for k, axis in enumerate(("left/right", "up/down", "forward/back")):
            v = [((a[3][k] + b[3][k]) / 2, (b[2][k] - a[2][k]) / (b[0] - a[0])) for a, b in pairs]
            v = [x for x in v if abs(x[0]) < 5 and abs(x[1]) < 5]
            if sum(abs(x[1]) > .1 for x in v) < 30:
                print(f"      {name}, {axis}: hardly moved")
            else:
                c, g = fits(v); check(c > .9 and .8 < g < 1.25, f"{name}, {axis}: place follows speed", f"{c:.3f}, factor {g:.2f}")
        turns = []
        for a, b in pairs:
            m, dt = mul(b[1], back(a[1])), b[0] - a[0]
            turns.append(([(m[2][1] - m[1][2]) / 2 / dt, (m[0][2] - m[2][0]) / 2 / dt, (m[1][0] - m[0][1]) / 2 / dt], [(x + y) / 2 for x, y in zip(a[4], b[4])]))
        for k, axis in enumerate(("nodding", "turning", "tilting")):
            w = [(b[k], a[k]) for a, b in turns]
            if sum(abs(x[1]) > .3 for x in w) < 30:
                print(f"      {name}, {axis}: hardly turned")
            else:
                c, g = fits(w); check(c > .9 and .8 < g < 1.25, f"{name}, {axis}: rotation follows turn rate", f"{c:.3f}, factor {g:.2f}")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    todo = {"state": state, "path": movement, "buttons": buttons, "vibrate": vibrate, "center": center, "sleep": sleep, "wifi": wifi, "bluetooth": bluetooth, "settings": settings, "restart": restart}
    if what == "watch":
        watch_steamvr(float(sys.argv[2]), int(sys.argv[3]))
    elif what == "record":
        record(float(sys.argv[2]), sys.argv[3])
    elif what == "judge":
        judge(open(sys.argv[2], "rb").read())
    elif what in todo or what == "all":
        for name in todo if what == "all" else [what]:
            print(f"-- {name}", flush=True)
            todo[name]()
    else:
        sys.exit(__doc__)
    if what not in ("watch", "record"):
        print(f"{len(bad)} bad" + (": " + "; ".join(bad) if bad else ""))
    sys.exit(min(len(bad), 100))
