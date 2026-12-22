#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: emulate the stock hw_nat.ko SetGdmaFwd() with Unicorn and
list the fe_core hook calls (ECNT group 0x13, op 10) and FE register writes it
makes, for each combination of its inputs.

The module comes from the user's own firmware and is only read, never copied
into the repo. Calls to other modules/kernel are replaced by recording stubs;
the two config globals and GET_HIR are set per run. Result is MODEL-TESTED
emulation of VERIFIED-STOCK-RE code, not hardware behaviour.

usage: python3 -I emu-setgdmafwd.py /path/to/hw_nat.ko
needs: pyelftools, unicorn, capstone-free (no disassembly here)."""
import struct, sys, itertools
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import *

TEXT, STUBS, DATA, STACK = 0x100000, 0x300000, 0x400000, 0x500000
R_MOVW, R_MOVT, R_CALL, R_JUMP = 43, 44, 28, 29

def load(path):
    f = ELFFile(open(path, "rb"))
    text = f.get_section_by_name(".text")
    syms = f.get_section_by_name(".symtab")
    fn = next(s for s in syms.iter_symbols() if s.name == "SetGdmaFwd")
    rel = f.get_section_by_name(".rel.text")
    return f, text, syms, fn, rel

def run(path, enable, xsi, ae, hir, wan=0):
    f, text, syms, fn, rel = load(path)
    data = bytearray(text.data())
    lo, hi = fn["st_value"], fn["st_value"] + fn["st_size"]
    gaddr, stubs = {}, {}
    for r in rel.iter_relocations():
        off = r["r_offset"]
        if not lo <= off < hi:
            continue
        name = syms.get_symbol(r["r_info_sym"]).name
        t = r["r_info_type"]
        if t in (R_MOVW, R_MOVT):
            a = gaddr.setdefault(name, DATA + 4 * len(gaddr))
            w = struct.unpack_from("<I", data, off)[0]
            v = (a & 0xffff) if t == R_MOVW else (a >> 16)
            w = (w & 0xfff0f000) | ((v & 0xf000) << 4) | (v & 0xfff)
            struct.pack_into("<I", data, off, w)
        elif t in (R_CALL, R_JUMP):
            s = stubs.setdefault(name, STUBS + 16 * len(stubs))
            imm = ((s - (TEXT + off + 8)) >> 2) & 0xffffff
            w = struct.unpack_from("<I", data, off)[0]
            struct.pack_into("<I", data, off, (w & 0xff000000) | imm)
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(TEXT, 0x100000); mu.mem_write(TEXT, bytes(data))
    mu.mem_map(STUBS, 0x1000)
    for s in stubs.values():
        mu.mem_write(s, struct.pack("<I", 0xe12fff1e))      # bx lr
    mu.mem_map(DATA, 0x1000)
    for n, a in gaddr.items():
        v = {"TCSUPPORT_WAN_XSI_VAL": xsi, "TCSUPPORT_AE_WAN_SEL_VAL": ae,
                                         "g_wan_mode": wan}.get(n)
        if v is None:
            print("unmodelled global", n, file=sys.stderr); v = 0
        mu.mem_write(a, struct.pack("<I", v))
    mu.mem_map(STACK, 0x10000)
    END = STUBS + 0x800
    mu.mem_write(END, struct.pack("<I", 0xe12fff1e))
    inv = {v: k for k, v in stubs.items()}
    log = []
    def hook(uc, addr, size, _):
        n = inv.get(addr)
        if n is None:
            return
        r0, r1, r2 = (uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if n == "__ECNT_HOOK":
            d = struct.unpack("<16I", bytes(uc.mem_read(r2, 64)))
            log.append(("hook", r0, r1, d[0], d[1], d[14], d[15]))
        elif n == "GET_HIR":
            uc.reg_write(UC_ARM_REG_R0, hir)
        elif n == "set_frame_engine_data":
            log.append(("fe_wr", r0 & 0xffffffff, r1))
        elif n == "get_frame_engine_data":
            uc.reg_write(UC_ARM_REG_R0, 0)
        else:
            log.append(("call", n))
    mu.hook_add(UC_HOOK_CODE, hook, None, STUBS, STUBS + 0x1000)
    mu.reg_write(UC_ARM_REG_SP, STACK + 0xf000)
    mu.reg_write(UC_ARM_REG_LR, END)
    mu.reg_write(UC_ARM_REG_R0, enable)
    mu.emu_start(TEXT + fn["st_value"], END)
    return log

def summarize(log):
    steer = {}
    for e in log:
        if e[0] == "hook" and e[1] == 0x13 and e[3] == 10:
            steer.setdefault(e[4], {})[e[5]] = e[6]
    out = []
    for g in sorted(steer):
        ports = [steer[g].get(c, "-") for c in range(4)]
        out.append("GDM%d classes0-3->%s" % (g + 1, ports))
    wr = [("FE@0x%08x=0x%x" % (e[1], e[2])) for e in log if e[0] == "fe_wr"]
    return "; ".join(out + wr)

if __name__ == "__main__":
    p = sys.argv[1]
    print("SetGdmaFwd(enable) emulation  [MODEL-TESTED over VERIFIED-STOCK-RE code]")
    for en, xsi, ae, wan, hir in itertools.product((1, 0), (0, 1), (0, 1), (0, 1), (0, 10)):
        print("en=%d XSI=%d AE_SEL=%d wan_mode=%d HIR=%2d : %s" %
              (en, xsi, ae, wan, hir, summarize(run(p, en, xsi, ae, hir, wan))))
