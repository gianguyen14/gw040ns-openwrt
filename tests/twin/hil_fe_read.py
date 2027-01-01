#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""scripts/fe-read on the EN7523 QEMU twin, ONU in O5: output, hex counters, and that a module
that does not load or is not the right one gives an error and no values. MODEL-TESTED only."""
import argparse, os, re, sys, base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from hil_gpon_flow import bring_up
ap = argparse.ArgumentParser()
for o in ("qemu","olt","kernel","dtb","nand","ko","sh"): ap.add_argument("--"+o, required=True)
a = ap.parse_args(); a.one_port = True
g, wan, olt, p, o5 = bring_up(a, accel=False)
def put(f, n):
    b = open(f,"rb").read()
    for i in range(0, len(b), 480):
        g.sh("\n".join("printf '%s' >> %s" % ("".join("\\%03o" % c for c in b[j:j+96]), n) for j in range(i, min(i+480, len(b)), 96)))
bad = 0
try:
    put(a.ko, "/tmp/gw040ns_fe_read.ko"); put(a.sh, "/tmp/fe.sh")
    g.sh("printf '0000000a 00000009 0000000f 0\\n' > /tmp/sn; (sleep 9; printf '0000000a 0000001a 00000010 0\\n' > /tmp/sn) &")
    r = g.sh("SOFTNET=/tmp/sn sh /tmp/fe.sh 12; echo RC=$?", 90); print(r)
    def ok(c, t):
        global bad
        print("  ok  " if c else "  FAIL", t); bad |= not c
    ok("XONG" in r and "RC=0" in r and "cpu pll" in r and "qdma1 10dc" in r, "first run")
    ok("softnet0 drop +17" in r and "softnet0 squeeze +1" in r, "softnet counters are read as hex")
    ok(len(re.findall(r"^\d+ \d+ \d+%\s*$", r, re.M)) == 4 and re.search(r"cao nhat: xuong \d+ Mbps \(cpu \d+%\), len \d+ Mbps", r), "speed and CPU for each 3 s, and the peaks")
    r = g.sh("sh /tmp/fe.sh 1; echo RC=$?", 60)
    ok(r.count("cpu pll") == 1 and "RC=0" in r, "a second run shows its own values once")
    r = g.sh("cd /tmp; insmod ./gw040ns_fe_read.ko id=old; sh /tmp/fe.sh 1; echo RC=$?; rmmod gw040ns_fe_read", 60); print(r)
    ok("RC=1" in r and "cpu pll" not in r and "LOI" in r, "module not loaded: stops, shows no old values")
    r = g.sh("echo x > /tmp/gw040ns_fe_read.ko; sh /tmp/fe.sh 1; echo RC=$?", 90)
    ok("RC=1" in r and "tai module" in r and "cpu pll" not in r, "an old or broken module file is not used")
    w = g.sh("dmesg | grep -cE '[W]ARNING:|[B]UG:|[O]ops|[I]nternal error' | sed s,^,COMPLAINTS=,"); print(w)
    c = re.findall(r'COMPLAINTS=(\d+)', w); o = o5(); print('complaints', c, 'o5', o); bad |= c[-1:] != ['0'] or not o
finally:
    print("RESULT", "FAIL" if bad else "PASS", flush=True); g.close(); os._exit(bad)
