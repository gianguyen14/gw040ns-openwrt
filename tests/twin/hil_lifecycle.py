#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Load and unload the GPON and Wi-Fi drivers on the EN7523 QEMU twin, also while the
WAN interface goes up and down, and restart the network. The kernel must have nothing to
say. Worth most with a kernel that has lockdep and object debugging.

usage: hil_lifecycle.py --qemu QEMU --kernel Image --dtb DTB --nand NAND
MODEL-TESTED only."""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from hil_overlay import Box

# the split keeps the echo of the command from matching
RELOAD = "for i in 1 2 3; do rmmod %s && modprobe %s || echo BA''D; done"
STEPS = (
    ("WAN interface up and down", "for i in 1 2 3 4 5; do ip link set eth1 up && ip link set eth1 down || echo BA''D; done"),
    ("GPON driver again", "/etc/init.d/gw040ns-gpon stop; /etc/init.d/gw040ns-gpon-guard stop; " + RELOAD % ("airoha_xpon", "airoha-xpon")),
    ("both at once", "(for i in $(seq 15); do ip link set eth1 up; ip link set eth1 down; done) & " + RELOAD % ("airoha_xpon", "airoha-xpon") + "; wait"),
    ("Wi-Fi driver again", RELOAD % ("mt7915e", "mt7915e")),
    ("network and firewall", "for i in 1 2 3; do /etc/init.d/network restart; /etc/init.d/firewall restart >/dev/null 2>&1; sleep 4; done"),
    ("still there", "ip link show eth1 >/dev/null && lsmod | grep -q ^airoha_xpon && lsmod | grep -q ^mt7915e || echo BA''D"),
)


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "kernel", "dtb", "nand"):
        ap.add_argument("--" + o, required=True)
    a = ap.parse_args()
    a.one_port, errs = True, []
    a.machine = "en7523-gw040ns,pdidr=2,hir=12,nand-image=" + a.nand
    g = Box(a)
    g.sh("dmesg -n 1")
    try:
        for name, cmd in STEPS:
            out = g.sh("R=$( { %s; } 2>&1 ); echo \"$R\" | grep -x BA''D; dmesg | grep -cE '%s' | sed 's/^/LOG=/'" % (cmd, hf.COMPLAINT), 300)
            bad = "BAD" in out or "LOG=0" not in out
            print("  %-4s %s" % ("FAIL" if bad else "ok", name), flush=True)
            if bad:
                print(out[-700:])
            hf.expect(errs, not bad, name)
    finally:
        g.close()
    errs += hf.KLOG
    print("%s life cycle%s\nRESULT %s (MODEL-TESTED)" % (("FAIL", "".join("\n  - " + e for e in errs), "FAIL") if errs else ("PASS", "", "PASS")))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
