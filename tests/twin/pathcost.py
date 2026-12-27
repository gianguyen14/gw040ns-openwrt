#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""What one packet costs on the software path: instructions and register accesses,
counted by the QEMU plugin pathcost.c while the real firmware routes packets.

  pathcost.py --qemu Q --kernel Image --dtb DTB --map System.map --flow hil_flow.py --plugin SO

MODEL-TESTED: the counts belong to the compiled code. They say nothing about
packets per second on the chip: no caches, no DMA cost, no timing. How many
packets one interrupt covers is a choice of the emulator, so bursts are reported
next to single packets."""
import argparse, bisect, collections, importlib.util, json, mmap, os, statistics, struct, sys, tempfile
CHUNKS = 9
N, D = 4 << 20, 64 << 10

p = argparse.ArgumentParser()
for x in "qemu kernel dtb map flow plugin".split():
    p.add_argument("--" + x, required=True)
p.add_argument("--json"); p.add_argument("--count", type=int, default=2304); p.add_argument("--top", type=int, default=30)
p.add_argument("--size", type=int, nargs="+", default=[22, 1000]); p.add_argument("--burst", type=int, nargs="+", default=[1, 32])
a = p.parse_args()
s = importlib.util.spec_from_file_location("hf", a.flow); hf = importlib.util.module_from_spec(s); s.loader.exec_module(hf)
syms = sorted((int(l.split()[0], 16), l.split()[2]) for l in open(a.map) if l.split()[1] in "tTwW")
addr = [x[0] for x in syms]

class Cnt:
    def __init__(s, f):
        s.f = open(f, "rb"); s.m = mmap.mmap(s.f.fileno(), 0, access=mmap.ACCESS_READ)
    def get(s):
        return memoryview(bytes(s.m)).cast("Q")

def diff(x, y):
    import array
    r = {}
    for i, (lo, n) in enumerate(((0, N), (N, N), (2 * N, N), (3 * N, 1), (3 * N + 1, D), (3 * N + 1 + D, D))):
        c = collections.Counter()
        u, v = x[lo:lo + n], y[lo:lo + n]
        for b in range(0, n, 4096):             # most blocks do not change
            if u[b:b + 4096] != v[b:b + 4096]:
                for k in range(b, min(b + 4096, n)):
                    if u[k] != v[k]: c[k] = v[k] - u[k]
        r[("ins", "rd", "wr", "other", "drd", "dwr")[i]] = c
    return r

def fn(k):
    i = bisect.bisect(addr, 0xc0000000 + 4 * k) - 1
    return syms[i][1] if i >= 0 else "?"

out = tempfile.mktemp(); a.one_port = False
g = hf.Guest(a, ("-plugin", "%s,out=%s" % (a.plugin, out)))
res = {}
try:
    c = Cnt(out)
    g.sh(hf.RULES.replace("DEVS", "lan1, " + g.srv).replace("flags offload; ", "")); g.arp()
    assert g.val("cat %s/en7523_hw_offload" % hf.P) in ("0", "N"), "HW NAT is on"
    for i, mode in enumerate(("nat", "nat+flowtable")):
        if i == 0:
            g.sh("nft delete rule inet t c_forward handle $(nft -a list chain inet t c_forward | sed -n 's/.*flow add.*handle //p')")
        else:
            g.sh("nft add rule inet t c_forward meta l4proto { tcp, udp } flow add @f")
        k = hf.Conn(g, "udp", 4000 + i)
        for _ in range(4): assert k.up() and k.down(), "no path"
        g.pump(3)
        for size in a.size:
            for burst in a.burst:
                pkt = hf.udp(hf.CIP, hf.SIP, k.sp, k.dp, b"x" * size); lost = 0; fs = []; ms = []
                n = max(a.count // CHUNKS // burst, 1) * burst
                for _ in range(CHUNKS):
                    x = c.get()
                    for _ in range(n // burst):
                        g.rx.clear()
                        for _ in range(burst): g.send(hf.CMAC, pkt)
                        if not g.pump(1.0, lambda: len(g.rx) >= burst): lost += burst - len(g.rx)
                    d = diff(x, c.get()); f = collections.Counter(); m = collections.Counter()
                    for q, v in d["ins"].items(): f[fn(q)] += v / n
                    for kind in ("rd", "wr"):
                        for q, v in d[kind].items(): m[kind + " " + fn(q)] += v / n
                    fs.append(f); ms.append(m)
                # the median of the pieces for each function: other processes of the guest
                # that ran meanwhile are in a few of the pieces only
                med = lambda l: {q: statistics.median(z[q] for z in l) for q in set().union(*l)}
                f, m = med(fs), med(ms); spin = sum(v for q, v in f.items() if "spin_lock" in q)
                r = dict(lost=lost, packets=n * CHUNKS, ins=round(sum(f.values()) - spin), spin=round(spin),
                         rd=round(sum(v for q, v in m.items() if q[:2] == "rd"), 2), wr=round(sum(v for q, v in m.items() if q[:2] == "wr"), 2),
                         top={q: round(v, 1) for q, v in sorted(f.items(), key=lambda z: -z[1])[:a.top]}, io={q: round(v, 3) for q, v in sorted(m.items(), key=lambda z: -z[1]) if v})
                name = "%s size=%d burst=%d" % (mode, size + 42, burst); res[name] = r
                print("== %s: %d instructions (and %d in spin locks), %.2f register reads, %.2f writes per packet (lost %d)" % (name, r["ins"], spin, r["rd"], r["wr"], lost), flush=True)
finally:
    g.close(); os.unlink(out)
if a.json: json.dump(res, open(a.json, "w"), indent=1)
