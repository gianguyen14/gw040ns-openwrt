#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""With the ONU in O5 and its services set up on the EN7523 QEMU twin: a short loss of
signal that a Popup ends, then unload and load the GPON and Wi-Fi drivers, also while the
WAN interface goes up and down, and restart the network. The ONU must come back to O5 and
the kernel must have nothing to say. Worth most with a kernel that has lockdep, KASAN and
object debugging.

usage: hil_lifecycle.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND
MODEL-TESTED only."""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf, hil_gpon_flow as gp

# the split keeps the echo of the command from matching
RELOAD = "for i in 1 2 3; do rmmod %s && modprobe %s || echo BA''D; done"
GPON = RELOAD % ("airoha_xpon", "airoha-xpon")
APPLY = "; ip link set eth1 up; sleep 2; omcictl apply || echo BA''D; sleep 4"
# name, commands, does the ONU have to be in O5 afterwards?
STEPS = (
    ("GPON driver again, from O5", GPON + APPLY, True),
    ("WAN interface up and down", "for i in 1 2 3 4 5; do ip link set eth1 down && ip link set eth1 up || echo BA''D; done", True),
    ("GPON driver and WAN interface at once", "(for i in $(seq 15); do ip link set eth1 down; ip link set eth1 up; done) & " + GPON + "; wait" + APPLY, True),
    ("Wi-Fi driver again", RELOAD % ("mt7915e", "mt7915e"), True),
    # the real modprobe ignores options, insmod passes them on
    ("Wi-Fi driver with an option", "rmmod mt7915e && insmod mt7915e npu_enable=1 && grep -qx Y /sys/module/mt7915e/parameters/npu_enable || echo BA''D; "
     "rmmod mt7915e && modprobe mt7915e || echo BA''D", True),
    ("network and firewall", "for i in 1 2 3; do /etc/init.d/network restart; /etc/init.d/firewall restart >/dev/null 2>&1; sleep 4; done; ip link set eth1 up", True),
)


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "olt", "kernel", "dtb", "nand"):
        ap.add_argument("--" + o, required=True)
    a = ap.parse_args()
    a.one_port, errs = True, []
    g, wan, olt, p, o5 = gp.bring_up(a)
    try:
        # one line of the shell takes about 1000 characters
        g.sh("/etc/init.d/gw040ns-gpon stop; echo '%s' > /tmp/pat" % hf.COMPLAINT)
        # a short loss of signal: O5, O6, and with the Popup of the OLT back to O5 without
        # a new activation (950-45). Needs the OLT simulator of twin 2be00bb or later
        g.sh("echo popup-test > /dev/kmsg")
        gp.ctrl(p["ctrl"], "popup_loss"); g.pump(6)
        st = (g.val("dmesg | sed '1,/popup-test/d' | sed -n 's/.*GPON state -> O\\([0-9]\\).*/\\1/p' | tr '\\n' ' '") or "").split()
        print("  %-4s short loss of signal: %s" % ("ok" if st == ["6", "5"] else "FAIL", " ".join("O" + x for x in st)), flush=True)
        hf.expect(errs, st == ["6", "5"], "Popup: states %s, expected O6 O5" % st)
        for name, cmd, up in STEPS:
            out = g.sh("R=$( { %s; } 2>&1 ); echo \"$R\" | grep -x BA''D; echo LOG=$(dmesg | grep -cEf /tmp/pat)" % cmd, 400)
            why = "command failed" if "BAD" in out else "kernel log" if "LOG=0" not in out else ""
            if up and not why:
                # the simulated OLT activates an ONU after it has seen it dark
                gp.ctrl(p["ctrl"], "los"); g.pump(3); gp.ctrl(p["ctrl"], "restore")
                if not o5(110):
                    why = "not in O5: " + g.sh("omcictl status 2>&1 | head -8; dmesg | tail -12")[-1800:]
            print("  %-4s %s" % ("FAIL" if why else "ok", name), flush=True)
            hf.expect(errs, not why, "%s: %s" % (name, why))
    finally:
        g.close(); olt.kill()
    errs += hf.KLOG
    print("%s life cycle%s\nRESULT %s (MODEL-TESTED)" % (("FAIL", "".join("\n  - " + e for e in errs), "FAIL") if errs else ("PASS", "", "PASS")))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
