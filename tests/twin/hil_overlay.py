#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Do the settings survive? Full image from NAND on the EN7523 QEMU twin, damage
between two boots, then a look at what is left:

  erased  the first block of rootfs_data is empty, as after a power cut while JFFS2
          erased it. What it held moves to a free block first (JFFS2 does not care
          where a block is), so no data is lost by the test itself
  state   the .fs_state link is gone
  ecc     the first page of a block with data has an uncorrectable ECC error: the
          overlay is still mounted, the kernel says so

Already the plain reboot is a test: with the clean marker in OOB bytes that share an
ECC codeword with the page (Linux without patch 960), the twin's W25N01KV reports -74 at
the next mount.

usage: hil_overlay.py --qemu QEMU --kernel Image --dtb DTB --nand NAND [--expect-loss]
  --expect-loss   the control: an image without the fixes must lose the settings
MODEL-TESTED only."""
import argparse, os, re, struct, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf

PAGE, RAW, PPB = 2048, 2144, 64
HEAD = struct.Struct("<IIB3x")
RECS = [HEAD.size + n for n in (RAW, 2176)]     # the twin before and after it learned chips with 128 spare bytes
MAGIC, F_ECC = 0x574f4345, 4
SLOT_B = 0x1ec0000


class Flash:
    """base image plus the write log of the twin"""

    def __init__(self, base, log):
        self.base, self.log = open(base, "rb"), log

    @staticmethod
    def size(d):
        """length of a record in the log"""
        for n in RECS:
            if len(d) % n == 0 and all(HEAD.unpack_from(d, o)[0] == MAGIC for o in range(0, len(d), n)):
                return n
        raise SystemExit("FAIL: unknown format of the write log")

    def pages(self):
        r = {}
        if os.path.exists(self.log):
            d = open(self.log, "rb").read()
            size = self.size(d)
            for o in range(0, len(d) - size + 1, size):
                m, p, f = HEAD.unpack_from(d, o)
                assert m == MAGIC
                r[p] = (f, d[o + HEAD.size:o + HEAD.size + RAW])
        return r

    def block(self, n, p=None):
        p = self.pages() if p is None else p
        out = []
        for i in range(n * PPB, (n + 1) * PPB):
            if i in p:
                out.append(p[i])
            else:
                self.base.seek(i * RAW); out.append((0, self.base.read(RAW)))
        return out

    def write(self, page, flags, data):
        n = self.size(open(self.log, "rb").read())
        open(self.log, "ab").write(HEAD.pack(MAGIC, page, flags) + data.ljust(n - HEAD.size, b"\0"))


class Box(hf.Guest):
    def setup(self, one_port):
        for _ in range(20):
            self.k += 1; self.buf = ""
            os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)):
                break
        else:
            raise SystemExit("FAIL: no shell on the console")
        for _ in range(40):
            if "N=0" not in self.sh("echo N=$(logread | grep -c 'init complete')"):
                break
            self.pump(3)
        self.pump(8)


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "kernel", "dtb", "nand"):
        ap.add_argument("--" + o, required=True)
    ap.add_argument("--expect-loss", action="store_true")
    a = ap.parse_args()
    a.one_port = True
    log = os.path.join(tempfile.mkdtemp(), "cow")
    a.machine = "en7523-gw040ns,pdidr=2,hir=12,nand-image=%s,cow-file=%s" % (a.nand, log)
    fl, errs = Flash(a.nand, log), []
    name = "uci get system.@system[0].hostname"
    ovl = "awk '$2 == \"/overlay\" {print $3}' /proc/mounts | tail -1"

    def boot(what, keep=True):
        g = Box(a)
        n, t = g.val(name), g.val(ovl)
        print("  %-34s hostname=%s overlay=%s" % (what, n, t), flush=True)
        if keep:
            hf.expect(errs, (n, t) == ("KEEPME", "jffs2"), "%s: hostname %s, overlay %s" % (what, n, t))
        return g

    g = boot("first boot", False)
    if not a.expect_loss:
        hf.expect(errs, g.val(name) == "GW040-NS" and g.val(ovl) == "jffs2" and g.val("ls /tmp/.gw040ns-overlay-fallback") == "",
                  "first boot: configuration missing or fallback reported")
    g.sh("uci set system.@system[0].hostname=KEEPME; uci commit system; echo mine > /etc/mine; sync; sleep 3; sync")
    num = g.val("sed -n 's/^mtd\\([0-9]*\\):.*rootfs_data.*/\\1/p' /proc/mtd")
    off = int(g.val("cat /sys/class/mtd/mtd%s/offset" % num))
    size = int(g.val("cat /sys/class/mtd/mtd%s/size" % num))
    g.close()
    first = (SLOT_B + off) // (PAGE * PPB) if off < SLOT_B else off // (PAGE * PPB)
    nblk = size // (PAGE * PPB)
    print("  rootfs_data: mtd%s, %d blocks from block %d" % (num, nblk, first))
    if a.expect_loss:
        g = boot("second boot", False)
        n, t = g.val(name), g.val(ovl); g.close()
        ok = (n, t) != ("KEEPME", "jffs2")
        print("RESULT %s: the control %s the settings (MODEL-TESTED)" % ("PASS" if ok else "FAIL", "loses" if ok else "keeps"))
        return not ok
    boot("second boot").close()

    # --- first block erased
    p = fl.pages()
    empty = lambda b: all(d[:PAGE] == b"\xff" * PAGE for _, d in fl.block(b, p))
    if all(d == b"\xff" * RAW for _, d in fl.block(first, p)):
        errs.append("the first block had no clean marker already, nothing to show")
    free = [b for b in range(first + 1, first + nblk) if empty(b)]
    if not free:
        errs.append("no free block")
    else:
        for i, (f, d) in enumerate(fl.block(first, p)):
            fl.write(free[-1] * PPB + i, f, d)
        for i in range(PPB):
            fl.write(first * PPB + i, 0, b"\xff" * RAW)
    boot("first block erased").close()
    boot("and the boot after that").close()

    # --- state link gone
    g = boot("before the link goes")
    hf.expect(errs, g.val("readlink /overlay/.fs_state") == "2", "no state recorded")
    g.sh("rm /overlay/.fs_state; sync; sleep 2; sync"); g.close()
    g = boot("state link gone")
    hf.expect(errs, g.val("readlink /overlay/.fs_state") == "2" and g.val("cat /etc/mine") == "mine", "state not repaired or file lost")
    g.close()

    # --- uncorrectable ECC error
    p = fl.pages()
    used = [b for b in range(first, first + nblk) if fl.block(b, p)[0][1][:2] == b"\x85\x19"]
    hf.expect(errs, bool(used), "no block with data")
    if used:
        f, d = fl.block(used[0], p)[0]
        fl.write(used[0] * PPB, F_ECC, d)
        g = boot("uncorrectable page in block %d" % (used[0] - first))
        hf.expect(errs, g.val("dmesg | grep -c 'clean marker ignored'") not in ("0", None), "the kernel did not report it")
        g.close()
        boot("and the boot after that").close()

    errs += hf.KLOG
    print("%s overlay%s" % ("FAIL" if errs else "PASS", "".join("\n  - " + e for e in errs)))
    print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
