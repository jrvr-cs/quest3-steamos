# Quest 3S: acceptance checklist

Updated 2026-12-30. What has to work, how it was tried and what came out. Details and causes: [Quest3S-Drivers.md](Quest3S-Drivers.md).

- **Works**: tried on the headset, the result is in the table.
- **By a person**: the machine side is measured, but somebody has to look, listen, press or walk.
- **Open**: not tried on the 3S.
- **Not there**: known to be missing, with the reason.

## The test

`quest3s/accept.py` tries most of it without a person. It holds Meta's tracker still, writes known movements and buttons where the tracker writes them, and compares them with what a SteamVR program receives. So it proves the way from the tracker's output to a game, not the cameras; for those see "Real movement".

```
python tools/q3s_adb.py root
python tools/q3s_adb.py push quest3s/accept.py /home/steamos/
python tools/q3s_adb.py shell 'touch /var/lib/q3s/stayawake'      # the picture stays on with nobody wearing it; counts from the next start of SteamVR
python tools/q3s_adb.py shell 'python3 -B /home/steamos/accept.py all'
python tools/q3s_adb.py shell 'rm /var/lib/q3s/stayawake'
```

`state`, `path`, `buttons`, `vibrate`, `center`, `sleep`, `wifi`, `bluetooth`, `settings` and `restart` run one part. The headset lies on a table meanwhile. From about 15 % battery.

## Start and end

| What | State | Evidence |
| --- | --- | --- |
| Headset found, right model and slot, kernel from RAM | Works | Every start on 2026-12-29 and 30 |
| Straight into SteamVR | Works | 33 s after the kernel, Steam in it after 47 s |
| Tracking at the start | Works | 9 s from the tracker's start to 6DoF (31 s before the repair) |
| Restart into Quest OS, Quest OS healthy | Works | After every run: started, slot `_b`, right build, SELinux on, all 15 apps |
| Cable pulled or PC gone | Works | Restarts into Quest OS after 90 s |
| Shut down from Steam's power menu | By a person | Only a person can switch it on again |

## Tracking

| What | State | Evidence |
| --- | --- | --- |
| Head, from the tracker to a SteamVR program | Works | Left/right, up/down, forward/back, turning, nodding, tilting, all at once: at most 0.3° and 2.2 mm off, 2 ms late, valid all the time |
| Both controllers, the same movements | Works | The same limits |
| Update rate | Works | 900 a second, longest gap 5 ms; 0.6 ms old on average when SteamVR reads it |
| No drift or jump lying still | Works | Long run below |
| Recentering: menu button held 1.2 s, extra button | Works | Straight ahead (0.0°) at 1.6 m afterwards. It was missing: with Meta's tracker the port had none |
| Recentering when put on the first time | By a person | Tried with made-up movement on the PC only |
| Tracker restarted under a running SteamVR | Works | Back after 18 s by itself, SteamVR never lost the head |
| Real movement | By a person | Carried 26 cm: Meta's log says 6DoF. `accept.py record 120 FILE` while somebody wears it, then `accept.py judge FILE` looks for frozen, jumping or swapped directions |

## Controllers

| What | State | Evidence |
| --- | --- | --- |
| X/A, Y/B, stick push, stick, trigger, grip | Works | 7 of 7 on each side, each on the right hand and on its own input |
| Menu button of each controller | Works | Opens and closes SteamVR's menu |
| Real buttons | Works | All pressed by a person in `/opt/q3s/check` |
| Touch Plus models | Works | SteamVR uses the 3S's models; the Quest 2 keeps the ringed ones (`tools/test_quest3s.py` checks both) |
| Vibration | Works | Felt in both by a person in `/opt/q3s/check`. From a SteamVR program: open, the controllers were asleep in every run (`accept.py vibrate`) |

## Picture

| What | State | Evidence |
| --- | --- | --- |
| Pictures a second in SteamVR | Works | 90.0, none replaced, no buffer missing |
| 72 Hz and back to 90, chosen as the settings page does it | Works | 72.0 and 90.0, none replaced. The choice never arrived before: its watcher started too early. The page offers only rates the screen has. 72 to 120 were measured on the desktop, without SteamVR; 120 in SteamVR is open |
| Left and right eye | Works | Left on the lower half; `rotate 270`, text upright through both lenses |
| Sharp and straight while the lens slider moves | By a person | The slider's sensor moves the picture; nobody has judged it since the last change |
| Delete key of the VR keyboard | Works | Its window has the right size (1281x419); clicked with the beam |

## Sound, network, Bluetooth

| What | State | Evidence |
| --- | --- | --- |
| Speakers | Works | Heard. At most 10 % loud on purpose |
| Microphones | Not there | Their power belongs to a TrustZone app that does not load outside Quest OS |
| Wi-Fi, off and on again | Works | Answers 1 to 5 s later |
| Bluetooth on, finds devices | Works | Own address; finds devices with Wi-Fi on |
| Steam's sign-in by phone can be found | Works | The advertisement is accepted. Before, it was refused and Steam switched Bluetooth off and on every 20 s |
| Bluetooth stays on | Open | **The chip hung once on 2026-12-30 and stayed off until the restart.** `hardware.sh` now starts it again; tried with made-up messages on the PC only. `accept.py bluetooth` is the test for the headset |
| Pairing | By a person | Nothing paired yet |

## Battery

| What | State | Evidence |
| --- | --- | --- |
| Level, temperature, current | Works | Read from the gauge |
| One battery in Steam, with the right level | Open | UPower's history has a second one without a name at 0 %. `accept.py state` looks at it from the next run on |
| Charging while in use | Partly | A PC's USB port does not hold the level with the picture on. A stronger charger: by a person |

## Sleep and waking

| What | State | Evidence |
| --- | --- | --- |
| Power button: sleep | Works | 1 s, panel dark, stays asleep lying still |
| Waking: power, volume up, volume down | Works | 1.5 s. The buttons did not wake it before: sleep mode only knew the Quest 2's names |
| Waking by picking it up | By a person | 2.6 s with made-up movement |
| Afterwards | Works | Tracking, picture at 90, Wi-Fi after 5 s, sound at the same volume and not muted |
| Asleep by itself | Works | After 5 to 7 minutes lying still |

## Long use

| What | State | Evidence |
| --- | --- | --- |
| Picture on | Works | 40 minutes, 90 a second, 54 to 58 °C, no restart |
| Asleep | Works | 47 minutes, no restart |
| SteamVR stopped and started | Works | Head back after 13 to 14 s |
| SteamVR restarted from the settings page | Works | 4 times on 2026-12-30, SteamVR back every time; Steam was running after the last one. In 3 of them the old Steam crashed while it closed (`signal 11` in the log): on its way out, after its work was done. `accept.py settings` repeats it |

## Steam

| What | State | Why |
| --- | --- | --- |
| Quest-style menu | Open | Switching to it and back works, but it needs `python-cairo`, which SteamOS does not have (the same on the Quest 2). Without it SteamVR's own menu stays |
| Controllers keep the 3S's look with either menu | Open | Steam's menu style used to switch to the Steam Frame's controllers. Repaired, checked on the PC only |
| Discover (programs) | Open | Its set-up was switched off on the 3S by mistake (2026-12-30: no Flathub on the disk). Switched on, not run on the headset yet |
| Android apps | By a person | What connects them to SteamVR was switched off by the same mistake; switched on, not run yet. They need Lepton, which Steam installs after signing in |
| The "+" desktop | Open | Never tried on the 3S |
| SSH | Open | Needs a key of the owner in `/var/lib/q3s/authorized_keys` |
| Signing in, a game of one's own | By a person | Needs the owner's password |
| PC VR | Not there | Off by default on the Quest 2 too; not set up for the 3S |
| Passthrough, hand tracking | Not there | Not on the Quest 2 either |
| Without a PC | Not installed | Prepared; it erases Quest OS's apps and data, and the owner said "later" |
