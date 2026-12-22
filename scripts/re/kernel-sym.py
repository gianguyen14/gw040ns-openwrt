#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research helper: find an exported kernel symbol in a stock FIT image and
disassemble it (capstone). Works on the user's own firmware only; nothing is
written next to the input. The kernel is the first LZMA stream in the FIT; the
exported-symbol table is located by the name pointers (the load delta is
derived from the string offsets of three known names).

usage: python3 -I kernel-sym.py kernel_fit.bin SYMBOL [ninsns]"""
import lzma, re, struct, sys
import capstone

def main():
    fit, name = sys.argv[1], sys.argv[2].encode()
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    raw = open(fit, "rb").read()
    d = None
    for m in re.finditer(b"\x5d\x00\x00", raw):
        try:
            d = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(raw[m.start():])
            if len(d) > 1 << 20:
                break
        except lzma.LZMAError:
            continue
    if d is None:
        sys.exit("no kernel stream found")
    w = struct.unpack("<%dI" % (len(d) // 4), d[:len(d) // 4 * 4])
    pos = {}
    for i, x in enumerate(w):
        pos.setdefault(x, []).append(i)

    def entries(nm):
        """(delta, value) for every {value, name_ptr} pair that names nm"""
        out = []
        for m in re.finditer(re.escape(nm) + b"\x00", d):
            so = m.start()
            for x in set(w):
                base = x - so
                if base & 0xfff or not 0xbf000000 < base < 0xc2000000:
                    continue
                for j in pos[x]:
                    v = w[j - 1]
                    if base <= v < base + len(d):
                        out.append((base, v))
        return out

    # the delta that most reference names agree on is the load delta
    votes = {}
    for ref in (b"printk", b"__ECNT_HOOK", b"kmalloc", b"msleep"):
        for base, _ in set(entries(ref)):
            votes[base] = votes.get(base, 0) + 1
    if not votes:
        sys.exit("load delta not found")
    delta = max(votes, key=votes.get)
    hits = [v for b, v in entries(name) if b == delta]
    if not hits:
        sys.exit("symbol not located")
    va = min(hits)          # text sits below the string tables
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
    print("# %s at 0x%08x (delta 0x%x)" % (name.decode(), va, delta))
    for i in md.disasm(d[va - delta:va - delta + 4 * n], va):
        print("0x%08x  %s %s" % (i.address, i.mnemonic, i.op_str))

main()
