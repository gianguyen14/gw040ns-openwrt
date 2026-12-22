#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The WED driver inside the real kernel on the EN7523 QEMU twin: attach, TX and
TX-free rings, start, station flush, chip reset, detach, over and over, and the
memory afterwards. wed-selftest/ stands in for mt7915e.

Build the module against the kernel tree of the image first:
  make -C LINUX M=$PWD/tests/twin/wed-selftest ARCH=arm CROSS_COMPILE=... modules

usage: hil_wed.py --qemu QEMU --kernel Image --dtb DTB --nand NAND --ko wed_selftest.ko [--rounds N]
Needs qemu-ppe-learn.patch (both WEDs at their addresses). MODEL-TESTED only."""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from hil_overlay import Box


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "kernel", "dtb", "nand", "ko"):
        ap.add_argument("--" + o, required=True)
    ap.add_argument("--rounds", type=int, default=40)
    a = ap.parse_args()
    a.one_port, errs = True, []
    a.machine = "en7523-gw040ns,pdidr=2,hir=12,wed-base=0x1fa02000,nand-image=" + a.nand
    ok = lambda c, w: hf.expect(errs, c, w)
    g = Box(a)
    try:
        g.sh("dmesg -n 1; rmmod mt7915e; echo 1 > %s/en7523_wed; rm -f /tmp/w.ko" % hf.P)
        b = open(a.ko, "rb").read()
        for i in range(0, len(b), 48):          # the console is the only way in
            g.sh("printf '%s' >> /tmp/w.ko" % "".join("\\x%02x" % c for c in b[i:i + 48]))
        g.sh("mv /tmp/w.ko /lib/modules/$(uname -r)/wed_selftest.ko; insmod wed_selftest; echo RC=$?")
        ok("RC=0" in g.buf, "module not loaded: " + g.buf[-400:])
        free = lambda: int(g.val("echo 3 > /proc/sys/vm/drop_caches; awk '/MemAvail/{print $2}' /proc/meminfo"))
        run = "echo %d > /sys/module/wed_selftest/parameters/run; echo RC=$?"
        g.sh(run % 4, 300); ok("RC=0" in g.buf, "4 rounds: " + g.buf[-300:])
        m0 = free()
        g.sh(run % a.rounds, 900); ok("RC=0" in g.buf, "%d rounds: %s" % (a.rounds, g.buf[-300:]))
        m1 = free()
        print("  %d rounds, available memory %d -> %d kB" % (a.rounds, m0, m1))
        # one round uses 14 MiB of buffers
        ok(m0 - m1 < 14000, "memory lost")
        g.sh("rmmod wed_selftest; echo RC=$?"); ok("RC=0" in g.buf, "rmmod")
        ok(g.val("dmesg | grep -cE 'WARN|BUG|Oops|leaked on purpose'") == "0", "kernel log: " + g.sh("dmesg | grep -A20 -E 'WARN|BUG|Oops|leaked' | head -40"))
    finally:
        g.close()
    errs += hf.KLOG
    print("%s WED in the kernel%s\nRESULT %s (MODEL-TESTED)" % (("FAIL", "".join("\n  - " + e for e in errs), "FAIL")
                                                               if errs else ("PASS", "", "PASS")))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
