#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Storm control of the LAN switch, end to end: the firmware programs it with its
own tool, frames come in from outside, the model of the switch meters them.

  hil_switch.py --qemu Q --kernel Image --dtb DTB --flow hil_flow.py [--case NAME ...]

MODEL-TESTED. What the real meter counts and where it sits needs the chip."""
import argparse, importlib.util, re, sys, time
p = argparse.ArgumentParser()
for x in "qemu kernel dtb flow".split(): p.add_argument("--" + x, required=True)
p.add_argument("--cli-order", action="store_true", help="negative control: the class bits are the other way round")
p.add_argument("--speed", type=int, default=1000); p.add_argument("--case", action="append")
a = p.parse_args(); a.one_port = False
s = importlib.util.spec_from_file_location("hf", a.flow); hf = importlib.util.module_from_spec(s); s.loader.exec_module(hf)
errs = []
def ok(c, w): print(("ok   " if c else "FAIL ") + w, flush=True); errs.extend([] if c else [w])
ex = ["-global", "en7523-eth.switch-link-speed=%d" % a.speed] + (["-global", "en7523-eth.switch-bsr-cli-order=on"] if a.cli_order else [])
class G(hf.Guest):
    def setup(self, one_port):                  # the network of the firmware stays: br-lan with lan1 to lan4
        self.srv, self.sent = "lan4", 0
        for _ in range(10):
            self.k += 1; self.buf = ""; hf.os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)): break
        self.sh("dmesg -n 1; /etc/init.d/network stop; sleep 2; ip link add br-lan type bridge; ip link set eth0 up; for i in 1 2 3 4; do ip link set lan$i master br-lan; ip link set lan$i up; done; ip link set br-lan up; sleep 4; export STORM_TRIAL=1")
g = G(a, ex)
PC, X = bytes.fromhex("020000000001"), bytes.fromhex("02000000ab02")
def prop(n):
    g.out.drops(); return g.out.qmp("qom-get", path=g.out.eth, property=n)
def regv(o): return g.out.rd(0x1fb58000 + o)
def flood(dst, n=600, size=1000, src=PC):
    """frames as fast as they go; how many did the switch drop?"""
    time.sleep(1.1); d = prop("switch-storm-drops")
    for i in range(n):
        g.put(dst + src + b"\x88\xb5" + b"z" * (size - 14))
        if i % 32 == 31: g.pump(0.002)
    g.pump(0.6); return prop("switch-storm-drops") - d
def router():
    m = bytes.fromhex(g.val("cat /sys/class/net/br-lan/address").replace(":", "")); assert len(m) == 6; return m
def rc(c, t=60): return int(re.search(r"RC=(\d+)", g.sh(c + "; echo RC=$?", t))[1])
BC, MC = b"\xff" * 6, bytes.fromhex("0100") + bytes.fromhex("5e010203")
BSR = 0x211c
def off():
    ok(regv(BSR) == 0 and flood(BC) == 0, "off by default: BSR 0, a flood passes")
    ok("state=off" in g.sh("gw040ns-storm status lan1"), "status says off")
    ok(regv(BSR + 0x100) == regv(BSR + 0x200) == regv(BSR + 0x300) == 0, "the other ports are untouched")
def bc():
    ok(rc("gw040ns-storm set lan1 bc 2mbit") == 0, "broadcast at 2 Mbit/s accepted")
    v = regv(BSR); ok(v == 0xc01f1f1f, "BSR=%08x read from outside is 31 x 64 kbit/s, broadcast only" % v)
    t = g.sh("gw040ns-storm status lan1"); ok("state=active" in t and "bc 1984kbit" in t, "status: active, 1984 kbit/s")
    n = flood(BC); ok(300 < n < 400, "of 600 broadcast frames of 1000 bytes %d dropped (248 kB/s pass)" % n)
    ok(flood(MC) == 0, "multicast is not limited"); ok(flood(X) == 0, "unknown unicast is not limited")
    gw = router()
    ok(flood(gw) == 0, "unicast to the router is not limited")
def uc():
    gw = router()
    ok(rc("gw040ns-storm set lan1 uc 1mbit") == 0, "unknown unicast at 1 Mbit/s accepted")
    ok(regv(BSR) >> 28 == 0x9, "only the unknown unicast bit"); n = flood(X); ok(n > 400, "unknown unicast: %d of 600 dropped" % n)
    ok(flood(gw) == 0, "the router's own address is known to the switch: not limited")
    ok(flood(BC) == 0, "broadcast is not limited")
    ok(rc("gw040ns-storm set lan1 bc,mc,uc 1mbit") == 0 and regv(BSR) >> 28 == 0xf, "all three classes share the meter")
    ok(rc("tc filter add dev lan1 ingress pref 49004 flower skip_sw dst_mac ff:ff:ff:ff:ff:ff action police rate 9mbit burst 64k conform-exceed drop/ok") != 0 and regv(BSR) >> 28 == 0xf, "a second rate for the one meter is refused")
def safe():
    """as shipped, without STORM_TRIAL. Holds with --cli-order too."""
    g.sh("unset STORM_TRIAL")
    for c in ("bc", "uc", "mc", "bc,mc", "xx"): ok(rc("gw040ns-storm set lan1 %s 2mbit" % c) != 0 and regv(BSR) == 0, "refused: %s alone" % c)
    g.sh("ip link set lan1 nomaster"); ok(rc("gw040ns-storm set lan1 bc,uc 2mbit") != 0 and regv(BSR) == 0, "refused: a port that is in no bridge")
    g.sh("ip link set lan1 master br-lan; sleep 3"); ok(rc("gw040ns-storm set lan1 bc,uc 2mbit") == 0 and regv(BSR) >> 28 == 0xd, "bc,uc accepted")
    gw = router(); ok(flood(gw) == 0, "a flood of unicast to the router passes"); a_, b_ = flood(BC), flood(X)
    ok(a_ > 300 and b_ > 300, "floods are cut: broadcast %d, unknown unicast %d of 600" % (a_, b_))
    arp = lambda dst=BC: dst + PC + b"\x08\x06" + bytes.fromhex("0001080006040001") + PC + bytes([192, 168, 1, 77]) + bytes(6) + bytes([192, 168, 1, 1])
    bootp = bytes.fromhex("01010600") + b"\x12\x34\x56\x78" + bytes(20) + PC + bytes(10 + 192) + bytes.fromhex("63825363350101ff")
    everyday = {"ARP request": arp().ljust(60, b"\0"), "unicast ARP": arp(gw).ljust(60, b"\0"),
                "DHCP discover": BC + PC + b"\x08\0" + hf.udp("0.0.0.0", "255.255.255.255", 68, 67, bootp),
                "PPPoE discovery": (BC + PC + bytes.fromhex("8863110900000004") + bytes(4)).ljust(60, b"\0"),
                "PPPoE session to the router": gw + PC + bytes.fromhex("886411000001") + b"\0\x52\0\x21" + bytes(80)}
    for n, f in everyday.items():
        time.sleep(1.1); d = prop("switch-storm-drops")
        for i in range(50): g.put(f); g.pump(0.01)
        ok(prop("switch-storm-drops") == d, "50 of '%s' in half a second pass" % n)
    g.sh("ip addr add 192.168.1.1/24 dev br-lan 2>/dev/null; true")
    def asks(wait):
        g.arps = 0; end = time.time() + wait
        while time.time() < end and not g.arps: g.put(arp().ljust(60, b"\0")); g.pump(0.2)
        return g.arps
    f0 = g.frame
    def frame(f):
        if f[:6] == PC and b"\x08\x06" in f[12:18]: g.arps += 1
        return f0(f)
    g.frame = frame; g.arps = 0
    ok(asks(5), "the router answers ARP"); flood(BC, 1500); ok(asks(5), "and does so again right after a storm on the same port")
    v = regv(BSR); g.sh("ip link set lan1 nomaster"); ok("state=fault" in g.sh("gw040ns-storm status lan1"), "status: a port taken out of the bridge is a fault")
    g.sh("ip link set lan1 master br-lan; export STORM_TRIAL=1")
def rollback():
    ok(rc("gw040ns-storm set lan1 bc 10mbit") == 0, "10 Mbit/s"); v = regv(BSR)
    for bad in ("bc 5gbit", "bc 1kbit", "xx 5mbit"):
        ok(rc("gw040ns-storm set lan1 " + bad) != 0 and regv(BSR) == v, "'%s' refused, BSR=%08x is back" % (bad, regv(BSR)))
    ok("state=active" in g.sh("gw040ns-storm status lan1"), "and reported active")
    for f, w in (("flower skip_sw l2_miss 1 dst_mac 01:00:00:00:00:00/01:00:00:00:00:00", "unknown multicast alone"),
                 ("protocol ip flower skip_sw dst_ip 10.0.0.1", "an IP address"), ("flower skip_sw src_mac 02:00:00:00:00:09", "a source address")):
        ok(rc("tc filter add dev lan1 ingress pref 49005 %s action police rate 1mbit burst 64k conform-exceed drop/ok" % f) != 0, "refused: " + w)
    ok(rc("gw040ns-storm set lan9 bc 1mbit") != 0 and rc("gw040ns-storm set eth0 bc 1mbit") != 0, "refused: not a LAN port")
    g.sh("(for i in 1 2 3 4 5 6; do gw040ns-storm set lan1 bc ${i}mbit & done; wait)")
    t = g.sh("gw040ns-storm status lan1"); ok("state=active" in t, "six writers at once: consistent afterwards")
    # the register changes behind the driver's back: must not be called active
    v = regv(BSR); g.out.wr(0x1fb58000 + BSR, 0); ok("state=fault" in g.sh("gw040ns-storm status lan1"), "a lost setting is a fault, not active")
    g.out.wr(0x1fb58000 + BSR, v)
    ok(rc("gw040ns-storm clear all") == 0 and regv(BSR) == 0, "clear: BSR is 0 again")
    g.out.wr(0x1fb58000 + BSR, 0x08000000)
    ok(rc("gw040ns-storm set lan1 bc 5mbit") == 0 and regv(BSR) & 1 << 27, "the unknown bit 27 is kept")
    ok(rc("gw040ns-storm clear lan1") == 0 and regv(BSR) == 0x08000000, "and the value found is put back"); g.out.wr(0x1fb58000 + BSR, 0)
def rates():
    """every change of the rate counts: the meter of the rule before must not live on"""
    bad = []
    for i in range(30):
        r, want = ((2, 0x1f), (10, 0x9c))[i % 2]
        if rc("gw040ns-storm set lan1 bc %dmbit" % r) or regv(BSR) & 0xff != want: bad.append((i, r, "%08x" % regv(BSR)))
    ok(not bad, "30 changes between 2 and 10 Mbit/s, wrong: %s" % bad[:4])
def link():
    ok(rc("gw040ns-storm set lan1 bc 2mbit") == 0, "set"); v = regv(BSR)
    g.sh("ip link set lan1 down; sleep 1; ip link set lan1 up; sleep 2; ip link set lan1 nomaster; ip link set lan1 master br-lan"); ok(regv(BSR) == v, "the setting survives link down and up")
    g.sh("/etc/init.d/network restart; sleep 8", 90); t = g.sh("gw040ns-storm status lan1")
    ok("state=active" in t or "state=off" in t, "with the network service up the status is true: " + re.search(r"state=\w+", t)[0])
def uci():
    ok(rc("uci set gw040ns_storm.@port[0].enabled=1; uci set gw040ns_storm.@port[0].rate=3mbit; uci commit gw040ns_storm; /etc/init.d/gw040ns-storm reload; sleep 2") == 0 and regv(BSR) >> 30 == 3, "from the configuration")
    g.sh("uci set gw040ns_storm.@port[0].enabled=0; uci commit gw040ns_storm; /etc/init.d/gw040ns-storm reload; sleep 2"); ok(regv(BSR) == 0, "and off again")
def fdb():
    print(g.sh("ip -br link; bridge fdb show 2>&1 | head -40; cat /sys/class/net/br-lan/address; dmesg | grep -i 'fdb\\|mt7530' | tail"))
def policer():
    ok(rc("tc filter add dev lan1 ingress pref 49009 matchall skip_sw action police rate 8mbit burst 32k conform-exceed drop/ok") == 0, "limiter for all traffic of a port")
    v = regv(0x1900); ok(v == 0x00fa87c0, "IRLCR=%08x: 250 x 32 kbit/s, 64 x 512 bytes" % v)
    d = prop("switch-policer-drops"); flood(X); ok(prop("switch-policer-drops") - d > 200, "a flood is cut")
    ok(rc("tc filter del dev lan1 ingress pref 49009") == 0 and regv(0x1900) == 0, "removed")
    ok(re.search(r"7ffc", g.sh("ethtool -d lan1 raw on | hexdump -v -e '2/4 \"%08x \" \"\\n\"' | head -1"), re.I), "registers for ethtool -d")
C = dict(off=off, bc=bc, uc=uc, rollback=rollback, rates=rates, link=link, uci=uci, policer=policer, fdb=fdb, safe=safe)
try:
    # the boot goes on behind the shell, and its last steps clear the storm control (S97)
    w = g.sh("i=0; q=0; while [ $i -lt 240 ] && [ $q -lt 8 ]; do i=$((i+1)); q=$((q+1)); ps w | grep -q '/etc/rc[.]d/S' && q=0; sleep 1; done; echo WAITED=$i QUIET=$q", 400)
    w = re.search(r"WAITED=(\d+) QUIET=(\d+)", w); ok(w[2] == "8", "the boot has finished (%s s)" % w[1])
    for n in a.case or [c for c in C if c != 'fdb']: print("--", n); C[n](); g.sh("gw040ns-storm clear all")
    g.klog(); ok(not hf.KLOG, "kernel log clean" + "".join(hf.KLOG)); hf.KLOG.clear()
except (SystemExit, AssertionError, TypeError, AttributeError) as e: ok(False, "aborted: %r %s" % (e, g.buf[-600:]))
finally: g.close()
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS")); sys.exit(bool(errs))
