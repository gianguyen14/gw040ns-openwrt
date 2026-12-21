#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: list the (name, offset) pairs that the stock mt_whnat.ko
register dumpers print, and compare the offsets with Linux mtk_wed_regs.h.
Needs objdump output and the module from the user's own firmware dump.
usage: whnat-reg-table.py mt_whnat.ko whnat.dis mtk_wed_regs.h"""
import re, sys
from elftools.elf.elffile import ELFFile

ko, dis, hdr = sys.argv[1:4]
f = ELFFile(open(ko, "rb"))
secs = list(f.iter_sections())
lc = {}
for s in f.get_section_by_name(".symtab").iter_symbols():
    if s.name.startswith(".LC") and s["st_shndx"] != "SHN_UNDEF":
        sec = secs[s["st_shndx"]]
        if sec.name.startswith(".rodata.str"):
            d = sec.data()
            lc[s.name + "@" + sec.name] = d[s["st_value"]:d.index(b"\0", s["st_value"])].decode("latin1")
# a label name may exist in several string sections: keep unambiguous ones
by = {}
for k, v in lc.items():
    by.setdefault(k.split("@")[0], []).append(v)
L = open(dis).read().splitlines()
tab = []
for i, l in enumerate(L):
    m = re.search(r"bl\s+[0-9a-f]+ <(dump_wed_value|dump_wdma_value)>", l)
    if not m:
        continue
    off = nm = None
    for w in L[max(0, i - 14):i]:
        mm = re.search(r"\bmov(?:w)?\s+r2, #(\d+)", w)
        if mm:
            off = int(mm[1])
        if "R_ARM_MOVW_ABS_NC" in w and ".LC" in w:
            nm = w.split()[-1]
    c = [x for x in by.get(nm, []) if re.match(r"^[A-Z0-9_]+$", x)]
    if off is not None and len(c) == 1:
        tab.append((m[1][5:9], c[0], off))
defs = {}
for m in re.finditer(r"#define\s+MTK_WED_(\w+)\s+0x([0-9a-fA-F]+)\s*$", open(hdr).read(), re.M):
    defs.setdefault(int(m[2], 16), []).append(m[1])
# The label-to-offset pairing from the disassembly is heuristic and was seen
# to shift in places, so only the OFFSET sets are compared here, not names.
for m in re.finditer(r"#define\s+MTK_WED_(\w+)\((\w+)\)\s+\(?\s*([^\n\\]*?)\)?\s*$", open(hdr).read(), re.M):
    expr = re.sub(r"\b" + m[2] + r"\b", "N", m[3])
    expr = re.sub(r"\bMTK_WED_\w+", "0", expr)
    if re.fullmatch(r"[0-9a-fA-FxXN()+*\s]*", expr):
        for n in range(4):
            try:
                defs.setdefault(eval(expr.replace("N", str(n))), []).append(m[1] + "(%d)" % n)
            except Exception:
                pass
stock = sorted({off for kind, name, off in tab if kind == "wed_"})
up = set(defs)
hit = [o for o in stock if o in up]
print("stock wed offsets dumped: %d; defined at the same offset upstream: %d" % (len(stock), len(hit)))
for lo, hi in ((0, 0x200), (0x200, 0x400), (0x400, 0x600), (0x600, 0x800), (0x800, 0xc00)):
    a = [o for o in stock if lo <= o < hi]
    b = [o for o in a if o in up]
    print("  0x%04x-0x%04x: %d dumped, %d defined upstream" % (lo, hi, len(a), len(b)))
