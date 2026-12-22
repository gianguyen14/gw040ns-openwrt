#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: run functions of the stock Wi-Fi driver that talk to the
NPU in Unicorn and print every mailbox message they build (core, mailbox,
command header, payload words). The module is the user's own and only read; all
kernel calls are stubs, nothing touches hardware. Values that would come from
the chip or from the stack show up as 0 or as the marker addresses below, so
the output is the message layout, not a trace of a running system.

usage: python3 -I emu-npu-cmds.py mt7916_ap.ko [FUNCTION...]
needs: pyelftools, unicorn"""
import struct, sys
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import *

# the stubs must stay within the +-32 MiB reach of "bl"
BASE, STUB, HEAP, STACK = 0x10000000, 0x11800000, 0x30000000, 0x50000000
CALL, JUMP, MOVW, MOVT, ABS32 = 28, 29, 43, 44, 2
TYPES = {1: "SET", 2: "SET_NOWAIT", 3: "GET", 4: "GET_NOWAIT"}


class Module:
    def __init__(self, path):
        f = ELFFile(open(path, "rb"))
        self.sec, addr = {}, BASE
        for i, s in enumerate(f.iter_sections()):
            if s["sh_flags"] & 2 and s["sh_size"]:
                addr = (addr + 0xfff) & ~0xfff
                data = bytearray(s["sh_size"]) if s["sh_type"] == "SHT_NOBITS" else bytearray(s.data())
                self.sec[i] = [addr, data]
                addr += len(data)
        st = f.get_section_by_name(".symtab")
        syms = list(st.iter_symbols())
        self.sym, self.und = {}, {}
        for s in syms:
            if s["st_shndx"] in self.sec:
                self.sym.setdefault(s.name, self.sec[s["st_shndx"]][0] + s["st_value"])
        isfunc = set()
        rels = [r for r in f.iter_sections() if r["sh_type"] == "SHT_REL" and r["sh_info"] in self.sec]
        for r in rels:
            for x in r.iter_relocations():
                s = syms[x["r_info_sym"]]
                if s["st_shndx"] == "SHN_UNDEF" and x["r_info_type"] in (CALL, JUMP):
                    isfunc.add(s.name)
        self.isfunc = isfunc
        for r in rels:
            a, d = self.sec[r["sh_info"]]
            for x in r.iter_relocations():
                s, o, t = syms[x["r_info_sym"]], x["r_offset"], x["r_info_type"]
                if s["st_shndx"] == "SHN_UNDEF":
                    v = self.und.setdefault(s.name, STUB + 0x100 * (len(self.und) + 1))
                elif s["st_shndx"] in self.sec:
                    v = self.sec[s["st_shndx"]][0] + s["st_value"]
                else:
                    continue
                w = struct.unpack_from("<I", d, o)[0]
                if t in (CALL, JUMP):
                    add = (w & 0xffffff) - (1 << 24 if w & 0x800000 else 0)
                    w = (w & 0xff000000) | (((v + add * 4 - (a + o)) >> 2) & 0xffffff)
                elif t in (MOVW, MOVT):
                    add = ((w >> 4) & 0xf000) | (w & 0xfff)
                    add -= 0x10000 if add & 0x8000 else 0
                    q = (v + add) & 0xffffffff
                    q = (q >> 16) if t == MOVT else q & 0xffff
                    w = (w & 0xfff0f000) | ((q & 0xf000) << 4) | (q & 0xfff)
                elif t == ABS32:
                    w = (w + v) & 0xffffffff
                else:
                    continue
                struct.pack_into("<I", d, o, w)

    def run(self, name, args=(), setup=None, ret=None, limit=400000):
        """Returns the list of messages. ret: {function: value or callable}."""
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        end = max(a + len(d) for a, d in self.sec.values())
        mu.mem_map(BASE, ((end - BASE) + 0xfffff) & ~0xfffff)
        for a, d in self.sec.values():
            mu.mem_write(a, bytes(d))
        mu.mem_map(STUB, 0x200000); mu.mem_map(HEAP, 0x4000000); mu.mem_map(STACK, 0x100000)
        for n, a in self.und.items():
            mu.mem_write(a, struct.pack("<I", 0xe12fff1e if n in self.isfunc else 0))
        R = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
        reg = lambda i: mu.reg_read(R[i])
        rd = lambda a, n: bytes(mu.mem_read(a, n))
        st = {"heap": HEAP + 0x1000000}
        msgs, calls = [], []

        def alloc(n):
            p = st["heap"]; st["heap"] += (n + 0xfff) & ~0xfff
            return p
        # indirect kernel calls: struct dma_map_ops
        ops = {}
        def op(slot, fn):
            a = STUB + 0x1f0000 + 0x100 * slot
            mu.mem_write(a, struct.pack("<I", 0xe12fff1e)); ops[a] = fn
            return a
        def dma_alloc():
            p = alloc(reg(1)); mu.mem_write(reg(2), struct.pack("<I", p)); return p
        if "arm_dma_ops" in self.und:
            t = {0: op(0, dma_alloc), 4: op(1, lambda: 0), 16: op(2, lambda: 0x80000000 | reg(2)),
                 20: op(3, lambda: 0), 48: op(4, lambda: 0)}
            for o, a in t.items():
                mu.mem_write(self.und["arm_dma_ops"] + o, struct.pack("<I", a))
        addr2name = {a: n for n, a in self.und.items()}
        for n in (ret or {}):
            if n in self.sym:
                addr2name[self.sym[n]] = n
                mu.mem_write(self.sym[n], struct.pack("<I", 0xe12fff1e))

        def mbox():
            m = reg(0)
            core, box, va, pa, ln = struct.unpack("<4IH", rd(m, 18))
            fl, tmo = rd(m + 20, 1)[0], struct.unpack("<I", rd(m + 24, 4))[0]
            body = rd(va, min(ln, 256)) if va else b""
            msgs.append(dict(core=core, box=box, len=ln, flags=fl, timeout=tmo, body=body))
            return 1

        def memfn(n):
            d, s, c = reg(0), reg(1), reg(2)
            if n == "__memzero": mu.mem_write(d, bytes(s))
            elif n == "memset": mu.mem_write(d, bytes([s & 255]) * c)
            else: mu.mem_write(d, rd(s, c))
            return d

        def code(uc, addr, size, _):
            if addr in ops:
                v = ops[addr]()
            else:
                n = addr2name.get(addr)
                if n is None:
                    return
                calls.append(n)
                if ret and n in ret:
                    v = ret[n](mu, reg) if callable(ret[n]) else ret[n]
                elif n == "host_notify_npuMbox": v = mbox()
                elif n in ("__memzero", "memset", "memcpy", "memmove"): v = memfn(n)
                elif n in ("__kmalloc", "kmem_cache_alloc", "vmalloc", "__alloc_skb"): v = alloc(0x10000)
                elif n == "get_gdmpSram_dev": v = HEAP + 0x800000
                elif n == "__aeabi_uidiv": v = reg(0) // max(reg(1), 1)
                else: v = 0
            uc.reg_write(R[0], v & 0xffffffff)      # the stub itself is "bx lr"
        mu.hook_add(UC_HOOK_CODE, code)
        # structures that do not exist here read as zero
        def unmapped(uc, typ, addr, size, value, _):
            uc.mem_map(addr & ~0xffff, 0x20000 if (addr & 0xffff) + size > 0x10000 else 0x10000)
            return True
        mu.hook_add(UC_HOOK_MEM_UNMAPPED, unmapped)
        fin = STUB + 0x1fff00
        mu.reg_write(UC_ARM_REG_SP, STACK + 0xf0000); mu.reg_write(UC_ARM_REG_LR, fin)
        for i, v in enumerate(args):
            mu.reg_write(R[i], v)
        if setup:
            setup(self, mu)
        try:
            mu.emu_start(self.sym[name], fin, count=limit)
        except UcError as e:
            msgs.append(dict(stop="%s at 0x%x (last calls %s)" % (e, mu.reg_read(UC_ARM_REG_PC) - self.sec_base(name), calls[-4:])))
        self.calls = calls
        return msgs

    def sec_base(self, name):
        a = self.sym[name]
        return next(b for b, d in self.sec.values() if b <= a < b + len(d))


def show(msgs):
    for m in msgs:
        if "stop" in m:
            print("   stopped: " + m["stop"]); continue
        b = m["body"]
        head = b[0] if b else 0
        fid = struct.unpack_from("<I", b, 4)[0] if len(b) >= 8 else 0
        data = struct.unpack_from("<%dI" % ((len(b) - 8) // 4), b, 8) if len(b) > 8 else ()
        last = max([i for i, x in enumerate(data) if x], default=-1)
        print("   core %d mbox %d len %3d wait %d  if %d %-10s id %-2d data %s" % (
            m["core"], m["box"], m["len"], m["flags"] & 1, head & 15,
            TYPES.get(head >> 4, "type%d" % (head >> 4)), fid,
            " ".join("+%d=0x%x" % (4 * i, x) for i, x in enumerate(data[:last + 1]) if x) or "(zero)"))


def main():
    m = Module(sys.argv[1])
    big = HEAP + 0x100000

    def on(mod, mu):
        mu.mem_write(mod.und.get("npuOffloadEn") or mod.sym["npuOffloadEn"], b"\1\0\0\0")
        # pointers inside the fake adapter lead to more zeroed heap
    names = sys.argv[2:] or ["wifi_offload_init_npu"]
    # accessors of the Wi-Fi driver itself: give them separate zeroed areas
    ret = {"hc_get_os_cookie": big, "hc_get_hdev_privdata": big + 0x100000,
           "hc_get_hif_ctrl": big + 0x200000, "get_default_wdev": big + 0x300000,
           "HcGetBandByWdev": 0, "printk": 0}
    for n in names:
        def setup(mod, mu):
            on(mod, mu)
            # hif_ctrl + 0xa0 -> struct with the device at + 0xcc
            mu.mem_write(big + 0x200000 + 0xa0, struct.pack("<I", big + 0x380000))
            mu.mem_write(big + 0x380000 + 0xcc, struct.pack("<I", big + 0x390000))
        print("== " + n)
        show(m.run(n, (big, big + 0x400000, big + 0x500000, big + 0x600000), setup, ret))


if __name__ == "__main__":
    main()
