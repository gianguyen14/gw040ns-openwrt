#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""sysupgrade from one image to another on the EN7523 QEMU twin, from NAND and with
the real tools of the running image: do the settings survive, is the image in slot B
what was given, and was nothing outside slot B written?

usage: hil_sysupgrade.py --qemu QEMU --nand BASE --old OLD.bin --new NEW.bin [-n]
                         [--downgrade] [--hwnat] [--boot-en]
  --nand       raw image (2048+96) with the partition layout of the board. It is
               copied; its slot B is replaced by OLD, its slot A by NEW, which is where
               the running system takes the file from
  -n           sysupgrade -n: the settings must be gone
  --hwnat      OLD leaves flow_offloading_hw=1 on flash, as "enable" of v1.3.0-rc3 does: NEW must
               have it off from the first boot on
  --downgrade  NEW is older than v1.3.0-rc2. Those overwrite settings at the first boot
               and lose the overlay at the second: only see that it comes up

The twin gets the kernel from outside, so the boot loader and its choice of slot are not
part of this test. MODEL-TESTED only."""
import argparse, hashlib, lzma, os, re, struct, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from hil_overlay import Box, Flash, PAGE, PPB, RAW

# settings a user may have, and what -n must bring back (None: anything else)
SET = {"system.@system[0].hostname": ("KEEPME", "GW040-NS"), "system.@system[0].timezone": ("CET-1", "ICT-7"),
       "omci.main.olt_profile": ("huawei", "generic"), "omci.main.olt_profile_force": ("zte", "unspecified"),
       "firewall.@defaults[0].flow_offloading": ("0", "1"), "network.lan.ipaddr": ("192.168.77.1", None)}
SLOT_A, SLOT_B, SLOT = 0xc0000, 0x1ec0000, 0x1e00000


def split(path, out):
    """kernel and device tree out of the FIT behind the HDR2 header"""
    d = open(path, "rb").read()
    b = d[256:]
    h = struct.unpack(">10I", b[:40])
    assert d[:4] == b"HDR2" and h[0] == 0xd00dfeed, path + ": not an HDR2 image"
    st, p, node = b[h[3]:h[3] + h[8]], h[2], []
    while True:
        t = struct.unpack(">I", b[p:p + 4])[0]; p += 4
        if t == 1:
            e = b.index(b"\0", p); node.append(b[p:e].decode()); p = (e + 4) & ~3
        elif t == 2:
            node.pop()
        elif t == 3:
            n, o = struct.unpack(">2I", b[p:p + 8]); v = b[p + 8:p + 8 + n]; p = (p + 11 + n) & ~3
            if st[o:st.index(b"\0", o)] == b"data":
                if "kernel" in node[-1]:
                    v = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(v)
                    open(out + ".Image", "wb").write(v)
                elif "fdt" in node[-1]:
                    open(out + ".dtb", "wb").write(v)
        elif t == 9:
            return d
        elif t != 4:
            raise SystemExit(path + ": bad device tree")


def place(nand, off, img):
    for i in range(SLOT // PAGE):
        pg = img[i * PAGE:(i + 1) * PAGE].ljust(PAGE, b"\xff")
        o = (off // PAGE + i) * RAW
        nand[o:o + RAW] = pg + b"\xff" * (RAW - PAGE)


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "nand", "old", "new"):
        ap.add_argument("--" + o, required=True)
    ap.add_argument("-n", dest="wipe", action="store_true")
    ap.add_argument("--downgrade", action="store_true")
    ap.add_argument("--hwnat", action="store_true")
    ap.add_argument("--boot-en", action="store_true")
    a = ap.parse_args()
    if a.boot_en:
        a.keep_en, a.twin = True, hf.port_props("works", True, False)
    a.one_port, errs = True, []
    ok = lambda c, w: hf.expect(errs, c, w)
    tmp = tempfile.TemporaryDirectory()
    t = lambda f: os.path.join(tmp.name, f)
    old, new = split(a.old, t("old")), split(a.new, t("new"))
    nand = bytearray(open(a.nand, "rb").read())
    place(nand, SLOT_B, old); place(nand, SLOT_A, new)
    open(t("nand"), "wb").write(nand); del nand
    a.machine = "en7523-gw040ns,pdidr=2,hir=12,nand-image=%s,cow-file=%s" % (t("nand"), t("cow"))
    name = "uci get system.@system[0].hostname"
    ovl = "awk '$2 == \"/overlay\" {print $3}' /proc/mounts | tail -1"

    a.kernel, a.dtb = t("old.Image"), t("old.dtb")
    g = Box(a)
    try:
        print("  old image: hostname=%s overlay=%s" % (g.val(name), g.val(ovl)), flush=True)
        ok(g.val(ovl) == "jffs2", "old image: no overlay on flash")
        # v1.2.0 has no system section after its first boot
        g.sh("touch /etc/config/system; uci -q get system.@system[0] || uci add system system; "
             "uci -q get network.lan || { touch /etc/config/network; uci set network.lan=interface; }")
        for k, v in SET.items():
            g.sh("uci set %s=%s" % (k, v[0]))
        if a.hwnat:
            g.sh("uci set firewall.@defaults[0].flow_offloading_hw=1")
        g.sh("uci commit; sync")
        for k, v in SET.items():
            ok(g.val("uci get " + k) == v[0], "old image: %s not stored" % k)
        num = g.val("sed -n 's/^mtd\\([0-9]*\\):.*\"tclinux\"$/\\1/p' /proc/mtd")
        g.sh("dd if=/dev/mtdblock%s bs=64k count=%d 2>/dev/null | head -c %d > /tmp/new.bin"
             % (num, (len(new) + 65535) // 65536, len(new)), 300)
        ok(g.val("sha256sum < /tmp/new.bin | cut -c1-64") == hashlib.sha256(new).hexdigest(), "copy of the new image")
        g.sh("sysupgrade -T /tmp/new.bin; echo RC=$?", 300)
        ok("RC=0" in g.buf, "sysupgrade -T: " + g.buf[-300:])
        if errs:
            raise RuntimeError
        g.buf = ""
        os.write(g.m, b"sysupgrade -v %s/tmp/new.bin\n" % (b"-n " if a.wipe else b""))
        try:
            g.pump(420, lambda: g.p.poll() is not None)
        except OSError:                 # the console went away: it has rebooted
            g.p.wait(20)
        ok(g.p.poll() is not None, "no reboot after sysupgrade: " + g.buf[-600:])
    except RuntimeError:
        pass
    finally:
        g.close()

    if not errs:
        fl = Flash(t("nand"), t("cow"))
        pages = fl.pages()
        out = [p for p in pages if not SLOT_B <= p * PAGE < SLOT_B + SLOT]
        ok(not out, "%d pages written outside slot B, first at 0x%x" % (len(out), min(out or [0]) * PAGE))
        # "mtd -j" puts the settings at the first end marker on a block boundary
        n = next(o for o in range(0, len(new), PAGE * PPB) if new[o:o + 4] == b"\xde\xad\xc0\xde")
        first = SLOT_B // PAGE
        got = b"".join(d[:PAGE] for b in range(first // PPB, first // PPB + -(-n // (PAGE * PPB))) for _, d in fl.block(b, pages))
        ok(got[:n] == new[:n], "slot B does not hold the new image")
        print("  %d pages written, all in slot B: %s; first %d bytes of the image in place: %s" % (len(pages), not out, n, got[:n] == new[:n]))
        a.kernel, a.dtb = t("new.Image"), t("new.dtb")
        for what in ("first boot", "second boot")[:1 if a.downgrade else 2]:
            g = Box(a)
            try:
                o, bad = g.val(ovl), []
                for k, v in SET.items():
                    is_, want = g.val("uci -q get " + k), v[a.wipe]
                    if not a.downgrade and (is_ != want if want else is_ == v[0]):
                        bad.append("%s=%s" % (k, is_))
                f = g.val("ls /tmp/.gw040ns-overlay-fallback /tmp/.fstools-overlay-recovery 2>/dev/null")
                n = "settings not compared" if a.downgrade else "%d of %d settings as expected" % (len(SET) - len(bad), len(SET))
                print("  new image, %-11s overlay=%s, %s" % (what, o, n), flush=True)
                ok(o == "jffs2" and (a.downgrade or not f), "%s: overlay %s, fallback %r" % (what, o, f))
                ok(not bad, "%s: %s" % (what, ", ".join(bad)))
                ok(g.val("uci -q get firewall.@defaults[0].flow_offloading_hw") == "0", what + ": hardware offload not off")
                ok(g.val("ubus list 2>/dev/null | grep -c '^network$'") == "1", what + ": no network service")
                g.sh("sync; sleep 3; sync")
            finally:
                g.close()
    errs += hf.KLOG
    print("%s sysupgrade%s\nRESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS", "".join("\n  - " + e for e in errs),
                                                       "FAIL" if errs else "PASS"))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
