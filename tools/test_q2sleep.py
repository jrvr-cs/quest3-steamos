#!/usr/bin/env python3
"""Checks q2sleep's standby on a PC with a made-up /proc and /sys: what it stops, what wakes it, and that everything is put
back however it ends; that src/init/init carries the same text and switches sleep on once.
With --linux (as root on Linux, CI only): stops and wakes real processes started the way the port starts Steam."""
import json, math, os, shutil, signal, struct, subprocess, sys, tempfile, time, types
from pathlib import Path
R = Path(__file__).resolve().parent.parent
if os.name == 'nt':
    f = types.ModuleType('fcntl'); f.LOCK_EX, f.LOCK_NB, f.LOCK_UN = 2, 4, 8; f.flock = f.ioctl = lambda *a, **k: 0
    p = types.ModuleType('pwd'); p.getpwnam = lambda n: types.SimpleNamespace(pw_uid=1000, pw_dir='/home/steamos')
    sys.modules['fcntl'], sys.modules['pwd'] = f, p
src = (R / 'image/src/prof/q2sleep').read_text(encoding='utf-8')
q = types.ModuleType('q2sleep'); exec(compile(src, 'q2sleep', 'exec'), q.__dict__)
STOP, CONT = q.SIGSTOP, q.SIGCONT


def linux():
    q.pwd.getpwnam = lambda n, real=q.pwd.getpwnam: real('nobody')
    uid = q.pwd.getpwnam('x').pw_uid
    assert os.getuid() == 0 and not subprocess.run(['pgrep', '-u', str(uid)], capture_output=True).stdout, 'needs root and an idle "nobody"'
    q.FIRST_SUBUID = 1 << 40
    run = tempfile.mkdtemp(); out = run + '/ticks'; open(out, 'w').close(); os.chmod(run, 0o755); os.chmod(out, 0o666)
    # in a session of its own, like q2-desktop.service: no terminal
    p = subprocess.Popen(['runuser', '-u', 'nobody', '--', 'sh', '-c', '(while :; do echo x >> %s; sleep 0.05; done) & sleep 500' % out], start_new_session=True)
    try:
        time.sleep(1)
        s = q.SleepSession(); s.run_dir = run; s.undo_path = run + '/restore.json'; s.log_path = run + '/log'
        s.freeze_apps(); time.sleep(.5); a = os.path.getsize(out)
        state = lambda pid: s.proc_info(pid)[1]
        assert len(s.undo['pids']) >= 3 and s.undo['wrappers'][0][0] == p.pid, s.undo
        # the loop's "sleep 0.05" may have ended by itself between being listed and being stopped: gone, or a zombie
        st = [(s.proc_info(pid) or (0, 'gone'))[1] for pid, _ in s.undo['pids']]
        assert st.count('T') >= 3 and set(st) <= {'T', 'Z', 'gone'}, st
        assert state(p.pid) == 'T', 'runuser is expected to stop with its child'
        time.sleep(.5); assert os.path.getsize(out) == a, 'still running'
        s2 = q.SleepSession(); s2.run_dir = run; s2.undo_path = s.undo_path; s2.log_path = s.log_path; s2.state_path = run + '/state'
        assert s2.recover()   # a new process, knowing only restore.json
        time.sleep(.5); assert os.path.getsize(out) > a and state(p.pid) != 'T', 'not running again'
        assert not os.path.exists(s.undo_path)
    finally:
        subprocess.run(['pkill', '-KILL', '-u', str(uid)]); p.kill(); p.wait(); shutil.rmtree(run)
    print('ok: real processes stopped and running again, runuser too')


if '--linux' in sys.argv: linux(); sys.exit()

GPU = {'idle_timer': '10000', 'force_clk_on': '1', 'force_bus_on': '1', 'force_rail_on': '1'}
KEY = lambda code, val=1: q.EV.pack(0, 0, 1, code, val)
PROX = lambda evt, extra=b'': struct.pack('<BBB', 1, 11 + len(extra), 1) + extra + struct.pack('<II', 2, evt)


class Fake(q.SleepSession):
    """script: {second: what happens}: bytes = button input, ('prox', bytes), a function, or an exception class."""
    def __init__(s, root, script=(), planes=True, flags=None, island=True):
        s.t, s.script, s.planes, s.ran, s.kms, s.muted = 0.0, dict(script), planes, [], [], False
        s.active, s.queue = island, {}
        super().__init__(root=str(root), run_cmd=s.run, sleep_fn=s.nap, mono_fn=lambda: s.t, select_fn=s.sel, kill_fn=s.kill)
        s.dir = Path(root)
        for k, v in (flags or {}).items(): s.put('/var/lib/q2/' + k, v)
    def put(s, path, v):
        f = Path(str(s.dir) + path); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(str(v), newline='\n')
    def get(s, path): return Path(str(s.dir) + path).read_text().strip()
    def proc(s, pid, comm, uid=1000, state='S', ppid=1, tty=0, cg='q2-desktop.service'):
        s.put('/proc/%d/stat' % pid, '%d (%s) %s %d 1 1 %d ' % (pid, comm, state, ppid, tty) + '0 ' * 14 + '%d 0' % (pid * 10))
        s.put('/proc/%d/status' % pid, 'Name:\tx\nUid:\t%d\t%d\n' % (uid, uid)); s.put('/proc/%d/cgroup' % pid, '0::/system.slice/' + cg)
    def kill(s, pid, sig):
        f = Path(str(s.dir) + '/proc/%d/stat' % pid); a, b = f.read_text().rsplit(') ', 1)
        f.write_text(a + ') ' + ('T' if sig == STOP else 'S') + b[1:])
        if sig == STOP and pid == 101: s.kill(100, STOP)     # runuser, as util-linux does it
    def stopped(s): return sorted(int(d.name) for d in (s.dir / 'proc').iterdir() if ') T ' in (d / 'stat').read_text())
    def run(s, args, timeout=15, env=None):
        s.ran.append(' '.join(args))
        if 'get-sink-mute' in args: return 0, 'Mute: %s\n' % ('yes' if s.muted else 'no'), ''
        if 'set-sink-mute' in args: s.muted = args[-1] == '1'
        if 'is-active' in args: return (0 if s.active else 3), '', ''
        if args[:3] == ['systemctl', 'stop', 'q2-island.service']: s.active = False
        return 0, '', ''
    def kms_ctl(s, cmd, timeout=0, tries=0): s.kms.append((cmd, len(s.stopped()))); return (s.planes, 'OK' if s.planes else 'ERR no planes')
    def log(s, m, to_kmsg=False): s.logs = getattr(s, 'logs', []) + [m]
    def open_input_fds(s): return {900: 'power'}
    def open_prox(s): return 901 if s.active else None
    def drain_fds(s, fds): pass
    def close_fds(s, fds): fds.clear()
    def nap(s, x): s.t += x
    def sel(s, fds, w, x, timeout):
        s.t = max(s.t, min([s.t + timeout] + list(s.script)))
        for at in sorted(s.script):
            if at > s.t: break
            e = s.script.pop(at)
            if isinstance(e, bytes): s.queue.setdefault(900, []).append(e)
            elif isinstance(e, tuple): s.queue.setdefault(901, []).append(e[1])
            elif isinstance(e, type): raise e('test')
            else: e(s)
        assert s.t < 200000, 'never woke up'
        return [f for f in fds if s.queue.get(f)], [], []


def os_read(fd, n, real=os.read):
    if fd not in (900, 901): return real(fd, n)
    l = cur.queue.get(fd)
    if not l: raise BlockingIOError
    return l.pop(0)
q.os = types.ModuleType('os'); q.os.__dict__.update(os.__dict__); q.os.read = os_read
q.os.close = lambda fd: None if fd in (900, 901) else os.close(fd)
tmp = Path(tempfile.mkdtemp()); n = 0
APPS = [101, 102, 103, 104]


def world(**kw):
    global cur, n
    n += 1; d = tmp / str(n); s = cur = Fake(d, **kw)
    for k, v in GPU.items(): s.put('/sys/class/kgsl/kgsl-3d0/' + k, v)
    s.put('/sys/class/backlight/panel0/brightness', 200)
    for name, gov in (('soc:qcom,cpu-llcc-ddr-bw', 'performance'), ('soc:l3', 'schedutil'), ('3d00000.qcom,kgsl-3d0', 'performance')):
        s.put('/sys/class/devfreq/%s/governor' % name, gov) if os.name != 'nt' or ':' not in name else None
    s.put('/sys/class/devfreq/llcc-bw/governor', 'performance'); s.put('/sys/class/devfreq/llcc-bw/available_governors', 'powersave performance')
    s.put('/sys/class/devfreq/kgsl-busmon/governor', 'performance'); s.put('/sys/class/devfreq/kgsl-busmon/available_governors', 'powersave performance')
    c = '/sys/devices/system/cpu/cpufreq/policy0/scaling_'; s.put(c + 'governor', 'performance'); s.put(c + 'available_governors', 'powersave performance schedutil')
    s.put('/usr/bin/pactl', ''); s.put('/run/q2island.done', ''); s.put('/sys/class/power_supply/battery/capacity', 80); s.put('/sys/class/power_supply/battery/status', 'Discharging')
    s.proc(1, 'systemd', 0); s.proc(os.getpid(), 'q2sleep', 0); s.proc(100, 'runuser', 0)
    s.proc(101, 'steam', ppid=100); s.proc(102, 'vrserver', ppid=101); s.proc(103, 'a) b (c', ppid=102); s.proc(104, 'game', 110123)
    s.proc(200, 'pipewire'); s.proc(201, 'dbus-daemon'); s.proc(202, 'bash', tty=(136 << 8) | 1); s.proc(203, 'trackingservice', cg='q2-island.service')
    s.proc(204, 'q2kmsd', 0); s.proc(205, 'stopped', state='T'); s.proc(206, 'sensors', 1013, cg='q2-island.service')
    return s


def check_awake(s, island=True):
    assert s.stopped() == [205], 'still stopped: %s' % s.stopped()   # 205 was before, and is none of our business
    assert s.get('/sys/class/backlight/panel0/brightness') == '200' and not s.muted
    assert {k: s.get('/sys/class/kgsl/kgsl-3d0/' + k) for k in GPU} == GPU
    assert s.get('/sys/class/devfreq/llcc-bw/governor') == s.get('/sys/class/devfreq/kgsl-busmon/governor') == 'performance'
    if s.kms: assert s.kms[-1] == ('ON', 1), 'the panel comes back after Steam and SteamVR do'
    assert s.get('/sys/devices/system/cpu/cpufreq/policy0/scaling_governor') == 'performance'
    for f in ('restore.json', 'ignore', 'wake'): assert not (s.dir / 'run/q2sleep' / f).exists(), f
    assert s.get('/run/q2sleep/state') == 'idle'


seen = {}
def asleep(s):
    seen['x'] = 1
    assert s.stopped() == [100] + APPS + [205], s.stopped()
    assert s.muted and s.get('/sys/class/backlight/panel0/brightness') == '0' and s.kms == [('PAUSE', 1)]
    assert s.get('/sys/class/kgsl/kgsl-3d0/force_clk_on') == '0' and s.get('/sys/devices/system/cpu/cpufreq/policy0/scaling_governor') == 'schedutil'
    assert s.get('/run/q2sleep/ignore') == str(os.getpid()) and s.get('/run/q2sleep/state') == 'standby'

# asleep for hours: no timer wakes it, a press does; one right after going to sleep does not
s = world(script={.5: KEY(116), 5: asleep, 9: KEY(116, 0), 50000: KEY(116)}); assert s.run_standby() == 0 and seen and s.t > 50000
check_awake(s); assert not any('stop' in a or 'poweroff' in a for a in s.ran), s.ran
for code in (115, 114): s = world(script={5: KEY(code)}); assert s.run_standby() == 0 and s.t < 10; check_awake(s)
s = world(script={5: lambda s: s.put('/run/q2sleep/wake', '')}); assert s.run_standby() == 0 and s.t < 10; check_awake(s)
s = world(flags={'sleeptimeout': 60}); assert s.run_standby() == 0 and 60 <= s.t < 65; check_awake(s)
def deaf(times):
    s = world(script={5: KEY(116)}); real, left = s._run_cmd, [times]
    def run(a, **k):
        if 'set-sink-mute' in a and a[-1] == '0' and left[0]: left[0] -= 1; return 1, '', 'timeout'
        return real(a, **k)
    s._run_cmd = run; assert s.run_standby() == 0; return s
check_awake(deaf(2)); s = deaf(99); assert s.muted and s.t < 15 and s.get('/run/q2sleep/state') == 'idle'
# signals and errors at any point of it
s = world(script={5: q.SleepInterrupted}); assert s.run_standby() == 0; check_awake(s)
s = world(script={5: RuntimeError}); assert s.run_standby() == 1; check_awake(s)
for step in ('backlight_off', 'mute_audio', 'freeze_apps', 'gpu_idle', 'drain_fds'):
    for exc in (q.SleepInterrupted, RuntimeError):
        s = world(); f = getattr(s, step)
        def bad(*a): (f(*a), None)[1]; raise exc('test')
        setattr(s, step, bad); s.run_standby()
        check_awake(s)
# the screen: backlight alone will do, neither = refused and nothing stopped
s = world(script={5: KEY(116)}, planes=False); assert s.run_standby() == 0; check_awake(s)
s = world(planes=False); shutil.rmtree(s.dir / 'sys/class/backlight/panel0'); assert s.run_standby() == 1 and s.stopped() == [205] and s.t < 5
s = world(); s.open_input_fds = lambda: {}; assert s.run_standby() == 1 and not s.kms, 'must not go dark without a button to wake it'
# an older q2kmsd without PAUSE: the planes go off once the apps are stopped, and come back before they run
PL = {30: {'FB_ID': (1, 77), 'CRTC_ID': (2, 9), 'CRTC_X': (3, 2**64 - 4), 'alpha': (8, 5)}, 31: {'FB_ID': (1, 0), 'CRTC_ID': (2, 0)}}
def old_kmsd(fail=0, **kw):
    s = world(**kw); s.kms_ctl = lambda *a, **k: (False, 'ERR usage: HZ n'); s.drm_open = lambda: 900; s.commits = []; left = [fail]
    def atomic(fd, req, modeset=False):
        assert modeset == (req[0][0] == 9)
        if req[0][1][0][1] and left[0]: left[0] -= 1; raise OSError('busy')
        s.commits.append((req, len(s.stopped()), s.get('/sys/class/backlight/panel0/brightness')))
    q.drm_planes, q.drm_atomic = lambda fd: PL, atomic; q.drm_props = lambda fd, o, k, n: {'ACTIVE': (6, 1)}; return s
POFF, PON = [[9, [[6, 0]]]], [[9, [[6, 1]]]]
OFFP, ONP = [[30, [[1, 0], [2, 0]]]], [[30, [[1, 77], [2, 9], [3, 2**64 - 4]]]]
for fail in (0, 2):
    s = old_kmsd(fail, script={5: KEY(116)}); assert s.run_standby() == 0; check_awake(s)
    assert s.commits == [(x, 6, '0') for x in (OFFP, POFF, PON, ONP)], s.commits
s = old_kmsd(script={5: KEY(116)}, flags={'sleepnofreeze': ''}); s.run_standby(); assert not s.commits
s = old_kmsd(script={5: KEY(116)}); s.drm_open = lambda: 1 / 0 if 0 else (_ for _ in ()).throw(OSError('gone')); assert s.run_standby() == 0; check_awake(s)
s = old_kmsd(script={5: RuntimeError}); s.run_standby(); assert [c[0] for c in s.commits] == [OFFP, POFF, PON, ONP]; check_awake(s)
# a q2kmsd with PAUSE: it takes the picture away, q2sleep switches the panel off after that and on again before "ON"
for flags in ({}, {'sleepnofreeze': ''}):
    s = old_kmsd(script={5: KEY(116)}, flags=flags); s.kms_ctl = types.MethodType(Fake.kms_ctl, s)
    real, order = q.drm_atomic, []; q.drm_atomic = lambda *a, **k: (real(*a, **k), order.append(len(s.kms)))
    assert s.run_standby() == 0 and [c[0] for c in s.commits] == [POFF, PON] and order == [1, 1] and s.kms[-1][0] == 'ON', (s.commits, order)
s = old_kmsd(script={5: RuntimeError}); s.kms_ctl = types.MethodType(Fake.kms_ctl, s); s.run_standby(); assert [c[0] for c in s.commits] == [POFF, PON]; check_awake(s)
# sound that was off stays off
s = world(script={5: KEY(116)}); s.muted = True; s.run_standby(); assert s.muted
# sleepnofreeze
s = world(script={5: lambda s: seen.update(nf=s.stopped()), 6: KEY(116)}, flags={'sleepnofreeze': ''}); s.run_standby(); assert seen['nf'] == [205]; check_awake(s)
# tracking off after a while, back on waking
def tracking_off(s): assert not s.active and s.get('/sys/class/devfreq/llcc-bw/governor') == 'powersave' and s.get('/sys/class/devfreq/kgsl-busmon/governor') == 'performance'
s = world(script={299: lambda s: seen.update(tr=s.active), 310: tracking_off, 400: KEY(116)}, flags={'sleeptracking': 300}); s.run_standby(); check_awake(s)
assert seen['tr'] and s.ran.count('systemctl stop q2-island.service') == 1 and s.ran[-1] == 'systemctl start --no-block q2-island.service'
assert not (s.dir / 'run/q2island.done').exists(), 'q2island-wait would not start it again'
s = world(script={400: KEY(116)}, flags={'sleeptracking': 300}, island=False); s.run_standby(); assert not any('stop' in a or 'start' in a for a in s.ran)
# battery
OFF = 'systemctl --no-block --job-mode=replace-irreversibly start poweroff.target'
bat = lambda c, st='Discharging': lambda s: (s.put('/sys/class/power_supply/battery/capacity', c), s.put('/sys/class/power_supply/battery/status', st))
s = world(script={1000: bat(5)}); s.run_standby(); assert s.ran[-1] == OFF and 1030 < s.t < 1100; check_awake(s)
s = world(script={1000: bat(5, 'Charging'), 5000: KEY(116)}); s.run_standby(); assert OFF not in s.ran
s = world(script={1000: lambda s: (bat(5, 'Charging')(s), s.put('/sys/class/power_supply/bq27z561-0/current_now', -2637000)), 5000: KEY(116)}); s.run_standby(); assert s.ran[-1] == OFF and 1030 < s.t < 1100
s = world(script={1000: bat(''), 5000: KEY(116)}); s.run_standby(); assert OFF not in s.ran
s = world(script={1000: bat(5), 1030: bat(80), 5000: KEY(116)}); s.run_standby(); assert OFF not in s.ran, 'one bad reading'
s = world(script={3000: bat(80, 'Charging'), 6000: bat(70)}, flags={'sleepoff': 1}); s.run_standby(); assert s.ran[-1] == OFF and 9600 <= s.t < 9700
# proximity sensor: putting it on wakes it, one that was covered all along does not
assert q.parse_prox(PROX(2)) is True and q.parse_prox(PROX(3)) is False and q.parse_prox(PROX(1)) is None and q.parse_prox(PROX(2, bytes(18))) is True
assert q.parse_prox(b'') is None and q.parse_prox(bytes(11)) is None and q.parse_prox(PROX(2)[:2] + b'\0' + PROX(2)[3:]) is None
s = world(script={2: ('prox', PROX(2)), 50: ('prox', PROX(2)), 99: ('prox', PROX(3)), 200: ('prox', PROX(2))}, flags={'sleepprox': ''}); s.run_standby(); assert 200 <= s.t < 205; check_awake(s)
s = world(script={2: ('prox', PROX(3)), 5: ('prox', PROX(2)), 200: KEY(116)}); s.run_standby(); assert s.t >= 200, 'only with sleepprox'
s = world(script={2: ('prox', b''), 200: KEY(116)}, flags={'sleepprox': ''}); s.run_standby(); assert s.t >= 200; check_awake(s)
# killed while asleep: recover puts it back; a process number used again is left alone
class Killed(BaseException): pass
s = world(script={5: Killed}); s.undo_all = lambda: (_ for _ in ()).throw(Killed())
try: s.run_standby(); assert False
except Killed: pass
assert s.stopped() == [100] + APPS + [205]
s.proc(104, 'other', state='T'); f = s.dir / 'proc/104/stat'; f.write_text(f.read_text().replace('1040 0', '77 0'))
k = Fake(s.dir); k.muted = True; k.active = True; cur = k; assert k.recover() and k.stopped() == [104, 205] and k.kms == [('ON', 2)] and not k.muted and not k.recover()
assert k.get('/sys/class/backlight/panel0/brightness') == '200' and k.get('/sys/class/kgsl/kgsl-3d0/idle_timer') == '10000'
# taken off -> sleep; not before it was seen worn, not when put on again in time
def suspend(s, real): return lambda a, **k: (s.put('/var/lib/q2/autosleep', 0) if 'suspend' in a else None, real(a, **k))[1]
def watch(script):
    s = world(script=script, flags={'autosleep': 60}); s._run_cmd = suspend(s, s.run); s.run_watch(); return s
quit_ = lambda s: s.put('/var/lib/q2/autosleep', 0)
s = watch({1: ('prox', PROX(2)), 100: ('prox', PROX(3))}); assert 'systemctl suspend -i' in s.ran and 160 <= s.t < 175, (s.t, s.ran)
s = watch({1: ('prox', PROX(3)), 900: quit_}); assert 'systemctl suspend -i' not in s.ran
s = watch({1: ('prox', PROX(2)), 100: ('prox', PROX(3)), 140: ('prox', PROX(2)), 900: quit_}); assert 'systemctl suspend -i' not in s.ran
def nap(s):
    real = s.sleep
    def back(x): real(x); s.put('/run/q2sleep/state', 'idle'); s.sleep = real
    s.put('/run/q2sleep/state', 'standby'); s.sleep = back
s = watch({1: ('prox', PROX(2)), 50: ('prox', PROX(3)), 70: nap, 900: quit_}); assert 'systemctl suspend -i' not in s.ran, s.t
s = watch({1: ('prox', PROX(2)), 50: ('prox', PROX(3)), 70: nap, 100: ('prox', PROX(3)), 900: quit_}); assert 'systemctl suspend -i' in s.ran and 155 <= s.t < 175, s.t
vr = lambda state: lambda s: s.put('/tmp/q2vr/state', state)
s = watch({1: ('prox', PROX(2)), 100: ('prox', PROX(3)), 155: vr('starting'), 200: vr('running')}); assert 'systemctl suspend -i' in s.ran and 258 <= s.t < 275, s.t

def heads(turning):
    def fill(s):
        s.put('/dev/shm/quest3-stream.on', ''); s.put('/dev/shm/q3heads', 'x'); f = s.dir / 'dev/shm/q3heads'
        f.write_bytes(bytes(64) + b''.join(struct.pack('<d4f', s.t - 9 + k, math.cos(a), math.sin(a), 0, 0) for k in range(10) for a in [0.05 * k * turning]))
    return fill
s = watch({1: ('prox', PROX(2)), 100: ('prox', PROX(3)), 155: heads(1), 172: heads(1), 186: heads(0)}); assert 'systemctl suspend -i' in s.ran and 185 <= s.t < 215, s.t
s = watch({1: ('prox', PROX(2)), 100: ('prox', PROX(3)), 155: heads(0)}); assert 160 <= s.t < 175, s.t

# init: same text, the display blanking q2sleep needs, sleep on once and off when its file is deleted
init = (R / 'image/src/init/init').read_text(encoding='utf-8')
assert init.split("<<'Q2SLEEP_EOF'\n", 1)[1].split('\nQ2SLEEP_EOF\n', 1)[0] + '\n' == src, 'src/init/init and src/prof/q2sleep differ'
part = init[init.index('# desk-435: sleep mode'):init.index('cat > "$NR/etc/systemd/system/q2-buttons.service"')]
bash = shutil.which('bash')
if os.name == 'nt':   # not WSL's
    bash = next((str(b) for g in [shutil.which('git')] if g for up in Path(g).resolve().parents for b in [up / 'bin/bash.exe'] if b.exists()), None)
assert bash, 'no bash'
def boot(d):
    r = subprocess.run([bash, '-c', 'NR=.\n' + part.replace(src, '#\n')], cwd=d, capture_output=True, text=True); assert r.returncode == 0, r.stderr
    e = d / 'etc/systemd'; no, yes = e / 'sleep.conf.d/q2-nosuspend.conf', e / 'system/systemd-suspend.service.d/q2-sleep.conf'
    assert no.exists() != yes.exists() == (e / 'sleep.conf.d/q2-sleep-test.conf').exists()
    return yes.exists()
for allow in (False, True):
    d = tmp / ('nr%d' % allow); (d / 'etc/systemd/system/multi-user.target.wants').mkdir(parents=True); v = d / 'var/lib/q2'; v.mkdir(parents=True)
    if allow: (v / 'allowsuspend').touch()
    assert boot(d) and boot(d) and (v / 'sleepstandby').exists() != allow
    for f in ('allowsuspend', 'sleepstandby'): (v / f).unlink(missing_ok=True)
    assert not boot(d) and not boot(d) and not (v / 'sleepstandby').exists(), 'switched off must stay off'
shutil.rmtree(tmp)
print('ok: standby, wake-up, recovery, battery, proximity, init')
