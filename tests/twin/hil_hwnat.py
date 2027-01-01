#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
""""Hardware flow offloading" of the firewall switches acceleration, in the full image on the
EN7523 QEMU twin, ONU in O5: the service of the image, procd and its trigger, fw4. The
configuration is changed the way rpcd does it for LuCI (commit, then the event). The waits are
cut to 0. No NPU firmware and no MT7916 here, so it is the HW NAT part. MODEL-TESTED only.

usage: hil_hwnat.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND"""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from hil_gpon_flow import bring_up

ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand"):
    ap.add_argument("--" + o, required=True)
ap.add_argument("--part", choices=("all", "switch", "again"), default="all", help="switch: the option; again: WED and NPU that stay")
ap.add_argument("--put", action="append", default=[], help="file of the overlay to replace in the running image first")
a = ap.parse_args(); a.one_port = True
errs = []
def ok(c, w):
    print("  %s %s" % ("ok  " if c else "FAIL", w), flush=True)
    if not c:
        errs.append(w); print(g.sh("logread | grep -E 'hwnat:|gw040ns-accel:|fw4|nft' | tail -12; fw4 -q reload; echo FW4=$?; fw4 print > /tmp/fp; nft -c -f /tmp/fp 2>&1 | head; nft list flowtables; ps w | grep -E '[f]w4|[g]w040ns'", 60))
g, wan, olt, p, o5 = bring_up(a, accel=False)
HW = "firewall.@defaults[0].flow_offloading_hw"
def box(v):
    g.sh("uci set %s=%d; uci commit firewall; ubus call service event '{\"type\":\"config.change\",\"data\":{\"package\":\"firewall\"}}'" % (HW, v), 60)
def state():
    return g.val("echo $(cat %s/en7523_hw_offload) $(uci get %s) $(uci -q get gw040ns_accel.main.auto || echo -) $(nft list flowtables | grep -c 'flags offload')" % (hf.P, HW))
def until(want, t=40):
    for _ in range(t):
        s = state()
        if s == want: break
        g.pump(2)
    return s
try:
    for f in a.put:
        raw = open(f, "rb").read(); n = f.split("/base-files")[1]; g.sh("rm -f /tmp/f")
        for i in range(0, len(raw), 480):
            g.sh("\n".join("printf '%s' >> /tmp/f" % "".join("\\%03o" % c for c in raw[j:j + 96]) for j in range(i, min(i + 480, len(raw)), 96)))
        ok("S=%d" % len(raw) in g.sh("cat /tmp/f > %s; echo S=$(wc -c < %s)" % (n, n)), "replaced " + n)
    if a.put: g.sh("/etc/init.d/gw040ns-hwnat start")
    # the twin has no optical alarms to read, and waits are for people
    g.sh("O=$(command -v omcictl); cp $O /tmp/omci.real; printf '#!/bin/sh\\n/tmp/omci.real \"$@\" | sed \"s/bosa-alarms:.*/bosa-alarms: 0/\"\\n' > /tmp/omcictl; chmod +x /tmp/omcictl; mount --bind /tmp/omcictl $O")
    ok("L=1" in g.sh("echo L=$(ls /etc/rc.d | grep -c S99gw040ns-hwnat)"), "the service is enabled in the image")
    s = state(); ok(s == "N 0 - 0", "a new firmware is off: " + s)
    ok(o5(), "O5")
    if a.part != "again":
        # with the long waits: what the firewall does while the kernel still says no
        box(1)
        for _ in range(10):
            s = state()
            if s.startswith("N 1 1"): break
            g.pump(1)
        # whether fw4 may set the flag depends on the devices that are up; the driver refuses each flow
        ok(s.startswith("N 1 1"), "asked for, not on yet: " + s)
        ok(g.stats()["running"] == 0 and g.stats()["bound"] == 0, "the PPE is off and has no flow")
        ok("F=1 S=1" in g.sh("echo F=$(nft list table inet fw4 | grep -c 'chain forward {') S=$(nft list flowtables | grep -c 'flowtable ft')"), "the firewall stands meanwhile, with software offload")
        box(0); s = until("N 0 0 0", 20); ok(s == "N 0 0 0", "taken back before it began: " + s)
        g.sh("sed -i 's/UNIT:-1/UNIT:-0/' /usr/sbin/gw040ns-hwnat")
        box(1); s = until("Y 1 1 1"); ok(s == "Y 1 1 1", "switched on in the firewall, HW NAT runs: " + s)
        for _ in range(20):
            t = g.sh("logread | grep gw040ns-hwnat | tail -5")
            if "on: HW NAT" in t: break
            g.pump(2)
        ok("on: HW NAT" in t, "and is kept")
        g.sh("uci set firewall.t=rule; uci set firewall.t.name=t; uci set firewall.t.src=lan; uci set firewall.t.proto=tcp; uci set firewall.t.dest_port=9; uci set firewall.t.target=DROP")
        box(1); g.pump(8); s = state(); ok(s == "Y 1 1 1", "another change of the firewall leaves it on: " + s)
        box(0); s = until("N 0 0 0"); ok(s == "N 0 0 0", "switched off in the firewall: " + s)
        ok("V=1" in g.sh("echo V=$(logread | grep -c 'disabled and verified' | sed 's/^[1-9].*/1/')"), "the kernel verified it")
        box(1); s = until("Y 1 1 1"); ok(s == "Y 1 1 1", "on again: the trigger survived: " + s)
        # quickly on, off, on, off: nothing that had begun may come through afterwards
        for v in (0, 1, 0, 1, 0):
            box(v); g.pump(1.5)
        s = until("N 0 0 0"); g.pump(25); s = state(); ok(s == "N 0 0 0", "five changes in a hurry end off, and stay off: " + s)
        ok("P=0" in g.sh("echo P=$(ps w | grep -c '[g]w040ns-hwnat run')"), "nothing of it still runs")
        box(1); s = until("Y 1 1 1"); ok(s == "Y 1 1 1", "and on once more: " + s)
        g.sh("touch /etc/gw040ns-hwnat.tried; ls /etc/rc.d/K01gw040ns-hwnat && /etc/init.d/gw040ns-hwnat shutdown", 60)
        ok("T=0" in g.sh("echo T=$(ls /etc | grep -c hwnat.tried)"), "a restart during the first minutes does not count as cut off")
        g.sh("/etc/init.d/gw040ns-hwnat start", 60); g.pump(10)  # the trigger went with it
        # taken away and put back while the first is still at work: the last wish counts
        box(0); g.pump(0.5); box(1); s = until("Y 1 1 1"); g.pump(15); s = state(); ok(s == "Y 1 1 1", "off and on again at once ends on: " + s)
    if a.part != "switch":
        # WED and NPU at work (only their status and switches, there is no Wi-Fi here): without the
        # tick they stay and get no flows, with the tick again they are used without a new start
        g.sh("sed -i 's/UNIT:-1/UNIT:-0/' /usr/sbin/gw040ns-hwnat"); box(0); s = until("N 0 0 0") if a.part == "all" else "-"; R = "/var/run/gw040ns-accel"; N = "/sys/kernel/debug/airoha_npu"
        ok("M=0" in g.sh("sed -i 's/600 \\* U/4/' /usr/sbin/gw040ns-hwnat; mount -t tmpfs none %s; echo M=$?" % N), "stand-in for the NPU status")
        g.sh("(i=1; while [ ! -e /tmp/npuend ]; do printf 'used 1\\nrunning 1\\ndead 0\\nband0_rx_packets %%d\\nband1_rx_packets %%d\\n' $i $i > /tmp/n1; cp /tmp/n1 %s/n; mv %s/n %s/status; i=$((i + 1)); sleep 1; done) > /dev/null 2>&1 &" % (N, N, N))
        fw = "/lib/firmware/airoha/en7523_npu_"
        g.sh("mkdir -p %s /lib/firmware/airoha; touch %s/set.wed %s/set.npu; echo 1 > %s/en7523_wed; for f in rv32 data; do [ -s %s$f.bin ] || echo x > %s$f.bin; done" % (R, R, R, hf.P, fw, fw))
        wed = lambda: g.val("echo $(cat %s/en7523_wed) $(ls %s | grep -cE 'set.(wed|npu)$') $(ls %s | grep -c 'set.wdma')" % (hf.P, R, R))
        for i in (1, 2):
            box(1); s = until("Y 1 1 1") + ", " + wed(); ok(s == "Y 1 1 1, 2 2 1", "tick %d: HW NAT with WED and NPU that still run: %s" % (i, s))
            g.pump(8); box(0); s = until("N 0 0 0"); g.pump(4); s += ", " + wed(); ok(s == "N 0 0 0, 1 2 0", "tick away %d: HW NAT off, WED and NPU stay: %s" % (i, s))
        g.sh("touch /tmp/npuend; gw040ns-accel disable; sleep 2; umount %s" % N, 90); s = wed(); ok(s == "0 0 0", "'disable' takes them out: " + s)
        box(1); s = until("Y 1 1 1"); ok(s == "Y 1 1 1", "on without them: " + s)
    if a.part != "again":
        # a boot: the option is taken back first, then the service starts by itself
        g.sh("/etc/init.d/gw040ns-hwnat stop", 90); s = until("N 0 1 0"); ok(s == "N 0 1 0", "stopped as for a boot, the wish stays: " + s)
        g.sh("/etc/init.d/gw040ns-accel start; /etc/init.d/gw040ns-hwnat start", 60); s = until("Y 1 1 1"); ok(s == "Y 1 1 1", "starts by itself and shows in the firewall: " + s)
        g.sh("gw040ns-accel disable", 90); s = until("N 0 0 0"); ok(s == "N 0 0 0", "'disable' by hand also ends the wish: " + s)
finally:
    g.close(); olt.kill(); errs += hf.KLOG
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS")); [print("  - " + e) for e in errs]
sys.exit(1 if errs else 0)
