#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""What somebody does who can only reach the modem over Wi-Fi: gw040ns-wifi-check with the
network and firewall of the image, on the EN7523 QEMU twin. Simulated access points
(mac80211_hwsim) in br-lan, a client that downloads all the time, PPPoE over GPON.

usage: as hil_wifi_ppe.py, without --split and --ap. MODEL-TESTED only, says nothing about speed."""
import argparse, gzip, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf

ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand", "hwsim", "like", "wsta"):
    ap.add_argument("--" + o, required=True)
a = ap.parse_args(); a.one_port = True
errs = []


def ok(c, w):
    print("  %s %s" % ("ok  " if c else "FAIL", w), flush=True)
    if not c:
        errs.append(w)
    return c


def push(path, to):
    raw = open(path, "rb").read(); b = gzip.compress(raw); g.sh("rm -f %s %s.gz" % (to, to))
    for i in range(0, len(b), 768):         # several lines at a time
        g.sh("\n".join("printf '%s' >> %s.gz" % ("".join("\\%03o" % c for c in b[j:j + 96]), to) for j in range(i, min(i + 768, len(b)), 96)))
    ok("S=%d" % len(raw) in g.sh("gunzip %s.gz; echo S=$(wc -c < %s)" % (to, to)), "copied " + os.path.basename(path))


def load(secs):
    g.sh("(/tmp/wsta in $S /tmp/wsta load %d %s 9000 > /tmp/load 2>&1 &)" % (secs, gf.REMOTE))


def loaded(what):
    for _ in range(60):
        m = re.search(r"GOOD=(\d+) BAD=(\d+) LOST=(\d+)", g.sh("cat /tmp/load"))
        if m:
            break
        g.pump(1)
    n = [int(x) for x in m.groups()] if m else [0, 0, 0]
    ok(n[0] > 200 and not n[1] and n[2] * 50 <= n[0], "%s: %d answers right, %d wrong, %d lost" % (what, *n))


g, wan, olt, p, o5 = gf.bring_up(a, accel=False)
try:
    for c in ("uci set network.lan.ipaddr=192.168.50.1; uci set network.lan.netmask=255.255.255.0",
              "uci set network.wan=interface; uci set network.wan.proto=pppoe; uci set network.wan.device=eth1.226",
              "uci set network.wan.username=twin; uci set network.wan.password=twin; uci set network.wan.ipv6=0",
              "uci commit network; /etc/init.d/network restart",
              # the twin has no optical alarms to read
              "printf '#!/bin/sh\\n/usr/sbin/omcictl \"$@\" | sed \"s/bosa-alarms:.*/bosa-alarms: 0/\"\\n' > /tmp/omcictl; "
              "[ -x /usr/sbin/omcictl ] || sed -i \"s,/usr/sbin/omcictl,$(command -v omcictl),\" /tmp/omcictl; chmod +x /tmp/omcictl"):
        g.sh(c)
    push(a.wsta, "/tmp/wsta"); push(a.hwsim, "/tmp/hwsim.ko"); push(a.like, "/tmp/like.ko")
    g.sh("chmod +x /tmp/wsta; for m in cfg80211 mac80211; do modprobe $m; done; insmod /tmp/hwsim.ko radios=2; insmod /tmp/like.ko; sleep 2")
    phys = re.findall(r"phy\d+", g.sh("ls -1 /sys/class/ieee80211").split("\n", 1)[1])
    g.sh("wifi down; killall hostapd wpad wpa_supplicant; sleep 1; for i in $(iw dev | awk '$1==\"Interface\"{print $2}'); do iw dev $i del; done")
    g.sh("iw phy %s interface add ap0 type __ap; printf 'interface=ap0\\nbridge=br-lan\\nssid=twin0\\nhw_mode=g\\nchannel=1\\n' > /tmp/h0; hostapd -B /tmp/h0" % phys[0])
    g.sh("(/tmp/wsta hold > /tmp/pid &) ; sleep 1; S=$(sed -n 's/PID=//p' /tmp/pid); iw phy %s interface add wsta type managed; iw phy %s set netns $S" % (phys[1], phys[1]))
    g.sh("N='/tmp/wsta in '$S; $N ip link set lo up; $N ip link set wsta up; $N ip addr add 192.168.50.3/24 dev wsta; $N ip route add default via 192.168.50.1")
    for n in range(1, 6):       # like a real client: scan again when the access point was not heard
        t = g.sh("$N iw dev wsta disconnect; $N iw dev wsta connect -w twin0; sleep 1", 40)
        if "twin0" in g.sh("$N iw dev wsta link"):
            break
        print("  note: try %d to join: %s" % (n, " ".join(t.split())[-160:]))
    for _ in range(40):
        if "UP=1" in g.sh("echo UP=$(ip -4 addr show pppoe-wan 2>/dev/null | grep -c %s)" % gf.WAN):
            break
        g.pump(2)
    ok(o5() and "twin0" in g.sh("$N iw dev wsta link"), "O5, and the client is associated")
    ok("B=1" in g.sh("echo B=$(ls /sys/class/net/br-lan/brif | grep -c ap0)"), "the access point is in br-lan")
    load(5); g.pump(5); loaded("software")

    ENV = "GW040NS_ACCEL_OMCICTL=/tmp/omcictl "
    load(75); g.sh("(%s gw040ns-wifi-check 15 > /tmp/check 2>&1; echo RC=$? >> /tmp/check) &" % ENV)
    for _ in range(70):
        t = g.sh("cat /tmp/check")
        if re.search(r"^RC=\d", t, re.M):
            break
        g.pump(2)
    print("\n".join("      | " + l.strip() for l in t.split("\n")[1:-2]))
    ok("RESULT: PASS" in t and re.search(r"^RC=0", t, re.M), "gw040ns-wifi-check: PASS")
    ok(len(re.findall("PPE_TRACE cpu-hit", g.trace())) > 100, "the PPE handed packets to the CPU port: %d" % len(re.findall("PPE_TRACE cpu-hit", g.trace())))
    loaded("the client, through all of it")
    st = g.stats()
    ok(st["running"] == 0 and not st["bound"] and not st["fault"] and not st["orphan_bind"], "HW NAT is off again, nothing bound")
    ok("W=0" in g.sh("echo W=$(cat /sys/module/airoha_eth/parameters/en7523_wifi_cpu)") and "D=1" in g.sh("echo D=$(cat /sys/module/airoha_eth/parameters/en7523_gpon_dir)"), "both switches are back at their defaults")
    load(5); g.pump(5); loaded("software again")
finally:
    g.close(); olt.kill(); errs += hf.KLOG
    for e in hf.KLOG: print("  - " + e)
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
sys.exit(1 if errs else 0)
