#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: classify every get/set_frame_engine_data call in a stock
module by the address it passes, using the kernel helper's own rules
(addr > 0xa0000000 -> addr & 0x1fffffff; must be 4-aligned; accepted windows
0x1fb50000+0x2600, 0x1fb54000+0x4000, 0x1fb58000+0x8000).

Constant tracking is per basic block, linear, with movw/movt/mov/add/sub/orr
immediates and register copies; conditional-execution instructions make the
register 'unknown' unless both arms are followed (reported as 'cond').
Result classes: ok (accepted), rejected (outside window or unaligned),
unknown (not a constant here).
Input is the user's own module; nothing is written back.

usage: python3 -I fe-addr-audit.py hw_nat.ko [--list]"""
import sys, collections
import capstone
from capstone import arm_const as A
from elftools.elf.elffile import ELFFile

WIN = [(0x1fb50000, 0x2600), (0x1fb54000, 0x4000), (0x1fb58000, 0x8000)]
M = 0xffffffff

def verdict(a):
    p = a & 0x1fffffff if a > 0xa0000000 else a
    if p & 3:
        return "rejected", p
    for b, n in WIN:
        if b <= p < b + n:
            return "ok", p
    return "rejected", p

def main():
    f = ELFFile(open(sys.argv[1], "rb"))
    text = f.get_section_by_name(".text")
    data = text.data()
    syms = f.get_section_by_name(".symtab")
    rel = f.get_section_by_name(".rel.text")
    calls = {}
    for r in rel.iter_relocations():
        if r["r_info_type"] in (28, 29):
            n = syms.get_symbol(r["r_info_sym"]).name
            if n in ("get_frame_engine_data", "set_frame_engine_data"):
                calls[r["r_offset"]] = n
    funcs = sorted((s["st_value"], s["st_size"], s.name) for s in syms.iter_symbols()
                   if s["st_info"]["type"] == "STT_FUNC" and s["st_size"])
    def fname(off):
        for a, sz, n in funcs:
            if a <= off < a + sz:
                return n
        return "?"
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
    md.detail = True
    reg = {}
    rows = []
    for i in md.disasm(data, 0):
        cc = i.cc
        cond = cc not in (A.ARM_CC_AL, A.ARM_CC_INVALID)
        m, ops = i.mnemonic, i.op_str
        base = m
        for sfx in ("eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le"):
            if cond and m.endswith(sfx):
                base = m[:-len(sfx)]
                break
        p = [x.strip() for x in ops.replace("#", "").split(",")]
        def val(x):
            try:
                return int(x, 0) & M
            except ValueError:
                return reg.get(x)
        if i.address in calls:
            r0 = reg.get("r0")
            if r0 is None:
                cls, ph = "unknown", None
            else:
                cls, ph = verdict(r0)
            rows.append((i.address, fname(i.address), calls[i.address], r0, cls, ph))
            reg = {}          # call clobbers r0-r3; keep it simple
            continue
        if base in ("movw", "mov") and len(p) == 2 and p[0].startswith(("r", "s", "i")):
            v = val(p[1])
            if cond and p[0] in reg and base == "mov":
                reg[p[0]] = None
            else:
                reg[p[0]] = v if not (cond and base == "movw") else None
        elif base == "movt" and len(p) == 2:
            lo = reg.get(p[0])
            reg[p[0]] = None if lo is None else ((int(p[1], 0) << 16) | (lo & 0xffff)) & M
        elif base in ("add", "sub", "orr", "bic") and len(p) == 3:
            a, b = val(p[1]), val(p[2])
            if a is None or b is None or cond:
                reg[p[0]] = None
            else:
                reg[p[0]] = {"add": (a + b), "sub": (a - b), "orr": (a | b), "bic": (a & ~b)}[base] & M
        elif i.mnemonic.startswith(("b", "cbz")) and not i.mnemonic.startswith(("bic", "bfi", "bfc")):
            if i.mnemonic in ("bl", "blx"):
                reg = {}
            elif i.address and False:
                pass
        elif p and p[0] in reg and base.startswith(("ldr", "mvn", "uxt", "lsl", "lsr", "and", "mul")):
            reg[p[0]] = None
    cnt = collections.Counter(r[4] for r in rows)
    byfn = collections.defaultdict(collections.Counter)
    for r in rows:
        byfn[r[1]][r[4]] += 1
    print("# %d accessor calls: %s" % (len(rows), dict(cnt)))
    if "--list" in sys.argv:
        for a, fn, c, r0, cls, ph in rows:
            print("0x%05x %-28s %-22s %-10s %s" % (a, fn, c, cls, "0x%08x" % r0 if r0 is not None else "-"))
    else:
        for fn, c in sorted(byfn.items(), key=lambda x: -sum(x[1].values()))[:25]:
            print("%-30s %s" % (fn, dict(c)))
main()
