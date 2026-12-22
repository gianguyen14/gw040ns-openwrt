#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: run the WED/WDMA setup functions of the stock mt_whnat.ko
in Unicorn and compare the register writes with the constants the open driver
(airoha_wed.c) uses. The module comes from the user's own firmware and is only
read. Registers read as 0 unless written before, so read-modify-write shows
just the bits the function sets. Emulated code, not hardware behaviour.

usage: python3 -I emu-whnat.py /path/to/mt_whnat.ko [--trace]
needs: pyelftools, unicorn"""
import struct, sys
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import *

TEXT, STUBS, DATA, STACK, CTX = 0x100000, 0x300000, 0x400000, 0x500000, 0x600000
MMIO, BAR = 0x1fa00000, 0x20000000
WED = lambda i: 0x1fa02000 + 0x1000 * i
WDMA = lambda i: 0x1fa06000 + 0x400 * i
R_MOVW, R_MOVT, R_CALL, R_JUMP, R_ABS32 = 43, 44, 28, 29, 2


class Mod:
    def __init__(self, path):
        f = ELFFile(open(path, "rb"))
        self.syms = f.get_section_by_name(".symtab")
        text = f.get_section_by_name(".text")
        self.text = bytearray(text.data())
        tidx = f.get_section_index(".text")
        self.fn = {s.name: s["st_value"] for s in self.syms.iter_symbols()
                   if s["st_info"]["type"] == "STT_FUNC" and s["st_shndx"] == tidx}
        self.stubs, glob = {}, {}
        for r in f.get_section_by_name(".rel.text").iter_relocations():
            off, t = r["r_offset"], r["r_info_type"]
            s = self.syms.get_symbol(r["r_info_sym"])
            if t in (R_CALL, R_JUMP):
                if s["st_shndx"] == tidx and s.name in self.fn:
                    dst = TEXT + self.fn[s.name]
                elif s.name:
                    dst = self.stubs.setdefault(s.name, STUBS + 16 * len(self.stubs))
                else:
                    continue        # section-relative: already resolved in place
                w = struct.unpack_from("<I", self.text, off)[0]
                imm = ((dst - (TEXT + off + 8)) >> 2) & 0xffffff
                struct.pack_into("<I", self.text, off, (w & 0xff000000) | imm)
            elif t in (R_MOVW, R_MOVT):
                a = glob.setdefault(s.name or s["st_shndx"], DATA + 64 * len(glob))
                v = (a & 0xffff) if t == R_MOVW else (a >> 16)
                w = struct.unpack_from("<I", self.text, off)[0]
                struct.pack_into("<I", self.text, off,
                                 (w & 0xfff0f000) | ((v & 0xf000) << 4) | (v & 0xfff))

    def run(self, name, index=0, args=(), ctx=()):
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        for base, size in ((TEXT, 0x100000), (STUBS, 0x4000), (DATA, 0x40000),
                           (STACK, 0x10000), (CTX, 0x10000), (MMIO, 0x10000), (BAR, 0x100000)):
            mu.mem_map(base, size)
        mu.mem_write(TEXT, bytes(self.text))
        for s in self.stubs.values():
            mu.mem_write(s, struct.pack("<I", 0xe12fff1e))
        # context fields used by the functions below (found in their code)
        mu.mem_write(CTX, bytes([index]))
        put = lambda off, v: mu.mem_write(CTX + off, struct.pack("<I", v))
        put(0x28, BAR)                          # Wi-Fi registers, not checked
        put(0x24, CTX + 0x8000)                 # pointer to the Wi-Fi IRQ mask
        put(0x8c, WDMA(index)); put(0xbc, WED(index))
        for off, v in ctx:
            put(off, v)
        end = STUBS + 0x3000
        mu.mem_write(end, struct.pack("<I", 0xe12fff1e))
        log = []

        def wr(uc, _a, addr, size, val, _d):
            if MMIO <= addr < MMIO + 0x8000:
                log.append((addr, val & 0xffffffff))
        mu.hook_add(UC_HOOK_MEM_WRITE, wr)

        def code(uc, addr, size, _d):           # imported functions return 0
            uc.reg_write(UC_ARM_REG_R0, 0)
        mu.hook_add(UC_HOOK_CODE, code, None, STUBS, STUBS + 0x2fff)
        mu.reg_write(UC_ARM_REG_SP, STACK + 0xf000)
        mu.reg_write(UC_ARM_REG_LR, end)
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), (CTX, *args)):
            mu.reg_write(reg, v)
        mu.emu_start(TEXT + self.fn[name], end, count=200000)
        self.eint_mask = struct.unpack("<I", mu.mem_read(CTX + 0xc4, 4))[0]
        return log


# (stock function, WED index, args) -> {register offset: value} as the open
# driver programs it for EN7523. W = WED block, D = WDMA block.
EXPECT = [
    ("whnat_hal_wed_init", 0, (), {"W+0xa04": 0x00210020}),
    ("whnat_hal_wdma_init", 0, (), {"D+0x204": 0x1c000000, "W+0xaa0": 0x1fa00000,
                                    "W+0xaa4": 0x62046220, "W+0xaa8": 0x61006000}),
    ("whnat_hal_wdma_init", 1, (), {"D+0x204": 0x1c000000, "W+0xaa0": 0x1fa00000,
                                    "W+0xaa4": 0x66046620, "W+0xaa8": 0x65006400}),
    ("whnat_hal_int_ctrl", 0, (2, 1), {"W+0x00c": 0x5, "W+0x570": 0x10000,
                                       "W+0x504": 0x32, "W+0x520": 0x200000,
                                       "W+0xa28": 0x30000, "D+0x228": 0x30000,
                                       "D+0x254": 0x30000}),
    ("whnat_hal_dma_ctrl", 0, (3,), {"W+0x208": 0x5, "W+0x508": 0x5, "W+0xa04": 0x4}),
    ("whnat_hal_eint_ctrl", 0, (1,), {"W+0x028": 0x006f0013}),
]


def main():
    m = Mod(sys.argv[1])
    bad = 0
    for name, idx, args, want in EXPECT:
        m.run("whnat_hal_eint_init", idx)       # leaves the mask in the context
        ctx = ((0xc4, m.eint_mask),)
        got = {}
        for addr, val in m.run(name, idx, args, ctx):
            block = "W" if addr < 0x1fa06000 else "D"
            base = WED(idx) if block == "W" else WDMA(idx)
            got["%s+0x%03x" % (block, addr - base)] = val
            if "--trace" in sys.argv:
                print("   %s[%d] %s+0x%03x = 0x%08x" % (name, idx, block, addr - base, val))
        for reg, val in want.items():
            ok = got.get(reg) == val
            bad += not ok
            print("%-4s %-22s wed%d %s = %s (open driver 0x%08x)" % (
                "ok" if ok else "DIFF", name, idx, reg,
                "0x%08x" % got[reg] if reg in got else "not written", val))
    print("RESULT", "all equal" if not bad else "%d differences" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
