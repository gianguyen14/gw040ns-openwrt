#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Firewall and kernel switch after a reboot, full image from NAND on the EN7523 QEMU twin.

  flash    hw=1 is on flash, as an "enable" of v1.3.0-rc3 leaves it, or a "Save & Apply" in
           LuCI while HW NAT is on: both must be off after the boot
  cut      hw=1 is only staged, then the power goes: nothing on flash
  first    the first boot after a sysupgrade that brought hw=1 along (init script not
           enabled yet when the firewall starts?)

usage: hil_ppe_reboot.py --qemu QEMU --kernel Image --dtb DTB --nand NAND
MODEL-TESTED only."""
import argparse, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from hil_overlay import Box

ap = argparse.ArgumentParser()
for o in ("qemu", "kernel", "dtb", "nand"):
    ap.add_argument("--" + o, required=True)
a = ap.parse_args()
a.one_port = True
a.machine = "en7523-gw040ns,pdidr=2,hir=12,nand-image=%s,cow-file=%s" % (a.nand, os.path.join(tempfile.mkdtemp(), "cow"))
errs = []
OPT = "firewall.@defaults[0].flow_offloading_hw"


def look(g, what, want_off=True):
    v = [g.val("uci -q get " + OPT), g.val("grep -c \"flow_offloading_hw '1'\" /etc/config/firewall"),
         g.val("cat %s/en7523_hw_offload" % hf.P), g.val("nft list ruleset | grep -c 'flags offload'"),
         g.val("ls /etc/rc.d | grep -c S18gw040ns-accel")]
    good = v[0] in ("0", "") and v[1] == "0" and v[2] in ("N", "0") and v[3] == "0"
    print("  %-34s hw=%s on flash=%s switch=%s offload flowtables=%s boot script=%s" % (what, *v), flush=True)
    if want_off:
        hf.expect(errs, good, what + ": not off: %s" % v)


g = Box(a); look(g, "first boot")
g.sh("uci set %s=1; uci commit firewall; sync; sleep 3; sync" % OPT); look(g, "hw=1 written to flash", False)
g.close()
g = Box(a); look(g, "boot with hw=1 on flash")
print("  " + (g.val("logread | grep gw040ns-accel | head -2 | cut -c1-150 | tr '\\n' ' '") or "no message of the boot script"))
g.sh("uci set %s=1; sync" % OPT); look(g, "hw=1 staged", False)
g.close()
g = Box(a); look(g, "power cut with hw=1 staged")
# as sysupgrade does it: the files come back before the uci-defaults run
g.sh("uci set %s=1; uci commit firewall; rm -f /etc/rc.d/S18gw040ns-accel; cp /rom/etc/uci-defaults/98_gw040ns_accel /etc/uci-defaults/; sync; sleep 3; sync" % OPT)
g.close()
g = Box(a); look(g, "first boot after an upgrade, hw=1")
g.close()
errs += hf.KLOG
print("RESULT %s%s (MODEL-TESTED)" % ("FAIL" if errs else "PASS", "".join("\n  - " + e for e in errs)))
raise SystemExit(bool(errs))
