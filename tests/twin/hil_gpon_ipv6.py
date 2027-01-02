#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""IPv6 between LAN and GPON through the PPE on the EN7523 QEMU twin, full image: IPv6 on
VLAN 226 without NAT, both directions, the client behind a bridge with an address of its own.

Every frame is compared with the one of the CPU path: tag, both MAC addresses, hop limit,
ports, content. The source address comes from a slot of the UPD memory (953-06), so the
bridge is given another one while flows are bound. Off by default is checked too.
Needs qemu-ppe-downstream.patch.

usage: as hil_gpon_flow.py"""
import argparse, os, re, socket, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf

ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand"):
    ap.add_argument("--" + o, required=True)
a = ap.parse_args(); a.one_port = True
errs = []
IP = [socket.inet_pton(socket.AF_INET6, x) for x in ("2001:db8:1::2", "2001:db8:9::1")]
BR, BR2, PEER = "02:00:00:00:06:01", "02:00:00:00:06:02", "02:00:00:00:06:99"
mac = lambda s: bytes.fromhex(s.replace(":", ""))


def ok(c, w):
    print("  %s %s" % ("ok  " if c else "FAIL", w), flush=True)
    if not c:
        errs.append(w)
    return c


def udp6(s, d, sp, dp, data):
    n = 8 + len(data); h = struct.pack("!4H", sp, dp, n, 0)
    c = hf.csum(s + d + struct.pack("!II", n, 17) + h + data + b"\0" * (n & 1)) or 0xffff
    return struct.pack("!IHBB", 6 << 28, n, 17, 64) + s + d + h[:6] + struct.pack("!H", c) + data


g, wan, olt, p, o5 = gf.bring_up(a)
up, rx, src = [], [], [mac(BR)]


def inet(m0, m1, f):
    """the Internet: answers UDP, not what else comes on IPv6"""
    if f[12:14] != b"\x81\0" or f[16:18] != b"\x86\xdd" or f[24] != 17:
        return False
    up.append((m0, f)); q = f[18:18 + 40 + struct.unpack("!H", f[22:24])[0]]
    r = f[6:12] + f[:6] + f[12:18] + udp6(q[24:40], q[8:24], 9000, struct.unpack("!H", q[40:42])[0], q[48:])
    wan.twin.sendall(struct.pack("<III", len(r), 257 << 14, 2 << 20 | 0x7fff) + r)
    return True


wan.other, old = inet, g.frame
g.frame = lambda f: rx.append(f) if f[12:14] == b"\x86\xdd" and f[:6] == hf.CMAC and f[20] == 17 else old(f)
lan = lambda: len(re.findall("PPE_TRACE lan-hit", g.trace()))
par = lambda n, v: "RC=0" in g.sh("echo %s > %s/%s; echo RC=$?" % (v, hf.P, n))


def shot(i=0, n=40):
    up.clear(); rx.clear()
    g.put((src[0] + hf.CMAC + b"\x86\xdd" + udp6(IP[0], IP[1], 45000, 9000, bytes([i & 255]) * n)).ljust(60, b"\0"))
    g.pump(1.0, lambda: rx)
    return (up[-1][1], rx[-1]) if up and rx else None


def bound():
    for i in range(30):
        u, d = g.hits(), lan(); s = shot(i)
        if g.hits() > u and lan() > d:
            return s
        g.pump(0.3)


try:
    g.sh("ip link add br6 type bridge; ip link set br6 address %s; ip link set lan1 master br6; ip link set br6 up; echo 1 > /proc/sys/net/ipv6/conf/all/forwarding; "
         "ip link add link eth1 name eth1.226 type vlan id 226; ip link set eth1.226 up; sleep 2" % BR)
    net = ("ip -6 addr add 2001:db8:1::1/64 dev br6 nodad; ip -6 addr add 2001:db8:2::1/64 dev eth1.226 nodad; "
           "ip -6 neigh replace 2001:db8:1::2 lladdr %s dev br6 nud permanent; ip -6 neigh replace 2001:db8:2::2 lladdr %s dev eth1.226 nud permanent; "
           "ip -6 route replace 2001:db8:9::/64 via 2001:db8:2::2" % (":".join("%02x" % b for b in hf.CMAC), PEER))
    g.sh(net)
    ft = ("nft flush ruleset; printf 'table inet t {\\n flowtable f { hook ingress priority 0; devices = { lan1, eth1 }; flags offload; }\\n "
          "chain c { type filter hook forward priority 0; meta l4proto udp flow add @f; }\\n }' | nft -f -; echo NFT=$?")
    ok("NFT=0" in g.sh(ft), "flowtable")
    cpu = shot(7)
    if not ok(cpu, "answer over the CPU path"):
        raise SystemExit(g.sh("ip -6 route; ip -6 neigh; ip -6 addr; nstat -as | grep Ip6; dmesg | tail"))
    for i in range(6): shot(i)
    st = g.stats(); ok(st["bound"] == 0 and not lan() and not g.hits(), "IPv6 is not offloaded without its bits")

    ok(par("en7523_offload", 15) and par("en7523_gpon_dir", 3), "switched on"); g.sh(ft)
    s = bound(); ok(s, "bound both ways")
    if s:
        bind_line = g.sh("grep 'etype=0101' /sys/kernel/debug/ppe/bind | head -n 1")
        m_ib2 = re.search(r"ib2=([0-9a-fA-F]{8})", bind_line)
        ok(bool(m_ib2) and (int(m_ib2.group(1), 16) & 0x1f) == 1,
           "IPv6 GPON upstream IB2_NBQ must equal T-CONT 1, got: %s" % bind_line.strip())
        s = shot(7)
        for k, w in enumerate(("up", "down")):
            ok(s and s[k] == cpu[k], "%s: the same frame as over the CPU path%s" % (w, "" if s and s[k] == cpu[k] else ": %s / %s" % (s and s[k].hex(), cpu[k].hex())))
        u, d = g.hits(), lan()
        ok(all(shot(i, 10 + 40 * i) for i in range(30)), "30 answers, 10 to 1170 bytes")
        ok(g.hits() - u == 30 and lan() - d == 30, "all through the PPE: %d up, %d down" % (g.hits() - u, lan() - d))
    # another source address towards the client; the client learns it as well
    g.sh("ip link set br6 address %s; sleep 1; %s" % (BR2, net)); src[0] = mac(BR2); g.sh(ft)
    s = bound(); ok(s and s[1][6:12] == mac(BR2), "new address of the bridge: the PPE sends with it (%s)" % (s and s[1][6:12].hex()))
    ok(par("en7523_offload", 3), "IPv6 switched off"); ok(par("en7523_hw_offload", 0), "HW NAT off, verified by the kernel")
    d = lan(); ok(shot(3) and lan() == d, "answers over the CPU path")
    st = g.stats(); ok(not st["fault"] and not st["orphan_bind"] and not st["bound"], "clean at the end")
finally:
    g.close(); olt.kill(); errs += hf.KLOG
    for e in hf.KLOG: print("  - " + e)
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
sys.exit(1 if errs else 0)
