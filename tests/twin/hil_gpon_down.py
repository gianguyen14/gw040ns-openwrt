#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""HW NAT from GPON to the LAN (en7523_gpon_dir bit 1) on the EN7523 QEMU twin, full image.

The downstream direction of a PPPoE connection on VLAN 226 is bound in the PPE. Checked:
the client gets the same frame, byte for byte, from the PPE and from the CPU path; a packet
with the same addresses and ports binds nothing when it comes with another VLAN, with
none, or from the LAN; the direction can be taken away at any time and leaving O5 or ending
the PPPoE session stops both directions.

Needs qemu-ppe-downstream.patch and the OLT simulator. MODEL-TESTED only.

usage: hil_gpon_down.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND"""
import argparse, os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "olt", "kernel", "dtb", "nand"):
        ap.add_argument("--" + o, required=True)
    a = ap.parse_args(); a.one_port = True
    errs = []

    def ok(c, w):
        print("  %s %s" % ("ok  " if c else "FAIL", w), flush=True)
        if not c:
            errs.append(w)

    bad = lambda c, w: c or ok(False, w)
    g, wan, olt, p, o5 = gf.bring_up(a)
    lan_hits = lambda: len(re.findall("PPE_TRACE lan-hit", g.trace()))
    par = lambda n, v: "RC=0" in g.sh("echo %s > %s/%s; echo RC=$?" % (v, hf.P, n))
    dmac = []

    def down(vlan, n=1):
        """a packet of the remote host for the flow, on VLAN (None: untagged)"""
        f = dmac[0]
        f = f[6:12] + f[:6] + (f[12:14] + struct.pack("!H", vlan) if vlan else b"") + f[16:22]
        q = hf.udp(gf.REMOTE, gf.WAN, 9000, sport[0], b"x" * 40)
        f += struct.pack("!H", len(q) + 2) + b"\0\x21" + q
        for _ in range(n):
            wan.twin.sendall(struct.pack("<III", len(f), 257 << 14, 2 << 20 | 0x7fff) + f); g.pump(0.1)

    def shot(i=0, n=40):
        """one request and its answer: the whole frame the client got, or None"""
        wan.seen.clear(); g.rx.clear()
        g.send(hf.CMAC, hf.udp(hf.CIP, gf.REMOTE, 45000, 9000, bytes([i & 255]) * n))
        g.pump(1.0, lambda: any(f[:6] == hf.CMAC and f[23] == 17 for f in g.rx))
        return next((f for f in g.rx if f[:6] == hf.CMAC and f[23] == 17), None)

    def bound(want=1):
        for i in range(30):
            h = lan_hits(); f = shot(i)
            if lan_hits() > h:
                return f
            g.pump(0.3)

    try:
        ok(not par("en7523_gpon_dir", 4), "direction 4 is refused")
        gf.session(g, bad)
        cpu = shot(7)
        ok(cpu, "answer over the CPU path")
        g.pump(1); st = g.stats()
        ok(st["gpon_down_prepared"] == 0 and st["bound_gpon_downstream"] == 0, "default: downstream is not offloaded")

        # new flows, now also downstream, and no answers: only what this test sends
        ok(par("en7523_gpon_dir", 3), "both directions switched on")
        gf.session(g, bad, dial=False); wan.reply = False
        for i in range(10):
            shot(i)
            if g.stats()["gpon_down_prepared"]:
                break
        ok(g.stats()["gpon_down_prepared"] >= 1, "a downstream flow was prepared")
        dmac.append(wan.seen[-1][2]); sport = [struct.unpack("!H", wan.seen[-1][2][46:48])[0]]
        down(227, 6); down(None, 6)
        q = hf.udp(gf.REMOTE, gf.WAN, 9000, sport[0], b"x" * 40)
        for _ in range(6):
            g.send(hf.CMAC, q); g.pump(0.1)
        st = g.stats()
        ok(st["ingress_mismatch"] >= 3 and st["bound_gpon_downstream"] == 0 and not lan_hits(),
           "VLAN 227, untagged and from the LAN: nothing bound (mismatch=%d)" % st["ingress_mismatch"])

        wan.reply = True
        ok(bound(), "the downstream flow is bound")
        f = shot(7)
        ok(f and cpu and f == cpu, "the same frame from the PPE and the CPU path" + ("" if f == cpu else ": %s / %s" % (f and f.hex(), cpu and cpu.hex())))
        h, u = lan_hits(), g.hits()
        ok(all(shot(i, 10 + 37 * i) for i in range(30)), "30 answers, 10 to 1083 bytes")
        ok(lan_hits() - h == 30 and g.hits() - u == 30, "all of them in the PPE, both ways (%d up, %d down)" % (g.hits() - u, lan_hits() - h))
        st = g.stats()
        ok(st["bound_gpon_downstream"] == 1 and st["bound_gpon_upstream"] == 1 and st["bound"] == 2, "counters: up 1, down 1")

        ok(par("en7523_gpon_dir", 1), "downstream switched off")
        h = lan_hits(); r = [shot(i) for i in range(12)]
        ok(all(r) and lan_hits() == h, "all answers over the CPU path now")
        st = g.stats(); ok(st["bound_gpon_downstream"] == 0 and st["fault"] == 0, "no downstream entry left")
        ok(par("en7523_gpon_dir", 3) and bound(), "and on again: the same flow is bound again")

        q = g.stats()["quiesce_events"]
        gf.ctrl(p["ctrl"], "los"); g.pump(2)
        ok(g.stats()["quiesce_events"] > q, "leaving O5 stops the PPE")
        h = lan_hits(); down(226, 5); ok(lan_hits() == h, "nothing forwarded without O5")
        gf.ctrl(p["ctrl"], "restore"); ok(o5(), "O5 again")
        ok(bound(), "bound again after O5")

        # an egress map: the CPU path sends with PCP 5 and the PPE cannot
        if "olt_mapper" in a.olt:
            gem = lambda cpu=False: wan.seen[-1][0] >> (14 if cpu else 16) & 0xffff     # the model puts it elsewhere for the PPE
            shot(1); ok(gem() == 257, "802.1p mapper, priority 0: GEM %d" % gem())
            def emap(prio):
                g.sh("ip link set eth1.226 type vlan egress-qos-map 0:%d 2>/dev/null || vconfig set_egress_map eth1.226 0 %d" % (prio, prio))
                return "M=1" in g.sh("echo M=$(grep -c 'EGRESS.*0:%d' /proc/net/vlan/eth1.226)" % prio)
            ok(emap(5), "egress map 0:5 set")
            ok(par("en7523_gpon_dir", 1) and par("en7523_gpon_dir", 3), "table emptied")
            gf.session(g, bad, dial=False); x = g.stats(); r = [shot(i) for i in range(12)]; st = g.stats()
            ok(all(r) and not st["bound"], "with the map every answer comes over the CPU path")
            ok(gem(True) == 300, "and the CPU path uses the GEM port of priority 5: GEM %d" % gem(True))
            ok(st["gpon_pcp_reject"] > x["gpon_pcp_reject"] and st["gpon_down_reject"] > x["gpon_down_reject"], "both directions refused and counted")
            ok(emap(0), "map removed"); gf.session(g, bad, dial=False)
            ok(bound() and shot(2) and gem() == 257, "bound again, GEM %d" % gem())

        g.sh("killall pppd; sleep 2"); h = lan_hits(); down(226, 5)
        ok(lan_hits() == h, "nothing forwarded after the PPPoE session")
        ok(par("en7523_hw_offload", 0), "HW NAT off, verified by the kernel")
        st = g.stats(); ok(not st["fault"] and not st["orphan_bind"] and not st["bound"], "clean at the end")
    finally:
        g.close(); olt.kill(); errs += hf.KLOG
        for e in hf.KLOG: print("  - " + e)
    print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
