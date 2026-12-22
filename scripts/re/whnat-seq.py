#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: list, in program order, the MMIO accesses of one function
of the stock mt_whnat.ko as (ctx field, offset, op, immediate) from its
objdump -dr listing. Bases are the pointers the function loads from its
context (ldr rA, [ctx, #N]); constants are tracked through mov/movw/movt/
orr/bic. Branches are not followed, so the output is a skeleton for reading
the code next to the listing, not an execution trace, and it makes no claim
about what a register means.
usage: whnat-seq.py whnat.dis FUNCTION"""
import re, sys
L = open(sys.argv[1]).read().splitlines()
name = sys.argv[2]
s = [i for i, l in enumerate(L) if re.match(r"^[0-9a-f]+ <%s>:" % re.escape(name), l)][0]
e = s + 1
while e < len(L) and not re.match(r"^[0-9a-f]+ <", L[e]):
    e += 1
reg, val = {}, {}
for l in L[s + 1:e]:
    m = re.match(r"\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(\w+)\s*(.*?)(?:\s*@.*)?$", l)
    if not m:
        continue
    addr, op, args = m[1], m[2], m[3]
    a = [x.strip() for x in args.replace("{", "").replace("}", "").split(",")]
    def imm(x):
        return int(x[1:], 0) if x.startswith("#") else val.get(x)
    if op in ("mov", "movw") and len(a) == 2:
        val[a[0]] = imm(a[1]) if imm(a[1]) is not None else None
    elif op == "movt" and len(a) == 2 and val.get(a[0]) is not None:
        val[a[0]] = (imm(a[1]) << 16 | val[a[0]]) & 0xffffffff
    elif op in ("orr", "bic") and len(a) == 3 and imm(a[2]) is not None:
        print("%s:   %s %s with 0x%x" % (addr, op, a[0], imm(a[2]) & 0xffffffff))
    m2 = re.match(r"(ldr|str)\s+(\w+), \[(\w+)(?:, #(-?\d+))?\]", op + " " + args)
    if m2:
        kind, rd, rb, off = m2[1], m2[2], m2[3], int(m2[4] or 0)
        if kind == "ldr" and rb in ("r0", "r4", "r5", "r6") and off in (0x8c, 0xbc, 0x84, 0x88, 0x90, 0x94, 0xb8, 0xc0):
            reg[rd] = "ctx+0x%x" % off
            print("%s: base %s = [%s+0x%x]" % (addr, rd, rb, off))
        elif rb in reg:
            v = val.get(rd)
            print("%s: %s %s+0x%03x %s" % (addr, "RD" if kind == "ldr" else "WR", reg[rb], off,
                                          ("= 0x%x" % v) if (kind == "str" and v is not None) else ""))
    elif op == "bl":
        mm = re.search(r"<(\w+)>", args)
        print("%s: call %s" % (addr, mm[1] if mm else args))
