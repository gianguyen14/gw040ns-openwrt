#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""An RX ring that runs dry because the kernel has no pages, and what happens when
it has some again. The allocator is made to fail from outside: its first two
instructions in RAM become "return NULL" for a while. MODEL-TESTED: when the chip
raises RX_NO_CPU_DSCP is not known."""
import argparse, importlib.util, struct, sys, time
p = argparse.ArgumentParser()
for x in "qemu kernel dtb flow map".split(): p.add_argument("--" + x, required=True)
a = p.parse_args(); a.one_port = False
s = importlib.util.spec_from_file_location("hf", a.flow); hf = importlib.util.module_from_spec(s); s.loader.exec_module(hf)
fn = next(int(l.split()[0], 16) for l in open(a.map) if l.split()[2] == "page_pool_alloc_frag_netmem")
pa = 0x80000000 + fn - 0xc0000000
g = hf.Guest(a); bad = 0
def patch(words):           # with the CPUs stopped: never half of it
    g.out.qmp('stop')
    for i, w in enumerate(words): g.out.wr(pa + 4 * i, w)
    g.out.qmp('cont')
def alive():
    g.gw.clear()
    try: g.arp(); return True
    except SystemExit: return False
try:
    ring = lambda: (g.out.rd(0x1fb54208), g.out.rd(0x1fb5420c))
    print("before: answers=%s ring cpu/dma=%s" % (alive(), ring()))
    code = [g.out.rd(pa + 4 * i) for i in range(2)]
    patch((0xe3a00000, 0xe12fff1e))
    for i in range(1300):
        g.put(b"\xff" * 6 + hf.CMAC + b"\x88\xb5" + b"z" * 60)
        if i % 32 == 31: g.pump(0.01)
    g.pump(3); c, d = ring(); dry = (d + 1) % 1024 == c
    print("no pages: ring cpu/dma=%s dry=%s" % ((c, d), dry)); bad += not dry
    patch(code)
    g.pump(2); ok = alive(); print("pages again: answers=%s ring cpu/dma=%s" % (ok, ring())); bad += not ok
    if ok: g.klog(); print("kernel log:", hf.KLOG or "clean"); bad += bool(hf.KLOG)
except (OSError, SystemExit) as e:
    print('aborted', repr(e)); bad = 1
finally:
    g.p.kill(); print("console:", g.buf[-6000:]) if bad else 0
print("RESULT", "FAIL" if bad else "PASS", "(MODEL-TESTED)"); sys.exit(bool(bad))
