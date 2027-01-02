import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
GUARD = HERE / "steamos-guard"
INIT = HERE.parent / "image" / "src" / "init" / "init"


class GuardTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls.txt"
        self.vrstate = self.root / "vrstate"
        self.sleepstate = self.root / "sleepstate"
        self.vrstate.write_text("stopped\n")
        self.sleepstate.write_text("idle\n")
        self.cmdline = self.root / "cmdline"
        self.cmdline.write_text("q3s_rootdev=userdata q3s_storage=run q3s_vrauto=1\n")
        self.kmsg = self.root / "kmsg"
        self.backlight = self.root / "backlight"
        self.backlight.write_text("128\n")
        self.lib = self.root / "lib"
        self.quest = self.root / "quest"
        self.run_dir = self.root / "run"
        self.power = self.root / "power"
        for d in (self.lib, self.quest, self.run_dir, self.power):
            d.mkdir()
        (self.lib / "bright").write_text("50\n")
        (self.lib / "vrhz").write_text("90\n")
        self.tool("vr", 'echo "vr $*" >> "$LOG"; case "$1" in stop) echo stopped > "$VRSTATE";; start) echo running > "$VRSTATE";; esac\n')
        self.tool("q3ssleep", 'echo "q3ssleep $*" >> "$LOG"; case "$1" in standby) echo standby > "$SLEEPSTATE";; wake) echo idle > "$SLEEPSTATE";; esac\n')
        self.tool("q3ssteam", 'echo "q3ssteam $*" >> "$LOG"\n')
        self.tool("systemctl", 'echo "systemctl $*" >> "$LOG"\n')
        self.tool("off", 'echo "off $*" >> "$LOG"\n')
        self.tool("systemd-run", 'echo "systemd-run $*" >> "$LOG"; case "$*" in *standby*) echo standby > "$SLEEPSTATE";; esac\n')

    def tool(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def battery(self, cap=80, cur=-500000, status="Charging", volt=3800000, temp=300, usb_online=1,
                usb_type="Unknown [SDP] DCP CDP ACA C PD PD_DRP PD_PPS BrickID", limit=500000, gauge=True):
        gauge_dir = self.power / "bq27z561-0"
        batt = self.power / "battery"
        usb = self.power / "usb"
        for d in (batt, usb):
            d.mkdir(parents=True, exist_ok=True)
        if gauge:
            gauge_dir.mkdir(parents=True, exist_ok=True)
            (gauge_dir / "capacity").write_text(f"{cap}\n")
            (gauge_dir / "current_now").write_text(f"{cur}\n")
            (gauge_dir / "voltage_now").write_text(f"{volt}\n")
            (gauge_dir / "temp").write_text(f"{temp}\n")
        elif gauge_dir.exists():
            shutil.rmtree(gauge_dir)
        (batt / "capacity").write_text(f"{min(100, cap + 6)}\n")
        (batt / "status").write_text(f"{status}\n")
        (batt / "current_now").write_text(f"{cur}\n")
        (batt / "voltage_now").write_text(f"{volt - 60000}\n")
        (batt / "temp").write_text(f"{temp}\n")
        (usb / "online").write_text(f"{usb_online}\n")
        (usb / "usb_type").write_text(f"{usb_type}\n")
        (usb / "input_current_limit").write_text(f"{limit}\n")

    def env(self):
        e = dict(os.environ)
        e.update({
            "Q3S_POWER_SUPPLY": str(self.power), "Q3S_GUARD_RUN": str(self.run_dir), "Q3S_LIB": str(self.lib),
            "Q3S_QUEST": str(self.quest), "Q3S_GUARD_LOG": str(self.root / "log" / "guard.txt"),
            "Q3S_BACKLIGHT": str(self.backlight), "Q3S_VR": str(self.bin / "vr"),
            "Q3S_SLEEP": str(self.bin / "q3ssleep"), "Q3S_OFF": str(self.bin / "off"),
            "Q3S_STEAM_STOP": str(self.bin / "q3ssteam"), "Q3S_SYSTEMCTL": str(self.bin / "systemctl"),
            "Q3S_SYSTEMD_RUN": str(self.bin / "systemd-run"), "Q3S_KMSG": str(self.kmsg),
            "Q3S_VR_STATE": str(self.vrstate), "Q3S_SLEEP_STATE": str(self.sleepstate),
            "Q3S_CMDLINE": str(self.cmdline), "Q3S_GUARD_INTERVAL": "0.05",
            "LOG": str(self.log), "VRSTATE": str(self.vrstate), "SLEEPSTATE": str(self.sleepstate),
        })
        return e

    def guard(self, *args):
        return subprocess.run([sys.executable, str(GUARD), *args], env=self.env(), capture_output=True, text=True, timeout=30)

    def calls(self):
        return self.log.read_text() if self.log.exists() else ""

    def guard_log(self):
        p = self.root / "log" / "guard.txt"
        return p.read_text() if p.exists() else ""

    def test_once_reads_the_fuel_gauge(self):
        self.battery(cap=26, cur=-2637000, status="Charging", volt=3617000)
        r = self.guard("--once")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("battery 26%", r.stdout)
        self.assertIn("-2637 mA", r.stdout)
        self.assertIn("Charging", r.stdout)
        self.assertIn("critical:", r.stdout)
        self.battery(cap=40, cur=-500000, status="Charging")
        r = self.guard("--once")
        self.assertIn("low:", r.stdout)
        self.battery(cap=41, cur=-200000, status="Discharging", gauge=False)
        r = self.guard("--once")
        self.assertIn("battery 47%", r.stdout)
        self.assertIn("ok:", r.stdout)

    def test_check_blocks_low_and_weak(self):
        self.battery(cap=26, cur=-2637000, status="Charging")
        self.assertEqual(self.guard("--check").returncode, 1)
        self.battery(cap=35, cur=-500000, status="Charging")
        self.assertEqual(self.guard("--check").returncode, 0)
        self.battery(cap=20, cur=1200000, status="Charging")
        self.assertEqual(self.guard("--check").returncode, 0)
        self.battery(cap=20, cur=-500000, status="Discharging")
        self.assertEqual(self.guard("--check").returncode, 1)

    def test_low_lowers_power_and_recovers(self):
        self.battery(cap=40, cur=-500000, status="Charging")
        r = self.guard("--ticks", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.lib / "bright").read_text().strip(), "30")
        self.assertEqual(self.backlight.read_text().strip(), "77")
        self.assertEqual((self.lib / "vrhz").read_text().strip(), "72")
        self.assertTrue((self.quest / "slowgraphics").exists())
        self.assertIn("LOW:", self.guard_log())
        self.battery(cap=35, cur=100000, status="Charging")
        r = self.guard("--ticks", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.lib / "bright").read_text().strip(), "50")
        self.assertEqual(self.backlight.read_text().strip(), "128")
        self.assertEqual((self.lib / "vrhz").read_text().strip(), "90")
        self.assertFalse((self.quest / "slowgraphics").exists())
        self.assertIn("RECOVERED:", self.guard_log())
        self.assertNotIn("vr start", self.calls())

    def test_critical_on_weak_port_stops_vr_and_standbys(self):
        self.battery(cap=24, cur=-2400000, status="Charging")
        self.vrstate.write_text("running\n")
        r = self.guard("--ticks", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.calls()
        self.assertIn("vr stop", calls)
        self.assertIn("systemctl stop q3s-meta", calls)
        self.assertIn("q3ssteam stop", calls)
        self.assertIn("systemd-run", calls)
        self.assertIn("standby", calls)
        self.assertEqual(self.vrstate.read_text().strip(), "stopped")
        self.assertEqual(self.sleepstate.read_text().strip(), "standby")
        self.assertTrue((self.run_dir / "blocked").exists())
        self.assertTrue((self.run_dir / "vr-was-running").exists())
        self.assertIn("CRITICAL:", self.guard_log())
        self.assertEqual((self.lib / "bright").read_text().strip(), "30")

    def test_poweroff_at_the_floor(self):
        self.battery(cap=7, cur=-500000, status="Discharging")
        r = self.guard("--ticks", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("off", self.calls())
        self.assertTrue((self.run_dir / "poweroff").exists())
        self.assertNotIn("standby", self.calls())

    def test_recovery_wakes_and_restarts_vr_on_a_fast_charger(self):
        self.battery(cap=24, cur=-2400000, status="Charging")
        self.vrstate.write_text("running\n")
        self.guard("--ticks", "1")
        self.assertEqual(self.sleepstate.read_text().strip(), "standby")
        self.battery(cap=35, cur=1200000, status="Charging")
        r = self.guard("--ticks", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.calls()
        self.assertIn("q3ssleep wake", calls)
        self.assertIn("vr start", calls)
        self.assertEqual(self.vrstate.read_text().strip(), "running")
        self.assertEqual(self.sleepstate.read_text().strip(), "idle")
        self.assertFalse((self.run_dir / "blocked").exists())
        self.assertEqual((self.lib / "bright").read_text().strip(), "50")
        self.assertEqual((self.lib / "vrhz").read_text().strip(), "90")
        self.assertFalse((self.quest / "slowgraphics").exists())
        self.assertIn("RECOVERED:", self.guard_log())

    def test_recovery_on_the_pc_port_does_not_restart_vr(self):
        self.battery(cap=24, cur=-2400000, status="Charging")
        self.vrstate.write_text("running\n")
        self.guard("--ticks", "1")
        self.battery(cap=35, cur=100000, status="Charging")
        r = self.guard("--ticks", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.calls()
        self.assertIn("q3ssleep wake", calls)
        self.assertNotIn("vr start", calls)
        self.assertEqual(self.vrstate.read_text().strip(), "stopped")
        self.assertIn("RECOVERED:", self.guard_log())

    def test_no_battery_node_is_harmless(self):
        shutil.rmtree(self.power)
        self.power.mkdir()
        r = self.guard("--ticks", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no battery", self.guard_log())
        self.assertEqual(self.calls(), "")


class AutostartTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.power = self.root / "power"
        (self.power / "bq27z561-0").mkdir(parents=True)
        (self.power / "battery").mkdir(parents=True)
        self.kmsg = self.root / "kmsg"
        self.cmdline = self.root / "cmdline"
        self.cmdline.write_text("q3s_rootdev=userdata q3s_storage=run q3s_vrauto=1\n")
        self.vr = self.root / "vr"
        self.vr.mkdir()
        (self.root / "lib").mkdir()
        (self.root / "run").mkdir()
        (self.root / "nowrap").write_text("")
        (self.root / "novr1").write_text("")
        (self.root / "novr2").write_text("")
        (self.root / "novr3").write_text("")

    def battery(self, cap, cur, status="Charging"):
        (self.power / "bq27z561-0/capacity").write_text(f"{cap}\n")
        (self.power / "bq27z561-0/current_now").write_text(f"{cur}\n")
        (self.power / "battery/capacity").write_text(f"{min(100, cap + 6)}\n")
        (self.power / "battery/current_now").write_text(f"{cur}\n")
        (self.power / "battery/status").write_text(f"{status}\n")

    def q2vrd(self):
        source = INIT.read_text(encoding="utf-8")
        start = source.index("cat > $NR/usr/bin/q2vrd <<'Q2VRD_EOF'\n")
        script = source[source.index("\n", start) + 1:source.index("\nQ2VRD_EOF\n", start) + 1]
        for old, new in (
            ("/tmp/q2vr", str(self.vr)), ("/sys/class/power_supply", str(self.power)),
            ("/dev/kmsg", str(self.kmsg)), ("/proc/cmdline", str(self.cmdline)),
            ("/var/lib/q2", str(self.root / "lib")), ("/usr/share/q2vr/steamvr-wrap.sh", str(self.root / "nowrap")),
            ("/opt/steamvr/bin/vrstartup.sh", str(self.root / "novr1")),
            ("/opt/steamvr/bin/vrmonitor.sh", str(self.root / "novr2")),
            ("/run/q2loaded", str(self.root / "run" / "q2loaded")), ("/run/", str(self.root / "run") + "/"),
            ("/opt/q3s", str(self.root / "noopt")), ("/dev/shm/q2warp", str(self.root / "shm" / "q2warp")),
        ):
            script = script.replace(old, new)
        return script

    def run_q2vrd(self):
        if self.kmsg.exists():
            self.kmsg.unlink()
        try:
            subprocess.run(["sh", "-c", self.q2vrd()], timeout=1.2, capture_output=True)
        except subprocess.TimeoutExpired:
            pass
        return self.kmsg.read_text() if self.kmsg.exists() else ""

    def test_autostart_skips_low_battery(self):
        self.battery(20, -500000)
        said = self.run_q2vrd()
        self.assertIn("not starting SteamVR", said)
        self.assertNotIn("starting SteamVR now", said)

    def test_autostart_runs_on_a_good_battery(self):
        self.battery(80, -500000)
        said = self.run_q2vrd()
        self.assertIn("starting SteamVR now", said)

    def test_autostart_runs_on_a_fast_charger(self):
        self.battery(20, 1200000)
        said = self.run_q2vrd()
        self.assertIn("starting SteamVR now", said)

    def test_autostart_off_on_the_cmdline(self):
        self.battery(80, -500000)
        self.cmdline.write_text("q3s_rootdev=userdata q3s_storage=run q2_vrauto=0\n")
        said = self.run_q2vrd()
        self.assertIn("autostart: off", said)
        self.assertNotIn("starting SteamVR now", said)


if __name__ == "__main__":
    unittest.main()
