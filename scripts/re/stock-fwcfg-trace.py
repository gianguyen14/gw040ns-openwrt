#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: show which __ECNT_HOOK calls qdma_fwd_cfg_timer_expires
makes in the stock qdma_lan/qdma_wan modules, with the constants it passes.
Input is objdump -d output of the function (from the user's own firmware).
usage: stock-fwcfg-trace.py timer.dis"""
import re, sys

vals, regs = {}, {}
for l in open(sys.argv[1]).read().splitlines():
    m = re.match(r"\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)", l)
    if not m:
        continue
    a, i = m.groups()
    i = i.split("@")[0].strip()
    mm = re.match(r"mov\s+(\w+), #(\d+)", i)
    if mm:
        regs[mm[1]] = int(mm[2])
    mm = re.match(r"str\s+(\w+), \[sp, #(\d+)\]", i)
    if mm and mm[1] in regs:
        vals[int(mm[2])] = regs[mm[1]]
    mm = re.match(r"ldr\s+(\w+), \[sp, #(\d+)\]", i)
    if mm:
        regs[mm[1]] = vals.get(int(mm[2]), "?")
    if i.startswith("bl") and "ECNT_HOOK" in l:
        # data struct at sp+8: [0]=op, [1]=GDM index, [14]=class, [15]=port
        print("call@%s op=%s gdm=%s class=%s port=%s" %
              (a, vals.get(8), vals.get(12), vals.get(0x40), vals.get(0x44)))
