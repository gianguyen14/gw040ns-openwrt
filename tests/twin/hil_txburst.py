#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Is the hardware told about every packet when a burst ends badly, and does the RX ring
stay whole when pages run out? txburst/ is a module that does the first from inside.

  tx     eth0: bursts that end with a packet the driver drops, a full ring, 6 threads
  gpon   the same on the GPON port, with other rings and unknown VLANs (--olt)
  rx     the page allocator fails for a while, over and over, under traffic (--map)

--slow N  all time limits times N, for a kernel with KASAN and lockdep
usage: hil_txburst.py --qemu Q --kernel Image --dtb DTB --ko txburst.ko CASE [--olt olt_sim.py --nand NAND] [--map System.map]
MODEL-TESTED only."""
import argparse, os, random, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf
ap = argparse.ArgumentParser(); ap.add_argument("case", choices=("tx", "gpon", "rx"))
for o in ("qemu", "kernel", "dtb", "ko"): ap.add_argument("--" + o, required=True)
ap.add_argument("--olt"); ap.add_argument("--nand"); ap.add_argument("--map"); ap.add_argument("--slow", type=float, default=1)
ap.add_argument("--cycles", type=int, default=25)
a = ap.parse_args(); a.one_port = a.case != "rx"; errs = []
pump0 = hf.Guest.pump
hf.Guest.pump = lambda s, t, until=None: pump0(s, t * a.slow if until else t, until)
ok = lambda c, w: (print("  %s %s" % ("ok  " if c else "BAD ", w), flush=True), errs.extend([] if c else [w]))
SPLAT = r"KASAN|BUG:|WARNING:|Oops|INFO: (possible|trying|suspicious|task)|DMA-API: [^pd]|DMA-API: device|Unable to handle|page_pool.*stalled"


def load(g):
    b = open(a.ko, "rb").read(); g.sh("dmesg -n 1; rm -f /tmp/w.ko")
    for i in range(0, len(b), 48):              # the console is the only way in
        g.sh("printf '%s' >> /tmp/w.ko" % "".join("\\x%02x" % c for c in b[i:i + 48]))
    g.sh("mv /tmp/w.ko /lib/modules/$(uname -r)/txburst.ko; insmod txburst; echo RC=$?"); ok("RC=0" in g.buf, "module loaded")


def rings(g, what):
    l = [dict((k, int(v)) for k, v in re.findall(r"(\w+)=(\d+)", x)) for x in re.findall(r"qdma\d rx\d+ .*", g.sh("cat /sys/module/txburst/parameters/rings"))]
    good = l and all(x["queued"] == x["posted"] == x["ndesc"] - 1 and not x["bad"] and not x["overlap"] for x in l)
    print("    %s: %s" % (what, "; ".join("%(posted)d of %(ndesc)d posted, bad %(bad)d, overlap %(overlap)d, %(pages)d pages, %(under)d under a descriptor, %(idle)d idle" % x for x in l)))
    ok(good, what + ": every descriptor posted once, with its own buffer")
    # a page holds two buffers, so a ring can sit on up to twice the pages without a leak
    return [x["pages"] - x["under"] - x["idle"] for x in l]


def splats(g):
    t = g.sh("dmesg | grep -E '%s' | grep -v 'overflow.*of device mask\\|dma_direct_map\\|dma_map_phys' | head -8; echo; dmesg | grep -A25 -E '%s' | head -60" % (SPLAT, SPLAT))
    first = [x for x in t.split("dmesg")[0].splitlines()]
    n = [x for x in re.findall(r"^\[.*", t, re.M) if re.search(SPLAT, x)]
    # the packet that cannot be mapped is ours: one warning of the DMA core is right
    n = [x for x in n if not re.search(r"kernel/dma/(direct|mapping|debug)", x)]
    ok(not n, "kernel log" + (": " + t[-4000:] if n else " clean"))


olt = None
if a.case == "gpon":
    g, wan, olt, p, o5 = gf.bring_up(a, accel=False)
else:
    g = hf.Guest(a)
try:
    load(g)
    base = rings(g, "before")
    if a.case == "rx":
        fn = next(int(l.split()[0], 16) for l in open(a.map) if l.split()[2] == "page_pool_alloc_frag_netmem")
        pa = 0x80000000 + fn - 0xc0000000; code = [g.out.rd(pa + 4 * i) for i in range(2)]
        def patch(words):                       # with the CPUs stopped: never half of it
            g.out.qmp("stop")
            for i, w in enumerate(words): g.out.wr(pa + 4 * i, w)
            g.out.qmp("cont")
        def flood(n):
            for i in range(n):
                g.put(b"\xff" * 6 + hf.CMAC + b"\x88\xb5" + b"z" * random.choice((46, 500, 1486)))
                if i % 32 == 31: g.pump(0.01)
        random.seed(7); dry = 0
        for c in range(a.cycles):
            patch((0xe3a00000, 0xe12fff1e)); flood(random.choice((3, 200, 900, 1300))); g.pump(random.random() / 2)
            x, d = g.out.rd(0x1fb54208), g.out.rd(0x1fb5420c); dry += (d + 1) % 1024 == x
            patch(code); flood(random.choice((0, 5, 100)))
        g.pump(3 * a.slow); ok(dry >= 3, "the ring was dry in %d of %d cycles" % (dry, a.cycles))
        g.gw.clear()
        try: g.arp(); ok(True, "the LAN answers")
        except SystemExit: ok(False, "the LAN does not answer any more")
        g.pump(3 * a.slow); d = rings(g, "after"); ok(d and min(d) >= 0 and max(d) <= 8, "pages that are neither under a descriptor nor idle, before %s, after %s" % (base, d))
    else:
        dev = "eth1 all 226" if a.case == "gpon" else "eth0 all"
        g.sh("dmesg -c > /dev/null; echo %s > /sys/module/txburst/parameters/run; echo RC=$?" % dev, 400)
        ok("RC=0" in g.buf, "ran"); t = g.sh("dmesg | grep txburst:")
        l = re.findall(r"txburst: (.*)", t); print("    " + "\n    ".join(x.strip() for x in l if "parameters" not in x))
        m = re.search(r"DONE bad=(\d+) sent=(\d+) left=(-?\d+)", t)
        ok(m and m[1] == "0", "no packet was left behind"); ok(m and m[3] == "0", "all packets came back once")
        if a.case == "gpon": ok("is dropped" in t, "the unknown VLAN is dropped"); ok(o5(30), "still in O5")
        rings(g, "after")
    splats(g)
except (OSError, SystemExit) as e:
    ok(False, "aborted: %r\n%s" % (e, g.buf[-5000:]))
finally:
    g.p.kill()
    if olt: olt.kill()
print("RESULT %s %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS", a.case)); sys.exit(bool(errs))
