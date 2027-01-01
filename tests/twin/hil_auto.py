#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""scripts/accel-auto.sh in the full image on the EN7523 QEMU twin, ONU in O5: installed as a
real service, started by procd, with the waits cut to 0. The twin has no NPU firmware and no
MT7916, so what is seen is the HW NAT part: it comes on, is kept, and goes away with the service.
MODEL-TESTED only.

usage: hil_auto.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND"""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from hil_gpon_flow import bring_up

ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand"):
    ap.add_argument("--" + o, required=True)
a = ap.parse_args(); a.one_port = True
errs = []
ok = lambda c, w: (print("  %s %s" % ("ok  " if c else "FAIL", w), flush=True), c or errs.append(w))
g, wan, olt, p, o5 = bring_up(a, accel=False)
try:
    # the twin has no optical alarms to read
    g.sh("printf '#!/bin/sh\\n/usr/sbin/omcictl \"$@\" | sed \"s/bosa-alarms:.*/bosa-alarms: 0/\"\\n' > /tmp/omcictl; "
         "[ -x /usr/sbin/omcictl ] || sed -i \"s,/usr/sbin/omcictl,$(command -v omcictl),\" /tmp/omcictl; chmod +x /tmp/omcictl")
    g.sh("printf '#!/bin/sh\\nexport GW040NS_ACCEL_OMCICTL=/tmp/omcictl\\nexec gw040ns-accel \"$@\"\\n' > /tmp/acc; chmod +x /tmp/acc")
    raw = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../scripts/accel-auto.sh")).read()
    raw = raw.replace("UNIT:-1", "UNIT:-0").replace("ACCEL:-gw040ns-accel", "ACCEL:-/tmp/acc").encode()
    for i in range(0, len(raw), 480):
        g.sh("\n".join("printf '%s' >> /tmp/a.sh" % "".join("\\%03o" % c for c in raw[j:j + 96]) for j in range(i, min(i + 480, len(raw)), 96)))
    ok("S=%d" % len(raw) in g.sh("echo S=$(wc -c < /tmp/a.sh)"), "copied")
    t = g.sh("sh /tmp/a.sh install; echo RC=$?", 60)
    ok("INSTALLED" in t and "RC=0" in t, "installed")
    ok("L=1" in g.sh("echo L=$(ls /etc/rc.d | grep -c S99accel-auto)"), "starts with the boot")
    ok("K=2" in g.sh("echo K=$(sysupgrade -l | grep -cE '/etc/(init.d/)?accel-auto')"), "kept by sysupgrade")
    ok(o5(), "O5"); g.sh("/etc/init.d/accel-auto start", 60)
    for _ in range(40):
        t = g.sh("logread | grep accel-auto")
        if re.search(r"on until the next boot|software|not ready", t):
            break
        g.pump(2)
    ok("on until the next boot: HW NAT" in t and "WED" not in t, "HW NAT is on and kept: " + t[-200:])
    ok("E=Y" in g.sh("echo E=$(cat %s/en7523_hw_offload)" % hf.P), "the kernel says so too")
    ok("T=0" in g.sh("echo T=$(ls /etc | grep -c 'accel-auto.tried')"), "the mark of a start that was cut off is gone")
    t = g.sh("sh /tmp/a.sh remove; echo RC=$?", 60)
    ok("REMOVED" in t and "E=N" in g.sh("echo E=$(cat %s/en7523_hw_offload)" % hf.P), "removed, HW NAT is off")
    ok("N=0" in g.sh("echo N=$(ls /etc /etc/init.d /etc/rc.d | grep -c accel-auto)"), "nothing left behind")
finally:
    g.close(); olt.kill(); errs += hf.KLOG
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS")); [print("  - " + e) for e in errs]
sys.exit(1 if errs else 0)
