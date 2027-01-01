#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Does the laser stay off once the system goes down? The real driver and a real "reboot" on
the EN7523 QEMU twin, with laser/lasershut.ko asking for light from a work, a thread, a timer
and a hard interrupt until the reset. The module sees each write to TX_DISABLE.

  --expect off    (default) the pin is never released after .shutdown asserted it
  --expect on     negative control: a driver without the lock must release it

usage: hil_laser.py --qemu Q --kernel Image --dtb DTB --ko lasershut.ko [--machine M] [--nand NAND] [--rounds N]
MODEL-TESTED only: nothing here says what the optics of a board do, or its pins during a reset."""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
ap = argparse.ArgumentParser()
for o in ("qemu", "kernel", "dtb", "ko"): ap.add_argument("--" + o, required=True)
ap.add_argument("--nand"); ap.add_argument("--machine", default="en7523-gw040ns,pdidr=2"); ap.add_argument("--rounds", type=int, default=2)
ap.add_argument("--expect", choices=("off", "on"), default="off")
ap.add_argument("--fault", action="store_true", help="with --expect on: the module releases the pin itself, so the test must see it")
a = ap.parse_args(); a.one_port = True; bad = 0
if a.nand: a.machine += ",nand-image=" + a.nand
SPLAT = r"KASAN|BUG:|WARNING:|Oops|INFO: (possible|trying|suspicious|task)|Unable to handle|scheduling while atomic"


class G(hf.Guest):
    def setup(self, one_port):
        for _ in range(20):
            self.k += 1; self.buf = ""
            os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)): return
        raise SystemExit("FAIL: no shell on the console")


for n in range(a.rounds):
    g = G(a)
    try:
        b = open(a.ko, "rb").read(); g.sh("dmesg -n 1; rm -f /tmp/w.ko")
        for i in range(0, len(b), 48):
            g.sh("printf '%s' >> /tmp/w.ko" % "".join("\\x%02x" % c for c in b[i:i + 48]))
        t = g.sh("mv /tmp/w.ko /lib/modules/$(uname -r)/lasershut.ko; insmod lasershut%s; echo RC=$?; dmesg | tail -4; wc -c /lib/modules/*/lasershut.ko" % (" fault=1" if a.fault else ""))
        if "RC=0" not in t: raise SystemExit("FAIL: the module does not load: " + t)
        os.write(g.m, b"reboot\n")
        if not g.pump(90, lambda: "lasershut: DONE" in g.buf and "before=" in g.buf.split("DONE")[-1]):
            raise SystemExit("FAIL: no reset within 90 s: " + g.buf[-1500:])
        m = re.search(r"DONE off_seen=(\d) after=(\d+) laser=(\w+) longest_ns=(\d+) asked=([\d/]+) granted=([\d/]+)", g.buf)
        asked = [int(x) for x in m[5].split("/")]
        lit = int(m[2]) or m[3] == "ON" or any(int(x) for x in m[6].split("/"))
        why = [w for c, w in ((m[1] != "1", "the pin was never asserted"), (min(asked) < 10, "not everybody asked"),
                              (bool(lit) != (a.expect == "on"), "laser came on again" if lit else "laser stayed off, the control did not fail"),
                              (re.search(SPLAT, g.buf), "kernel complaint: " + "".join(re.findall(".*(?:%s).*" % SPLAT, g.buf)[:0]))) if c]
        print("  %s round %d: released %s times after shutdown, at reset %s, longest %s ns, asked %s, granted %s%s" % (
            "BAD " if why else "ok  ", n, m[2], m[3], m[4], m[5], m[6], "".join("; " + w for w in why)), flush=True)
        bad += bool(why)
    finally:
        g.p.kill(); g.p.wait()
print("RESULT %s expect=%s (MODEL-TESTED)" % ("FAIL" if bad else "PASS", a.expect)); sys.exit(bool(bad))
