#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: build the (name, offset) register list that the stock
mt_whnat.ko dump_wed_value()/dump_wdma_value() print, pairing each call with the
string loaded into r1 and the offset loaded into r2 inside the same basic
block (exact pairing, unlike whnat-reg-table.py), and set it next to the
offsets Linux mtk_wed_regs.h defines.
Input is the user's own module and its objdump -dr output; nothing is written
back. Output: markdown on stdout.
usage: whnat-regmap.py mt_whnat.ko whnat.dis mtk_wed_regs.h"""
import re, sys
from elftools.elf.elffile import ELFFile

ko, dis, hdr = sys.argv[1:4]
f = ELFFile(open(ko, "rb"))
secs = list(f.iter_sections())
syms = f.get_section_by_name(".symtab")
relt = {}
for r in f.get_section_by_name(".rel.text").iter_relocations():
    relt[r["r_offset"]] = syms.get_symbol(r["r_info_sym"])

def sym_string(sym):
    sec = secs[sym["st_shndx"]]
    if not sec.name.startswith(".rodata.str"):
        return None
    d = sec.data()
    return d[sym["st_value"]:d.index(b"\0", sym["st_value"])].decode("latin1")

L = open(dis).read().splitlines()
rows0 = []
for i, l in enumerate(L):
    m = re.search(r"\bbl\s+[0-9a-f]+ <(dump_wed_value|dump_wdma_value)>", l)
    if not m:
        continue
    name = off = None
    j = i - 1
    while j > max(0, i - 14):
        w = L[j]
        if re.search(r"\bbl?\s+[0-9a-f]+ <", w) and "R_ARM" not in w:
            break                                  # previous call: stop
        if off is None:
            mm = re.search(r"\bmov\s+r2, #(\d+)", w)
            if mm:
                off = int(mm[1])
        if name is None and "R_ARM_MOVW_ABS_NC" in w and ".LC" in w:
            prev = L[j - 1]
            if re.search(r"\bmovw\s+r1,", prev):
                ad = int(w.split(":")[0], 16)
                name = sym_string(relt[ad]) if ad in relt else None
        j -= 1
    rows0.append(("wdma" if "wdma" in m[1] else "wed", off, name))
txt = open(hdr).read()
up = {}
for m in re.finditer(r"#define\s+MTK_(WED|WDMA)_(\w+)\s+0x([0-9a-fA-F]+)\s*$", txt, re.M):
    up.setdefault((m[1].lower(), int(m[3], 16)), []).append(m[2])
for kind in ("wed", "wdma"):
    rows = rows0
    sel = sorted({(o, n) for k, o, n in rows if k == kind and o is not None and n})
    hit = sum(1 for o, n in sel if (kind, o) in up)
    print("## %s: %d stock dumped registers, %d at an offset Linux defines" % (kind.upper(), len(sel), hit))
    print()
    print("| offset | stock name (mt_whnat.ko) | Linux mtk_wed_regs.h name at that offset |")
    print("|---|---|---|")
    for o, n in sel:
        print("| `0x%03x` | `%s` | %s |" % (o, n, ", ".join("`%s`" % x for x in up.get((kind, o), [])) or "-"))
    print()
