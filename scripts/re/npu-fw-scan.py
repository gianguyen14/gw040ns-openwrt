#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: scan the stock NPU RISC-V firmware (RV32IMC) for the
peripheral addresses it builds with lui/addi and the load/store offsets it
uses on them. Input is the user's own npu_rv32.bin; nothing is written back.
Linear sweep, so data in the code stream gives noise: only constants that fall
in a few known SoC ranges are listed.

usage: python3 -I npu-fw-scan.py npu_rv32.bin [load_addr]"""
import sys, collections
import capstone
from capstone import riscv_const as R

RANGES = [(0x1e800000, 0x1e860000, "NPU SRAM/core"),
          (0x1e900000, 0x1ec13000, "NPU CSR/mailbox"),
          (0x1fb50000, 0x1fb60000, "FE/PPE/QDMA"),
          (0x1fa00000, 0x1fb00000, "SoC periph"),
          (0x1e000000, 0x1e800000, "WDMA/WED/PCIe?"),
          (0x80000000, 0x90000000, "DRAM")]

def where(v):
    for lo, hi, n in RANGES:
        if lo <= v < hi:
            return n

def main():
    path = sys.argv[1]
    base = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0
    code = open(path, "rb").read()
    md = capstone.Cs(capstone.CS_ARCH_RISCV, capstone.CS_MODE_RISCV32 | capstone.CS_MODE_RISCVC)
    md.detail = True
    hi = {}
    hits = collections.Counter()
    nins = 0
    pc = 0
    while pc < len(code):
        got = False
        for i in md.disasm(code[pc:], base + pc, 1):
            got = True
            nins += 1
            m, ops = i.mnemonic, i.op_str
            parts = [p.strip() for p in ops.split(",")]
            if m in ("lui", "c.lui") and len(parts) == 2:
                try:
                    hi[parts[0]] = int(parts[1], 0) << 12
                except ValueError:
                    pass
            elif m in ("addi", "c.addi") and len(parts) == 3 and parts[1] in hi:
                try:
                    v = (hi[parts[1]] + int(parts[2], 0)) & 0xffffffff
                except ValueError:
                    v = None
                if v is not None and where(v):
                    hits[v] += 1
                hi[parts[0]] = (hi[parts[1]] + int(parts[2], 0)) & 0xffffffff if v is not None else 0
            elif m in ("lw", "sw", "lh", "sh", "lb", "sb", "lbu", "lhu") and "(" in ops:
                off, rb = parts[-1].split("(")
                rb = rb.rstrip(")")
                if rb in hi:
                    try:
                        v = (hi[rb] + int(off, 0)) & 0xffffffff
                    except ValueError:
                        continue
                    if where(v):
                        hits[v] += 1
            pc += i.size
        if not got:
            pc += 2
    print("# %d instructions decoded (linear sweep, noisy)" % nins)
    for v, c in sorted(hits.items()):
        print("0x%08x  x%-3d %s" % (v, c, where(v)))

main()
