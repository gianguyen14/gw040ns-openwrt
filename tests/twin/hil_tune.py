#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The small switches of gw040ns-accel (txfc, pace, coalesce, lro) on the EN7523 QEMU twin, full
image, read from outside the guest: each changes its own registers and no other, traffic over
GPON goes on, and "disable" puts back exactly what was there. The effect on speed or on
drops cannot be seen in the model.

usage: as hil_gpon_flow.py. MODEL-TESTED only."""
import argparse, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf

ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand"):
    ap.add_argument("--" + o, required=True)
a = ap.parse_args(); a.one_port = True
errs = []
ENV = "GW040NS_ACCEL_FWINIT=/bin/true"       # the test has its own rules
FE, Q = 0x1fb50000, (0x1fb54000, 0x1fb56000)
REGS = {"fc%d%d" % (i, j): FE + 0x1b0 + i * 0x2000 + j * 4 for i in (0, 1) for j in range(4)}
REGS.update({"cngst%d" % i: Q[i] + 0x10a0 for i in (0, 1)}, shaper=FE + 0x548, gdm1=FE + 0x500, gdm2=FE + 0x1500,
            glo0=Q[0] + 4, glo1=Q[1] + 4, ppe=FE + 0xe00)
# txfc is for the LAN side only (954-02): on the GPON side T-CONT n has queue n from the reset on, and must drop
WANT = {"txfc": {"fc0%d" % j for j in range(4)} | {"cngst0"}, "pace": {"shaper"}, "coalesce": set(), "lro": set()}


def ok(c, w):
    print("  %s %s" % ("ok  " if c else "FAIL", w), flush=True)
    if not c:
        errs.append(w)


g, wan, olt, p, o5 = gf.bring_up(a)
regs = lambda: {n: g.out.rd(r) for n, r in REGS.items()}
diff = lambda x, y: {n for n in x if x[n] != y[n]}


def traffic(what, n=40):
    good = 0
    for i in range(n):
        g.rx.clear(); d = bytes([i]) * (20 + 30 * i)
        g.send(hf.CMAC, hf.udp(hf.CIP, gf.REMOTE, 45000, 9000, d)); r = g.recv(hf.CMAC, 1.0); good += r is not None and r[-len(d):] == d
    ok(good == n, "%s: %d of %d answers" % (what, good, n))


try:
    g.sh("echo 0 > %s/en7523_hw_offload" % hf.P); gf.session(g, lambda c, w: c or ok(False, w))
    first = regs(); traffic("nothing on")
    for n in ("txfc", "pace", "coalesce", "lro"):
        x = regs(); t = g.sh("%s gw040ns-accel set %s on; echo RC=$?" % (ENV, n)); y = regs()
        ok("RC=0" in t, "set %s on" % n + ("" if "RC=0" in t else t))
        ok(diff(x, y) == WANT[n], "%s changes %s" % (n, ", ".join(sorted(diff(x, y))) or "none of these registers"))
        traffic(n + " on")
    y = regs()
    ok(all(y["fc0%d" % j] == 0x00200020 and y["fc1%d" % j] == first["fc1%d" % j] for j in range(4)) and not y["cngst0"] >> 30 and y["cngst1"] == first["cngst1"],
       "txfc: every LAN channel waits for the queue it sends to, GPON is left alone")
    ok(y["shaper"] == 0x8009c402, "pace: 2500 bytes in 20 us")
    x = regs(); g.sh("%s gw040ns-accel set txfc on; %s gw040ns-accel set pace on" % (ENV, ENV)); ok(not diff(x, regs()), "on again changes nothing")
    t = g.sh(ENV + " gw040ns-accel disable; echo RC=$?"); ok("RC=0" in t, "disable" + ("" if "RC=0" in t else ": " + t[-300:]))
    z = regs(); ok(not diff(first, z), "all as before: %s" % {n: ("%08x" % first[n], "%08x" % z[n]) for n in diff(first, z)})
    v = g.sh("cd %s; echo V=$(cat en7523_tx_fc en7523_lan_pace napi_defer_hard_irqs napi_gro_flush_timeout | tr '\\n' ,); ethtool -k eth0 | grep gro-hw" % hf.P)
    ok("V=N,N,0,0," in v and "rx-gro-hw: off" in v, "and the switches read off"); traffic("after it")
finally:
    g.close(); olt.kill(); errs += hf.KLOG
    for e in hf.KLOG: print("  - " + e)
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
sys.exit(1 if errs else 0)
