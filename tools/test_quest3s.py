#!/usr/bin/env python3
"""Quest 3S RAM test image: the packer writes a boot image that reads back right, and the driver loop in
quest3s/init-ramtest loads a list that is out of order and stops when a driver can't load. The port's names become 3S names.
usage: test_quest3s.py [modules.load modules.dep [vendor_boot.img boot_q3s_ramtest.img]]
With files of a firmware it also checks the real driver list and the ramdisk as the bootloader joins it."""
import gzip, io, math, os, re, socket, struct, subprocess, sys, tarfile, tempfile, threading, zlib

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(R, "quest3s"))
import pack_ramtest as p
import q3s_serve


INIT = open(os.path.join(R, "quest3s", "init-ramtest"), encoding="utf-8").read()


def unpack(d):
    """The archive at the start of d (gzip, or zstd in the --storage images), and what follows it."""
    if d[:4] == b"\x28\xb5\x2f\xfd":
        import zstandard
        z = zstandard.ZstdDecompressor().decompressobj()
    else:
        z = zlib.decompressobj(31)
    return z.decompress(d), z.unused_data


def archives(d):
    """Walk joined ramdisks as init/initramfs.c and lib/decompress_unlz4.c (5.10) do; returns the kinds it finds."""
    out, i = [], 0
    while i < len(d):
        if d[i] == 0:
            i += 1
        elif d[i:i + 4] == b"\x02\x21\x4c\x18":
            out.append("lz4"); i += 4
            while len(d) - i >= 4:
                n = struct.unpack_from("<I", d, i)[0]
                if n == 0:
                    break
                i += 4
                if n != 0x184C2102:
                    assert n <= 0x810000 and i + n <= len(d), f"LZ4 block of {n} bytes at {i}: the kernel stops here"
                    i += n
                    if i == len(d):
                        break
        elif d[i:i + 2] == b"\x1f\x8b" or d[i:i + 4] == b"\x28\xb5\x2f\xfd":
            x, rest = unpack(d[i:]); i = len(d) - len(rest)
            out.append("init" if b"\0init\0" in x[100:120] or x[110:115] == b"init\0" else "gzip")
        else:
            raise AssertionError(f"no archive at {i}")
    return out


def test_pack():
    kernel = b"\0" * 56 + b"ARMd" + os.urandom(5000)
    stock = bytearray(4096); stock[:8] = b"ANDROID!"
    struct.pack_into("<II", stock, 8, len(kernel), 777); struct.pack_into("<I", stock, 40, 4)
    first = gzip.compress(p.newc("bin/x", b"abc", 0o100755, 1) + p.newc("TRAILER!!!", b"", 0, 0), mtime=0)
    rd = first + gzip.compress(b"quest 2 tools")
    base = bytearray(4096); base[:8] = b"ANDROID!"
    struct.pack_into("<I", base, 8, 10); struct.pack_into("<I", base, 16, len(rd)); struct.pack_into("<I", base, 40, 2)
    img = p.pack(bytes(stock) + kernel.ljust(p.up(len(kernel)), b"\0"), bytes(base) + b"k".ljust(4096, b"\0") + rd, b"#!/bin/sh\n")
    ksz, rsz = struct.unpack_from("<II", img, 8)
    assert img[4096:4096 + ksz] == kernel
    r = img[4096 + p.up(ksz):][:rsz]
    lz4 = b"\x02\x21\x4c\x18" + struct.pack("<I", 8) + b"x" * 4 + b"\0" * 4   # ends in zeros that belong to the block
    assert archives(lz4 + r) == ["lz4", "gzip", "init"]
    try: archives(lz4 + r.lstrip(b"\0"))
    except AssertionError: pass
    else: raise AssertionError("gzip straight behind LZ4 has to fail, as on the headset")
    r = r.lstrip(b"\0")
    assert r.startswith(first) and b"quest 2 tools" not in gzip.decompress(r)
    ours = zlib.decompress(r[len(first):], 31)
    assert ours[:6] == b"070701" and b"init\0" in ours and b"#!/bin/sh\n" in ours and b"TRAILER!!!" in ours
    own = kernel[:60] + b"Linux version 5.10-x (me)" + b"\0" * 9000
    img = p.pack(bytes(stock) + kernel.ljust(p.up(len(kernel)), b"\0"), bytes(base) + b"k".ljust(4096, b"\0") + rd, b"i", own, [("lib/modules/a.ko", b"AAA", 0o100644)])
    ksz, rsz = struct.unpack_from("<II", img, 8)
    assert img[4096:4096 + ksz] == own and files(img) == {"init": b"i", "lib/modules/a.ko": b"AAA"}


def files(img):
    """The files of the image's last ramdisk archive."""
    ksz, rsz = struct.unpack_from("<II", img, 8)
    d = img[4096 + p.up(ksz):][:rsz].lstrip(b"\0")
    while d:
        x, d = unpack(d)
        d = d.lstrip(b"\0")
    return {n: data for n, data, _ in p.cpio(x)}


def test_built():
    with tempfile.TemporaryDirectory() as d:
        open(d + "/Image", "wb").write(b"Linux version 5.10-x (me)")
        for ver, good in ((b"5.10-x", True), (b"5.10-xy", False)):
            with tarfile.open(d + "/m.tar.gz", "w:gz") as t:
                data = b"\0vermagic=" + ver + b" SMP\0"; i = tarfile.TarInfo("lib/modules/5/k/a.ko"); i.size = len(data)
                t.addfile(i, io.BytesIO(data))
            try: assert p.built(d + "/Image", d + "/m.tar.gz")[1] == [("lib/modules/a.ko", data, 0o100644)] and good
            except AssertionError: assert not good
        with tarfile.open(d + "/x.tar.gz", "w:gz") as t:
            for n, kind, data, link in (("./opt", tarfile.DIRTYPE, b"", ""), ("./opt/x", tarfile.REGTYPE, b"hi", ""), ("./opt/y", tarfile.SYMTYPE, b"", "x")):
                i = tarfile.TarInfo(n); i.type, i.size, i.mode, i.linkname = kind, len(data), 0o755, link
                t.addfile(i, io.BytesIO(data))
        assert p.unpacked(d + "/x.tar.gz") == [("opt", b"", 0o40755), ("opt/x", b"hi", 0o100755), ("opt/y", b"x", 0o120777)]


def test_webhelper():
    """Steam's web helper keeps its name (gamescope looks for it) and starts through the port's script, also after an earlier image or an update."""
    init = p.rename(open(os.path.join(R, "image", "src", "init", "init"), "rb").read().replace(b"\r\n", b"\n"))
    part = init[init.index(b'WH="$SD/steamrtarm64/steamwebhelper"\n'):]; part = part[:part.index(b'  L "steamwebhelper wrapped"\nfi\n') + 32]
    for have in {"steamwebhelper": b"\x7fELF new"}, {"steamwebhelper": b"#!/bin/sh\nq2wrap299", "steamwebhelper.q2real": b"\x7fELF new"}, {"steamwebhelper": b"\x7fELF new", "steamwebhelper.q2real": b"\x7fELF old"}:
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "steamrtarm64"); os.mkdir(w)
            for name, data in (*have.items(), ("steamwebhelper.sh", b'#!/bin/bash\necho "steamwebhelper: x"\nexec taskset 0x7c $(pwd)/steamwebhelper "$@" &> log\n')):
                open(os.path.join(w, name), "wb").write(data)
            for again in range(2):
                r = subprocess.run(["sh", "-c", 'SD=.; UIDN=$(id -u); GIDN=$(id -g); L() { echo "$@"; }\n' + part.decode()], cwd=d, capture_output=True, text=True)
                assert r.stdout == "steamwebhelper wrapped\n" and not r.stderr, r
                got = {n: open(os.path.join(w, n), "rb").read() for n in os.listdir(w)}
                assert sorted(got) == ["steamwebhelper", "steamwebhelper-q3s", "steamwebhelper.sh"] and got["steamwebhelper"] == b"\x7fELF new", got.keys()
                assert got["steamwebhelper.sh"].endswith(b'$(pwd)/steamwebhelper-q3s "$@" &> log\n') and got["steamwebhelper-q3s"].endswith(b'exec "$(dirname "$0")/steamwebhelper" "$@" $A\n')


def test_apps():
    """The settings page and the menus come with the 3S's names, and the program that writes the Quest 2's boot_a does not."""
    with tarfile.open(fileobj=io.BytesIO(p.apps())) as t: a = {i.name: t.extractfile(i).read() for i in t if i.isfile()}
    assert {"q3sapps/panel.py", "q3sapps/settings.py", "q3sapps/q3s-settings.path"} <= set(a) and not any(b"boot_a" in d for d in a.values())
    assert b"/var/lib/q3s" in a["q3sapps/settings.py"] and b"/run/user/1000/q2-set" in a["q3sapps/q3s-settings.path"]
    s = a["q3sapps/settings.py"]; root = open(R + "/quest3s/steamos-root.sh", "rb").read()
    assert b"oculus_quest2" not in s and b"MODEL={'quest':'oculus_quest_plus_q3s_'" in s and b"ctlmodel=oculus_quest_plus_q3s_ " in root and b"'ctlstyle','quest')" in s, "the 3S's own controllers, always"
    assert b"'Quest 2'" not in a["q3sapps/questui.py"], "every name on a line"
    for n, d in a.items():
        if n.endswith(".path"): assert b"Wants=user-runtime-dir@1000.service\n[Path]" in d, n
        if n.endswith(".py"): compile(d, n, "exec")
    init = p.rename(open(R + "/image/src/init/init", "rb").read())
    keep = re.search(rb'case "\$\{l##\*/\}" in (\S+)\)', root)[1].split(b"|")   # what steamos-root.sh lets start; a wrong name would only be missing
    for u in keep: assert b"/etc/systemd/system/" + u in init or b"q3sapps/" + u in [n.encode() for n in a], u
    assert {b"q3s-vr.service", b"q3s-flatpak.service", b"q3s-leptonlog.service", b"q3s-settings.path", b"q3s-apk.path"} <= set(keep), keep
    for u in re.search(rb"for u in (q3s-panel[^;]*);", init)[1].split(): assert b"q3sapps/" + u in [n.encode() for n in a], u


def test_bluetooth():
    """quest3s/hardware.sh: a command the chip does not answer ends the attach program with an error, so that systemd starts both again."""
    s = open(R + "/quest3s/hardware.sh", encoding="utf-8").read().replace("\r\n", "\n")
    end = s[s.index("bt 0; sleep 1\n"):].replace("/usr/bin/q3sbtattach /dev/ttyHS0 8", "sh -c 'echo $$ > pid; exec sleep 25'")
    assert "exec sleep 25" in end and "pkill -KILL -x q3sbtattach" in end
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:   # somebody else ends it: it stays off
        r = subprocess.run(["sh", "-c", "bt() { :; }; pkill() { :; }; dmesg() { :; }; { sleep 2; kill $(cat pid); } &\n" + end], cwd=d, timeout=20)
        assert r.returncode == 0, r
    for line, ends in ("Bluetooth: hci0: command 0x1003 tx timeout", True), ("Bluetooth: hci0: QCA setup on UART is completed", False):
        fake = 'bt() { :; }; pkill() { kill -9 $(cat pid); }; dmesg() { sleep 1; echo "[ 9.1] %s"; sleep 1; echo "[ 9.2] more"; }\n' % line
        if not ends: fake = fake.replace("kill -9 $(cat pid)", "echo ended >> killed").replace("sleep 1; echo \"[ 9.2]", "sleep 60; echo \"[ 9.2]")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            r = subprocess.Popen(["sh", "-c", fake + end], cwd=d, stdout=subprocess.PIPE, text=True)
            try: out = r.communicate(timeout=12)[0]
            except subprocess.TimeoutExpired: out = None; r.kill()
            assert (r.returncode == 1 and "starting it again" in out) if ends else (out is None and not os.path.exists(d + "/killed")), (line, out, r.returncode)


def test_wear():
    """quest3s/wear.py: picking the headset up ends its sleep; a tap on the power button while it is worn, a nudge and a slow drift do not.
    A held menu button recenters once, and putting the headset on does, once after each start of the tracking."""
    import wear
    q = lambda d, tilt=0: (math.cos(math.radians(d / 2)) * math.cos(math.radians(tilt / 2)), math.cos(math.radians(d / 2)) * math.sin(math.radians(tilt / 2)),
                           math.sin(math.radians(d / 2)) * math.cos(math.radians(tilt / 2)), -math.sin(math.radians(d / 2)) * math.sin(math.radians(tilt / 2)))
    def run(degrees, awake=()):   # one number each half second; the half seconds in which it wakes
        w = wear.Wake()
        return [i for i, d in enumerate(degrees) if w.step(i not in awake, q(d))]
    desk = [0] * 30
    assert run(desk + [4, 9, 20, 40])[:1] == [32]
    assert run([0, 30, 60, 20] * 10) == [] and run([0, 30, 60, 20] * 10 + [0] * 30 + [40]) == [70], "worn, then put down, then picked up"
    assert run(desk + [8] * 30) == [] and run([i / 4 for i in range(400)]) == []
    assert run(desk + [40], awake=range(25, 28)) == [], "it was awake in between"

    def center(steps):   # (seconds, menu, tracking, degrees at second t, tilt); the tenths of a second in which it recenters
        c, n, count, out = wear.Center(), 0, 0, []
        for seconds, menu, tracking, turned, tilt in steps:
            for i in range(round(seconds * 10)):
                count = count + 90 if tracking else 0
                if c.step(menu, count, q(turned(i / 10), tilt)): out.append(n)
                n += 1
        return out
    lies, worn, swung = (lambda t: .004 * math.sin(9 * t)), (lambda t: 2 * math.sin(2 * t)), (lambda t: 90 * math.sin(6 * t))
    assert center([(60, 0, 1, lies, 0), (60, 0, 1, worn, 60), (3, 0, 1, swung, 0)]) == [], "on a desk, looking down, swung around"
    assert center([(60, 0, 1, lies, 0), (60, 0, 1, worn, 10)]) == [625] and center([(5, 0, 1, worn, 0), (5, 0, 0, worn, 0), (60, 0, 1, worn, 0)]) == [30, 130]
    assert center([(20, 0, 1, worn, 0), (1, 1, 1, worn, 0), (20, 0, 1, worn, 0), (5, 1, 1, worn, 0)]) == [30, 421], "held once, not at a tap"
    event = lambda *a: struct.pack("<qqHHi", 0, 0, *a)
    assert wear.presses(event(1, 115, 1) + event(0, 0, 0) + event(1, 227, 1)) and not wear.presses(event(1, 227, 0) + event(1, 115, 1)) and not wear.presses(b"")


def test_accept():
    """quest3s/accept.py: a right copy of the known movement passes, a swapped axis, a wrong sign and a jump do not."""
    import accept as a, contextlib
    base = (a.matrix((0, 1, 0), .7), [1., 1.5, -2.])
    for t in (.2, 4.1, 13.3, 22.9):   # speed and turn rate are those of the movement
        (r, x, v, w, local), (r2, x2, *_) = a.path(t, base), a.path(t + 1e-5, base)
        m = a.mul(r2, a.back(r))
        assert a.apart([(q - p) / 1e-5 for p, q in zip(x, x2)], v) < 1e-2 and a.apart([(m[2][1] - m[1][2]) / 2e-5, (m[0][2] - m[2][0]) / 2e-5, (m[1][0] - m[0][1]) / 2e-5], w) < 1e-2
        assert a.degrees(a.rotation(a.quaternion(r)), r) < 1e-3
    hold = (a.matrix((1, 0, 0), .6), [.01, -.03, .05])   # what the driver adds for a hand
    def out(t, twist=lambda r, x: (r, x)):
        r, x = twist(*a.path(t - .012, base)[:2])
        m = a.mul(r, hold[0]); q = [i + j for i, j in zip(x, a.turned(r, hold[1]))]
        return {"t": t + 100, "d": [{"m": [*m[0], q[0], *m[1], q[1], *m[2], q[2]], "ok": True}]}
    times = [i / 100 for i in range(int(a.EACH * len(a.MOVES) * 100))]
    late, worst, lost, n = a.compare([out(t) for t in times], base, 100, 0)
    assert late == .012 and lost == 0 and all(x < .01 and y < 1e-5 for x, y in worst.values())
    swapped = a.compare([out(t, lambda r, x: (r, [x[2] + 3, x[1], x[0] - 3])) for t in times], base, 100, 0)[1]
    assert swapped["left and right"][1] > .2 and swapped["forward and back"][1] > .2 and swapped["up and down"][1] < .03
    def recording(sign=1, jump=0):
        d = b""
        for i in range(4800):
            t = i / 200; r, x, v, w, local = a.path(t, base); x = [x[0] + (jump if i > 3000 else 0), *x[1:]]; v = [v[0] * sign, *v[1:]]; head = bytearray(776)
            struct.pack_into("<8d", head, 8, *a.quaternion(r), t, *local); struct.pack_into("<3d4sId3d", head, 72, *x, b"META", i, t + 5, *v)
            d += head
        a.bad.clear()
        with contextlib.redirect_stdout(io.StringIO()): a.judge(d)
        return list(a.bad)
    assert recording() == [] and recording(sign=-1) == ["head, left/right: place follows speed"] and recording(jump=.3) == ["head: no jumps over 5 cm"]
    a.bad.clear()


def test_names():
    """pack_ramtest.rename(): the port's init and tools get 3S names, and what compiled programs look for keeps its name."""
    for old, new in ((b"systemctl start q2-kmsd; q2steam & pgrep -f '[q]2vrd' /proc/cmdline q2_vrauto=0", b"systemctl start q3s-kmsd; q3ssteam & pgrep -f '[q]3svrd' /proc/cmdline q3s_vrauto=0"),
                     (b"$NR/var/lib/q2/x /usr/lib/q2 $NR/opt/q2gpu/bin/q2gputest $R/q2/props", b"$NR/var/lib/q3s/x /usr/lib/q3s $NR/opt/q2gpu/bin/q2gputest $R/q2/props"),
                     (b"Q2VR_LAYER /dev/shm/q2pose libq2vrdisplay.so $f.q2orig # q2: own", b"Q2VR_LAYER /dev/shm/q2pose libq2vrdisplay.so $f.q2orig # q2: own"),
                     (b"Description=Quest 2: x\n# on the Quest 2\nMeta Quest 2 Quest2-Speakers", b"Description=Quest 3S: x\n# on the Quest 2\nMeta Quest 2 Quest3S-Speakers")):
        assert p.rename(old) == new, p.rename(old)
    port = open(os.path.join(R, "image", "src", "init", "init"), "rb").read().replace(b"\r\n", b"\n")
    init = p.rename(port)
    assert b"oculus_quest2_controller_" in port and b"oculus_quest_plus_controller_" not in port, "the Quest 2 keeps its own controller model"
    assert p.rename(init) == init and b"\nexec switch_root" in init
    assert subprocess.run(["sh", "-n"], input=init, capture_output=True).stderr == b""
    lines = list(zip(port.split(b"\n"), init.split(b"\n"), strict=True))
    assert all(a == b for a, b in lines if len(a) > 4000), "a picture in base64 was changed"
    # no new name is one that was there before, or one of ours
    words = lambda t: set(re.findall(rb"(?<![\w.])q3s[\w-]*", t))
    assert {w for w in words(port) if b"q2" + w[3:] in port} <= {b"q3s", b"q3s-init"}
    here = os.path.join(R, "quest3s")
    ours = b"".join(open(os.path.join(here, f), "rb").read() for f in ("steamos-root.sh", "pack_ramtest.py"))
    ours = set(re.findall(rb'(?:> \$W/|/run/|"etc/|sink_name=)(q3s[\w-]+)(?![\w-]|\.service\.d)', ours))
    assert len(ours) >= 6 and not ours & words(init), ours & words(init)
    # no path in a compiled program is one that the scripts have under a new name, except in the folders with a link
    port = {n: d for n, d, _ in p.tools(open(os.path.join(R, "quest3", "base", "programs.cpio.gz"), "rb").read())}
    port |= {"usr/share/q3svr/" + n: open(os.path.join(R, "quest3", "prebuilt", n), "rb").read() for n in ("driver_q2hmd.so", "libq2vrdisplay.so")}
    text = init + b"".join(d for d in port.values() if b"\0" not in d)
    programs = [d for d in port.values() if d[:4] == b"\x7fELF"]
    for d in [open(os.path.join(R, "image", "prebuilt", "q2gpu.tar.gz"), "rb").read()] + [d for n, d in port.items() if n.endswith(".tar.gz")]:
        with tarfile.open(fileobj=io.BytesIO(d)) as t:
            programs += [t.extractfile(m).read() for m in t if m.isfile()]
    paths = {w for d in programs for w in re.findall(rb"/(?:dev|run|tmp|opt|usr|var|data)/[\w./-]*", d) if b"/q2" in w}
    lost = {w for w in paths if p.rename(w) != w and p.rename(w) in text and not re.match(rb"/var/(lib|log)/q2|/usr/share/q2vr/", w)}
    assert len(paths) > 40 and not lost, lost
    assert b"\0Touch Plus (Left)\0" in p.driver(port["usr/share/q3svr/driver_q2hmd.so"]) and b"oculus_quest2_controller_" not in text
    assert "usr/share/q3svr/q3sbtattach" in port and "init" not in port


def test_old_names():
    """quest3s/steamos-root.sh: of a disk's old files only those go that the port has written again under a new name."""
    root = open(os.path.join(R, "quest3s", "steamos-root.sh"), encoding="utf-8").read()
    step = root[root.index("find $NR/etc"):root.index("for n in neofetch")]
    with tempfile.TemporaryDirectory() as d:
        for f in ("etc/q3s-a.service", "etc/q2-a.service", "etc/x/90-q3s-b.conf", "etc/x/90-q2-b.conf", "etc/q2-mine.service", "usr/bin/q3ssteam", "usr/bin/q2steam", "usr/bin/q2mine", "usr/lib/q3s/q2msm.ko"):
            os.makedirs(os.path.dirname(f"{d}/{f}"), exist_ok=True); open(f"{d}/{f}", "w").close()
        subprocess.run(["sh", "-c", "NR=.\n" + step], cwd=d, check=True)
        left = {os.path.relpath(os.path.join(a, f), d).replace(os.sep, "/") for a, _, fs in os.walk(d) for f in fs}
        assert left == {"etc/q3s-a.service", "etc/x/90-q3s-b.conf", "etc/q2-mine.service", "usr/bin/q3ssteam", "usr/bin/q2mine", "usr/lib/q3s/q2msm.ko"}, left


def test_hot():
    """quest3s/disk-watch.sh: too hot is what Quest OS calls too hot, and a sensor without a value is not."""
    watch = open(os.path.join(R, "quest3s", "disk-watch.sh"), encoding="utf-8").read()
    fn = watch[watch.index("hot() {"):watch.index("n=0; old=")].replace("/sys/class/thermal", ".")
    for zones, want in ((("gpuss-0 90000", "surf-virt-usr 41000", "batt-virt-usr 35000"), "no"), (("surf-virt-usr 59999", "batt-virt-usr 65000"), "batt-virt-usr 65000"),
                        (("surf-virt-usr 60000",), "surf-virt-usr 60000"), (("soc-usr 115000",), "soc-usr 115000"), (("surf-virt-usr ",), "no"), ((), "no")):
        with tempfile.TemporaryDirectory() as d:
            for i, z in enumerate(zones):
                os.mkdir(os.path.join(d, f"thermal_zone{i}"))
                for f, v in zip(("type", "temp"), z.split(" ")):
                    open(os.path.join(d, f"thermal_zone{i}", f), "w", newline="\n").write(v + "\n")
            got = subprocess.run(["sh", "-c", fn + 'if hot; then echo "$name $temp"; else echo no; fi'], cwd=d, capture_output=True, text=True).stdout.strip()
        assert got == want, (zones, got)


def test_storage():
    """quest3s/storage.sh on a made-up headset: it writes to userdata and the active boot partition only, and notices when that fails."""
    text = open(os.path.join(R, "quest3s", "storage.sh"), encoding="utf-8").read()
    for old, new in (("/sys/class/block", "./sys"), ("/dev/$", "./dev/$"), ("/dev/nbd0", "./dev/nbd0"), ("/proc/", "./proc/"), ("/var/lib/q3s", "./var")):
        text = text.replace(old, new)
    fake = """uname() { echo 5.10-x; }
blockdev() { case $1 in --setro) echo 1;; *) echo 0;; esac > ./sys/${2##*/}/ro; }
dd() { case "$*" in *of=./dev/$BAD*) [ -z "$BAD" ] || { BAD=; echo junk | command dd conv=notrunc of=./dev/sde7; return; } ;; esac; command dd "$@"; }
"""
    disk, stock = os.urandom(3 << 20), b"ANDROID!stock".ljust(1 << 20, b"s")
    image = (b"ANDROID!" + b"Linux version 5.10-x (me) q3s_storage=run").ljust(8192, b"n")

    def go(*args, extra=(), bad="", size=80 << 21, file=image):
        with tempfile.TemporaryDirectory() as d:
            at = lambda *f: os.path.join(d, *f)
            for f in ("dev", "var", "proc/sys/vm"): os.makedirs(at(f))
            open(at("proc", "bootconfig"), "w", newline="\n").write('androidboot.slot_suffix = "_b"\n')
            for name, label, sectors, data in (("nbd0", "", len(disk) // 512, disk), ("sda", "", size, b""), ("sda9", "userdata", size, b"u" * (4 << 20)), ("sde7", "boot_b", 2048, stock),
                                               ("sde3", "boot_a", 2048, b"a"), ("sda2", "persist", 64, b"keys"), *extra):
                os.makedirs(at("sys", name)); open(at("dev", name), "wb").write(data)
                for f, v in (("uevent", "DEVTYPE=x\n" + f"PARTNAME={label}\n" * bool(label)), ("size", f"{sectors}\n"), ("ro", "0\n")):
                    open(at("sys", name, f), "w", newline="\n").write(v)
            open(at("new.img"), "wb").write(file)
            open(at("s.sh"), "w", newline="\n").write(fake + text)
            r = subprocess.run(["sh", "s.sh", *args], cwd=d, capture_output=True, text=True, env={**os.environ, "BAD": bad})
            read = lambda n: open(at("dev", n), "rb").read()
            assert (read("sda2"), read("sde3")) == (b"keys", b"a")
            free = {n for n in os.listdir(at("sys")) if n[:2] == "sd" and open(at("sys", n, "ro")).read() == "0\n"}
            return r.returncode, r.stdout, free, read("sda9"), read("sde7")

    assert go("lock")[0:3:2] == (0, {"sda9"}) and go("lock", "all")[0:3:2] == (0, set())
    twin = [("sdb1", "userdata", 80 << 21, b"")]
    for command in ("lock", "copy"):
        code, said, _, data, _ = go(command, extra=twin)
        assert code and "more than one" in said and data == b"u" * (4 << 20), said
    assert go("lock", size=1 << 21)[0] and go("copy", size=1 << 11)[0]
    code, said, _, data, boot = go("copy")
    assert code == 0 and data == disk + b"u" * (1 << 20) and boot == stock, said
    code, said, _, data, boot = go("boot", "new.img")
    assert code == 0 and boot == image + stock[8192:] and data == b"u" * (4 << 20), said
    for wrong in (b"x" * 8192, image[:-1], image + bytes(1 << 20), image.replace(b"5.10-x", b"5.10-y"), image.replace(b"=run", b"=cop")):
        code, said, _, _, boot = go("boot", "new.img", file=wrong)
        assert code and boot == stock, said
    code, said, _, _, boot = go("boot", "new.img", bad="sde7")
    assert code and "the old one is back" in said and boot == stock, said


def test_adb():
    """quest3s/adb.sh: adbd asks for no key, so it may only start when both firewalls close its port to everything but the cable."""
    with tempfile.TemporaryDirectory() as d:
        body = open(os.path.join(R, "quest3s", "adb.sh"), encoding="utf-8").read()
        fake = """iptables() { :; }
f() { n=$1; shift 3; op=$1; shift; echo "$op $*" >> $n
  case "$op $n $BAD" in "-C "*) [ -n "$HAVE" ];; "-I $BAD $BAD") return 1;; esac; }
"""
        body = body.replace("$t-legacy", "f $t")
        for have, bad, code, rules in (("", "", 0, 2), ("1", "", 0, 0), ("", "iptables", 1, 1), ("", "ip6tables", 1, 2)):
            for n in ("iptables", "ip6tables"):
                open(os.path.join(d, n), "w").close()
            r = subprocess.run(["sh", "-c", fake + body, "adb", "net"], cwd=d, env={**os.environ, "HAVE": have, "BAD": bad}, capture_output=True, text=True)
            got = [x for n in ("iptables", "ip6tables") for x in open(os.path.join(d, n)).read().split("\n") if x.startswith("-I")]
            assert (r.returncode, len(got)) == (code, rules), (have, bad, r, got)
            assert all(x == "-I INPUT -p tcp --dport 5555 ! -i usb0 -j DROP" for x in got), got
    root = open(os.path.join(R, "quest3s", "steamos-root.sh"), encoding="utf-8").read()
    unit = root[root.index("adb over the network"):]
    assert unit.index("ExecStartPre=/opt/q3s/adb net") < unit.index("ExecStart=/usr"), "adbd would start without the rule"


def test_again():
    """quest3s/island-inner.sh: a controller that the tracker has not taken is announced again every 8 s, one that it has is not."""
    inner = open(os.path.join(R, "quest3s", "island-inner.sh"), encoding="utf-8").read()
    fn = inner[inner.index("again() {"):inner.index("buzz() {")]
    with tempfile.TemporaryDirectory() as d:
        os.mkdir(os.path.join(d, "q2"))
        open(os.path.join(d, "tracking.log"), "w", newline="\n").write("I x: Registering primary controller aa11 in RIGHT slot\n")
        run = fn + """R=.; O=.; taken=; announced=0; tries=0; log() { :; }; told='0 aa11:s:f:h
1 bb22:s:f:h'
SECONDS=5; again; [ -e q2/ctl-again ] && echo early
SECONDS=9; again; cat q2/ctl-again; SECONDS=18; again; cat q2/ctl-again
echo 'Registering primary controller bb22 in LEFT slot' >> tracking.log; SECONDS=27; again; cat q2/ctl-again; [ "$taken" = "$told" ] && echo all"""
        got = subprocess.run(["sh", "-c", run], cwd=d, capture_output=True, text=True).stdout.split("\n")
    assert got == ["1 1", "2 1", "2 1", "all", ""], got


def test_lens_distance():
    """The slider's sensor to mm: Meta's straight line, with this kind of numbers (made up, like a real headset's)."""
    init = open(os.path.join(R, "image", "src", "init", "init"), encoding="utf-8").read()
    ns = {}
    exec(init[init.index("def lens_distance("):init.index("def slider():")], ns)
    points = [(-5500, 58.0), (100, 63.0), (5700, 0.068)]   # mm and m both occur
    for raw, mm in ((-5500, 58), (100, 63), (2900, 65.5), (5700, 68), (20000, 70), (-20000, 56)):
        assert abs(ns["lens_distance"](raw, points) - mm) < 1e-6, raw


def test_controller_packets():
    """image/src/island/q2ctlinput.py: buttons from a Quest 3S packet (header, chunks from byte 20) and a Quest 2 one (from byte 24)."""
    text = open(os.path.join(R, "image", "src", "island", "q2ctlinput.py"), encoding="utf-8").read()
    ns = {"struct": struct, "log": lambda m: None, "cm": bytearray(4096), "seq": [0]}
    exec(text[text.index("BTN = ["):text.index("try:\n    st = os.open")], ns)
    def chunk(kind, data):
        return struct.pack("<H", kind & 31 | (kind & 32) << 6 | len(data) << 5 | 0x8000) + data
    chunks = chunk(0, b"\x50") + chunk(33, b"\xff") + chunk(2, struct.pack("<2h", 32767, -32768)) + chunk(4, b"\x02")
    q3 = struct.pack("<QIII", 7, 0x9A011701, 3, 0) + chunks
    q2 = struct.pack("<QIII4x", 8, 0x00000000, 0, 0) + chunk(4, b"\x01")
    stream = b"".join(b"\x02\x0c\x00\x01" + bytes(8) + bytes((t, 9, len(d))) + d for t, d in ((0x50, b"x" * 36), (0x8F, q3)))
    got, rest = ns["split"](stream + stream[:20])
    assert [t for t, _ in got] == [0x50, 0x8F] and rest == stream[:20]
    assert ns["split"](b"\x8f\x01" + bytes((len(q2),)) + q2) == ([(0x8F, q2)], b"")
    ns["packet"](got[1][1]); ns["packet"](q2)
    right, left = ns["CTLS"][7], ns["CTLS"][8]
    assert (right.name, right.batt, right.sx, right.sy, right.btn, right.touch) == ("right", 80, 1, -1, 2, 0)
    assert (left.name, left.btn) == ("left", 1)
    # A standalone release has no other chunks to bring it up to 24 bytes.
    release = q3[:20] + chunk(4, b"\0")
    ns["packet"](release[:-1])
    assert right.btn == 2
    ns["packet"](release)
    assert right.btn == 0 and struct.unpack_from("<d", ns["cm"], 136 + 96)[0] == 0
    ns["packet"](q3[:20] + chunk(4, b"\x01"))
    assert right.btn == 1
    ns["packet"](q2[:20] + chunk(4, b"\0"))
    assert left.btn == 1
    # Quest 3 family observed on eureka. A sixth type bit is not a length bit.
    prefix = struct.pack("<QIII", 7, 0x10010000, 0, 0)
    ns["packet"](prefix + chunk(33, b"\xff") + chunk(2, bytes(4)) + chunk(4, b"\x03"))
    assert (right.sx, right.sy, right.btn) == (0, 0, 3)
    ns["packet"](prefix + chunk(4, b"\0"))
    assert right.btn == 0


def test_check():
    """quest3s/check.py with a made-up person: one who does as told, one who is not there, one with X and Y mixed up.
    The buttons go through q2ctlinput.py's own writer, the positions are laid out as metapose.c does."""
    import check, time
    text = open(os.path.join(R, "image", "src", "island", "q2ctlinput.py"), encoding="utf-8").read()
    ns = {"struct": struct, "log": lambda m: None, "cm": bytearray(4096), "seq": [0]}
    exec(text[text.index("BTN = ["):text.index("try:\n    st = os.open")], ns)
    assert check.presses(struct.pack("<qqHHi", 1, 2, 1, 115, 1) + struct.pack("<qqHHi", 1, 2, 1, 114, 0) + bytes(24)) == {115}
    assert check.nodes('N: Name="gpio-keys"\nP: Phys=\nH: Handlers=kbd event2 \nB: EV=3\n\nN: Name="mouse"\nH: Handlers=event7\n') == ["event2"]

    def go(kind, *only):
        now, told, notes, turn = [0.0], [""], [], [0]
        ctl = [ns["Ctl"](hand, hand, 0) for hand in (0, 1)]
        class Person(check.Headset):
            def __init__(self): self.down = set(); self.at = 0.0
            def keys(self): got, self.down = self.down, set(); return got
            def lens(self): return self.at
            def shake(self, hand): self.shook = hand
        person = Person()
        def sleep(seconds):   # what the person does between two looks
            now[0] += seconds; turn[0] += 1
            words, step = told[0], turn[0]
            if kind == "away":
                return
            person.down = {114} if kind == "blurred" and "= no" in words else {115} if "VOLUME UP" in words else {114} if "VOLUME DOWN" in words else {116} if "POWER" in words else {172} if "extra" in words else set()
            person.at = min(1, person.at + 0.05) if "lenses" in words else 0
            for hand, c in enumerate(ctl):
                mine = check.HANDS[hand].upper() + " controller" in words
                c.btn = c.trig = c.grip = c.sx = c.sy = 0
                for i, name in enumerate(check.BUTTONS[hand]):
                    if mine and words.endswith("press " + name) and step % 4 > 1:
                        c.btn = 1 << (i ^ 1 if kind == "mixed" and hand == 0 and i < 2 else i)
                if mine and step % 4 > 1:
                    c.trig, c.grip = "TRIGGER" in words or "shakes" in words and person.shook == hand, "GRIP" in words
                    if "stick round" in words:
                        c.sx, c.sy = ((1, 0), (0, 1), (-1, 0), (0, -1))[step // 4 % 4]
                c.publish()
            pose = bytearray(512)
            t = time.monotonic(); x = 0.01 * (step % 200) if "30 cm" in words else 0
            struct.pack_into("<4d", pose, 8, 1, 0, 0, 0); struct.pack_into("<3d", pose, 72, x, 1.6, 0); pose[96:100] = b"META"; struct.pack_into("<d", pose, 104, t)
            for hand in (0, 1):
                struct.pack_into("<4s4x8d", pose, 256 + hand * 128, b"MCTL", t, 1, 0, 0, 0, x, 1, 0)
            open(check.POSE, "wb").write(pose); open(check.CTL, "wb").write(ns["cm"])
        good, count = check.run(person, lambda words: told.__setitem__(0, words), notes.append, only, sleep, lambda: now[0])
        return good, count, notes

    with tempfile.TemporaryDirectory() as d:
        check.CTL, check.POSE = os.path.join(d, "ctl"), os.path.join(d, "pose")
        good, count, notes = go("away")
        assert (good, count) == (0, 30) and sum(n.endswith("not tried") for n in notes) == 19, notes
        good, count, notes = go("there")
        assert (good, count) == (30, 30), notes
        assert "extra button: yes, key 172" in notes and any(re.fullmatch(r"left position: yes, 2\d cm, turned 0 degrees", n) for n in notes), notes
        assert go("there", "left controller", "left position")[:2] == (2, 2)
        good, _, notes = go("mixed")
        assert go("blurred", "sharp", "single", "straight")[:2] == (0, 3)
        assert good == 28 and "left X: NO, came instead: Y" in notes, notes


def test_gpu_compare():
    """tools/q3s_gpucompare.py: rounding is no difference, a wrong pixel is."""
    from q3s_gpucompare import compare
    a = bytes(400)
    assert compare(a, bytes([1]) * 400) == (0, 1) and compare(a, bytes([0, 0, 9, 0]) + bytes(396))[0] == .01


def test_slowest():
    """The warp program's own numbers for gamescope's pictures: 100 gaps of 10 ms and one of 50."""
    init = open(os.path.join(R, "image", "src", "init", "init"), encoding="utf-8").read()
    ns = {}
    exec(init[init.index("def slowest("):init.index("def direct():")], ns)
    rate, wait = ns["slowest"]([i / 100 for i in range(101)] + [1.05])
    assert abs(rate - 20) < 1e-6 and abs(wait - 50) < 1e-6


def test_mcu_block():
    """The packets that change a chip's firmware: the kernel patch and the preload library of Meta's programs refuse the same ones."""
    def refused(path, name, end):
        text = open(os.path.join(R, path), encoding="utf-8").read()
        body = re.sub(r"/\*.*?\*/|//[^\n]*", "", text[text.index(name):], flags=re.S)
        body = re.sub(r"\n\+", "\n", body)
        return re.findall(r"0x[0-9a-f]{2}\b|n (?:<|>) \d+|p\[\d+\] .= 0x..", body[:body.index(end)])
    kernel = refused("patches/q3s-no-mcu-flashing.patch", "static bool syncboss_packet_refused", "if (n < 3 ||")
    library = refused("image/src/island/shim.c", "int mcu_change(", "return 0;")
    assert len(kernel) > 25 and kernel == library, (kernel, library)


def test_log():
    """tools/q3s_serve.py: a record of /dev/kmsg becomes a line of dmesg, its extra fields are left out."""
    assert q3s_serve.log_line(b"6,1234,5678901,-;usb0: up; ready") == b"[    5.678901] usb0: up; ready\n"
    assert q3s_serve.log_line(b" SUBSYSTEM=net") == q3s_serve.log_line(b"") == b""


def test_remote():
    """quest3s/remote.py + tools/q3s_remote.py: the PC gets every picture whole and in order, and at most 62 a second are made."""
    sys.path.insert(0, os.path.join(R, "quest3s"))
    import remote, q3s_remote
    here, there = socket.socketpair()
    want = [b"a" * 100000, b"b", b"c" * 300]
    threading.Thread(target=lambda: here.sendall(b"".join(struct.pack(">I", len(p)) + p for p in want)), daemon=True).start()
    got = q3s_remote.pictures(there)
    assert [bytes(next(got)) for _ in want] == want
    asked = b"f\n" * (q3s_remote.AHEAD + len(want) - 1)
    here.settimeout(5)
    assert here.makefile("rb").read(len(asked)) == asked, "one more is asked for with every picture that came"
    last, late = 0, 0
    for n in range(620):   # the desktop is ready 3 ms late every other time: the pace holds
        last = remote.due(last, 100 + n / 62 + late); late = 0.003 - late
    assert abs(last - 100 - 619 / 62) < 0.02 and remote.due(5, 100) == 100 - remote.SHORTEST, "no rush after a break"
    assert q3s_remote.rate([0, 1, 3]) == (2 / 3, 2) and remote.summary([0, 1, 3]) == (2 / 3, 0.5, 2000) and remote.summary([1]) == (0, 0, 0)


def test_disk():
    """tools/q3s_serve.py: what the headset writes is read back, also after a restart, and the image stays as it was."""
    B = q3s_serve.BLOCK
    image = b"".join(bytes([n]) * B for n in range(8))
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "rootfs.img")
        open(path, "wb").write(image)

        def session(*requests):
            disk = q3s_serve.Disk(path)
            here, there = socket.socketpair()
            t = threading.Thread(target=lambda: [None for _ in iter(lambda: q3s_serve.answer(disk, there), False)])
            t.start()
            out = []
            for i, (kind, offset, data) in enumerate(requests):
                n = data if isinstance(data, int) else len(data)
                here.sendall(q3s_serve.REQUEST.pack(0x25609513, kind, i, offset, n) + (b"" if isinstance(data, int) else data))
                magic, error, handle = q3s_serve.REPLY.unpack(q3s_serve.receive(here, q3s_serve.REPLY.size))
                assert (magic, handle) == (0x67446698, i)
                out.append(error or bytes(q3s_serve.receive(here, n) if kind == q3s_serve.READ else b""))
            here.close(); t.join(); disk.changes.close(); disk.image.close()
            return out

        R_, W_, F_ = q3s_serve.READ, q3s_serve.WRITE, q3s_serve.FLUSH
        new = b"a" * B + b"b" * B
        want = image[:2 * B] + new + image[4 * B:]
        assert session((R_, 0, 8 * B), (W_, 2 * B, new), (R_, 0, 8 * B), (F_, 0, 0)) == [image, b"", want, b""]
        want = want[:3 * B] + b"c" * B + want[4 * B:]
        assert session((W_, 3 * B, b"c" * B), (R_, 0, 8 * B), (R_, 7 * B, 2 * B), (R_, 1, B)) == [b"", want, 5, 5], "past the end"
        open(path + ".changes", "ab").write(b"cut off")
        assert session((W_, 0, b"d" * B), (R_, 0, 8 * B)) == [b"", b"d" * B + want[B:]]
        assert os.path.getsize(path + ".changes") == 3 * (8 + B), "one record for each changed block"
        assert open(path, "rb").read() == image


def load(order, deps):
    """Run the loop with a fake insmod that refuses a driver until everything it needs is loaded."""
    loop = INIT[INIT.index("cd /lib/modules;"):INIT.index('cd /; L "')].replace("cd /lib/modules;", "").replace("/proc/cmdline", "cmdline")
    with tempfile.TemporaryDirectory() as d:
        open(d + "/modules.load.recovery", "w", newline="\n").write("\n".join(order) + "\n")
        open(d + "/deps", "w", newline="\n").write("".join(f"{m}:{' '.join(x)}\n" for m, x in deps.items()))
        open(d + "/cmdline", "w", newline="\n").write("quiet msm_drm.dsi_display0=meta,panel_x: qcom_dload_mode.download_mode=1\n")
        fake = 'insmod() { [ -z "$2" ] || echo "$*" >> opts; for x in $(sed -n "s/^$1://p" deps); do case " $ok " in *" $x "*) ;; *) return 1;; esac; done; ok="$ok $1"; }\nok=""\n'
        r = subprocess.run(["sh", "-c", fake + loop + 'echo "$ok"; echo "$left"'], cwd=d, capture_output=True, text=True, timeout=100)
        assert r.returncode == 0, r.stderr
        ok, left = r.stdout.split("\n")[:2]
        opts = set(open(d + "/opts").read().split("\n")) - {""} if os.path.exists(d + "/opts") else set()
        assert opts == ({"msm_drm.ko dsi_display0=meta,panel_x:"} if "msm_drm.ko" in order else set()), opts
        return ok.split(), left.split()


def test_loop():
    ok, left = load(["c.ko", "b.ko", "x.ko", "a.ko"], {"a.ko": [], "b.ko": ["a.ko"], "c.ko": ["b.ko"], "x.ko": ["gone.ko"]})
    assert ok == ["a.ko", "b.ko", "c.ko"] and left == ["x.ko"], (ok, left)
    assert load(["a.ko", "msm_drm.ko", "qcom-dload-mode.ko"], {"a.ko": []})[1] == []   # only the display driver gets its option


def test_island():
    """The tracking test stops for firmware images on the disk and for messages about updates, and for nothing else."""
    s = open(os.path.join(R, "quest3s", "island-inner.sh"), encoding="utf-8").read()
    names, said, kernel = (re.compile(re.search(x, s, re.M)[1], re.I) for x in (r"/opt/q3s/firmware \| grep -iE '(.*?)'", "^FWPAT='(.*)'", "^KPAT='(.*)'"))
    for n in ("syncboss.bin", "syncboss-app.bin", "syncboss-unwind.bin", "ruby_archive.bin", "coulee_archive.tar", "unwind-elk-app.bin", "ovrfwupdate64.mbn"):
        assert names.search("/opt/q3s/firmware/" + n), n
    for n in ("odm/lib64/libsyncboss.so", "odm/etc/input_tracking/runtime/panther/ruby/release/model.ptl"):
        assert not names.search("/opt/q3s/meta/" + n), n
    for t in ("Q2ISLAND-BLOCKED-FW: refused syncboss packet 03 c3", "Update firmware for 0011 size: 5", "Controller 1 SPL version mismatch."):
        assert said.search(t), t
    for t in ("IPE UpdateFirmwareData failed.", "ABI version mismatch detected", "vendor.syncbosshal.fw_update_complete=true"):
        assert not said.search(t), t
    assert kernel.search("meta_swd spi0.0:swd@0: x") and not kernel.search("CAM swdog bark")


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
if len(sys.argv) > 2:
    order = open(sys.argv[1]).read().split()
    deps = {l.split(":")[0].split("/")[-1]: [x.split("/")[-1] for x in l.split(":")[1].split()] for l in open(sys.argv[2]) if ":" in l}
    ok, left = load(order, {m: deps[m] for m in order})
    print(f"firmware list: {len(ok)} of {len(order)} load, left: {left}")
    assert not left
if len(sys.argv) > 4:
    v, b = open(sys.argv[3], "rb").read(), open(sys.argv[4], "rb").read()
    ksz, rsz = struct.unpack_from("<II", b, 8)
    joined = v[4096:4096 + struct.unpack_from("<I", v, 24)[0]] + b[4096 + p.up(ksz):][:rsz]
    print("joined ramdisk:", archives(joined)); assert archives(joined)[-1] == "init"
    ko = {n.split("/")[-1] for n in files(b) if n.endswith(".ko")}
    print("kernel", re.search(rb"Linux version (\d\S+)", b[4096:4096 + ksz]).group(1).decode(), "with", f"{len(ko)} own drivers" if ko else "the stock drivers")
    assert not ko or not set(order) - ko, set(order) - ko
    if "init.q3s" in (f := files(b)):   # nothing of the port from the old base image where the repository has a newer one
        old = [n for n, r in p.CURRENT.items() if f[n] != (p.driver if "driver" in n else bytes)(open(f"{R}/image/prebuilt/{r}", "rb").read())]
        assert not old, f"not the repository's: {old}"
print("quest3s: ok")
