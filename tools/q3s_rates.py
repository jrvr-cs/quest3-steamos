#!/usr/bin/python3
"""Every refresh rate of the Quest 3S panel, switched by Meta's driver and counted with the screen's own vblank signal.

On the headset, as root, with the desktop on:  python3 q3s_rates.py     It ends at 90 Hz."""
import fcntl, glob, os, re, struct, subprocess, time
fd=os.open('/dev/dri/card0',os.O_RDWR)
def vbl(n=1):
    b=fcntl.ioctl(fd,0xC018643A,struct.pack('<IIQQ',1,n,0,0)); _,s,sec,us=struct.unpack('<IIqq',b); return s,sec+us/1e6
def under():
    t=' '.join(open(f).read() for f in glob.glob('/sys/kernel/debug/dri/0/crtc*/status')+glob.glob('/sys/kernel/debug/dri/0/encoder*/status') if os.path.exists(f))
    return re.findall(r'underrun[^\d]*(\d+)',t)
print('list',open("/run/q3skms.rates").read().strip())
for hz in (90,72,80,96,100,120,90):
    r=subprocess.run(['q3skms','hz',str(hz)],capture_output=True,text=True).stdout.strip(); time.sleep(1.5)
    u0=under(); s0,t0=vbl(); last=t0; gaps=[]; ps=s0
    while last-t0<4:
        s,t=vbl(); gaps.append((t-last)/(s-ps)); last=t; ps=s
    u1=under()
    print('%3d Hz: %s; measured %.3f, gaps %.3f to %.3f ms, underruns %s -> %s'%(hz,r,(ps-s0)/(last-t0),min(gaps)*1e3,max(gaps)*1e3,u0,u1),flush=True)
