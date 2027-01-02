#!/usr/bin/env python3
"""adb to the SteamOS that runs on a Quest 3S, over its USB cable (quest3s/adb.sh is the other end).

    q3s_adb.py shell                       a shell as the user steamos; other adb commands work the same way: push, pull, exec-out
    q3s_adb.py screen [picture.png]        saves a picture of the desktop (tools/q3s_remote.py shows it live)

Waits until SteamOS answers. Connects every time: programs with an adb of their own (Unity, SideQuest) restart adb's
server, and that forgets the connection.
"""
import subprocess
import sys

import q3s_serve


def main(args):
    with q3s_serve.find(5555) as link:
        device = '[%s%%%d]:5555' % (q3s_serve.HEADSET, link.getpeername()[3])
    said = subprocess.run(['adb', 'connect', device], capture_output=True, text=True).stdout.strip()
    if 'connected to' not in said:
        raise SystemExit(said)
    adb = ['adb', '-s', device]
    if args[:1] != ['screen']:
        return subprocess.run(adb + (args or ['shell'])).returncode
    name = (args + ['screen.png'])[1]
    # Steam's pictures skip the desktop while no window on the PC needs them there (OPEN in quest3s/remote.py)
    shot = 'o=/run/q3s-pcwindow; [ -e $o ] || { trap "rm -f $o" EXIT; : > $o; sleep 1; }; q3sshot /tmp/q3s-adb.png'
    for step in ['shell', shot], ['pull', '/tmp/q3s-adb.png', name], ['shell', 'rm -f /tmp/q3s-adb.png']:
        subprocess.run(adb + step, check=True, stdout=subprocess.DEVNULL)
    print(name)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
