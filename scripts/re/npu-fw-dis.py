#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: disassemble the stock NPU RV32IMC firmware (your own
dump) with capstone and write the listing to stdout. The input is read, never
modified or redistributed.
usage: python3 -I npu-fw-dis.py npu_rv32.bin [base_hex]"""
import sys, capstone
d = open(sys.argv[1], "rb").read()
base = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0
md = capstone.Cs(capstone.CS_ARCH_RISCV, capstone.CS_MODE_RISCV32 | capstone.CS_MODE_RISCVC)
md.skipdata = True
off = 0
while off < len(d):
    n = 0
    for i in md.disasm(d[off:], base + off):
        print("%08x: %-8s %s" % (i.address, i.mnemonic, i.op_str))
        off = i.address - base + i.size
        n += 1
    if off >= len(d):
        break
    if n == 0:
        off += 2
