#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Broken and hostile OMCI from the OLT side, on the EN7523 QEMU twin in O5: random
bytes, wrong lengths, valid headers with random attributes, uploads and table reads out
of order, valid messages with bits changed. The ONU must go on answering and the kernel
must have nothing to say. Meant for a kernel with KASAN and UBSAN.

"Reboot" is left out: the ONU does what it is told there.

usage: hil_omci_fuzz.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND
                        [--count N] [--seed N]
MODEL-TESTED only."""
import argparse, os, random, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf, hil_gpon_flow as gp

OMCC = 87
CREATE, DELETE, SET, GET, UPLOAD, UPLOAD_NEXT, RESET = 4, 6, 8, 9, 13, 14, 15
REBOOT = 25
ACTIONS = [a for a in range(32) if a != REBOOT]
CLASSES = [2, 5, 6, 7, 11, 24, 44, 45, 46, 47, 49, 52, 53, 58, 78, 79, 82, 84, 130, 131, 133, 134, 137, 138, 148, 157, 158,
           171, 241, 256, 257, 262, 263, 264, 266, 267, 268, 272, 273, 274, 277, 278, 280, 281, 287, 290, 296, 297, 309,
           310, 311, 312, 329, 330, 332, 340, 425, 65529, 65535]
ENTITIES = [0, 1, 2, 3, 0x0101, 0x0104, 0x0601, 0x8000, 0x8001, 257, 0xffff]


class Gen:
    def __init__(self, seed):
        self.r, self.tci, self.kept = random.Random(seed), 1000, []

    def base(self, act, cls, ent, body, ar=0x40):
        self.tci = self.tci % 0x7fff + 1
        return struct.pack("!HBBHH", self.tci, ar | act, 0x0a, cls, ent) + body[:32].ljust(32, b"\0") + struct.pack("!I", 40)

    def ext(self, act, cls, ent, body, claim=None):
        self.tci = self.tci % 0x7fff + 1
        return struct.pack("!HBBHHH", self.tci, 0x40 | act, 0x0b, cls, ent, len(body) if claim is None else claim) + body

    def body(self, n):
        r = self.r
        k = r.randrange(4)
        if k == 0:
            return r.randbytes(n)
        if k == 1:
            return (struct.pack("!H", r.choice((0xffff, 0x8000, 0x4000, 0x0001, 0, r.getrandbits(16)))) + r.randbytes(n))[:n]
        if k == 2:
            return bytes([r.choice((0, 0xff))]) * n
        return b"".join(struct.pack("!H", r.choice(ENTITIES + CLASSES)) for _ in range(n // 2 + 1))[:n]

    def one(self):
        r = self.r
        act = r.choice((CREATE, SET, GET, r.choice(ACTIONS)))
        cls = r.choice(CLASSES) if r.random() < .95 else r.getrandbits(16)
        ent = r.choice(ENTITIES) if r.random() < .8 else r.getrandbits(16)
        k = r.randrange(10)
        if k < 5:
            m = self.base(act, cls, ent, self.body(32))
            self.kept = (self.kept + [m])[-50:]
        elif k == 5:                            # extended, right length
            m = self.ext(act, cls, ent, self.body(r.choice((0, 1, 2, 3, 31, 33, 200, 1000, 1960, 1970))))
        elif k == 6:                            # extended, wrong length
            m = self.ext(act, cls, ent, self.body(r.randrange(64)), r.choice((0, 1, 65535, 65526, 1970, 1971, r.getrandbits(16))))
        elif k == 7:                            # any bytes, any size the ring takes
            m = r.randbytes(r.choice((1, 3, 4, 7, 8, 9, 10, 43, 44, 45, 47, 48, 49, r.randrange(1, 1990))))
        elif k == 8 and self.kept:              # an earlier one, some bits changed
            m = bytearray(r.choice(self.kept))
            for _ in range(r.randrange(1, 6)):
                m[r.randrange(len(m))] ^= 1 << r.randrange(8)
            m = bytes(m)
        else:                                   # uploads and table reads out of order
            a = r.choice((UPLOAD, UPLOAD_NEXT, UPLOAD_NEXT, 11, 12, 26, 26, RESET if r.random() < .05 else GET))
            m = self.base(a, r.choice((2, cls)), 0 if r.random() < .7 else ent, struct.pack("!H", r.choice((0, 1, 5, 400, 65535, r.getrandbits(16)))))
        return m if len(m) < 3 or m[2] & 31 != REBOOT else m[:2] + bytes([m[2] ^ 1]) + m[3:]


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "olt", "kernel", "dtb", "nand"):
        ap.add_argument("--" + o, required=True)
    ap.add_argument("--count", type=int, default=20000); ap.add_argument("--seed", type=int, default=7523)
    a = ap.parse_args()
    a.one_port, errs = True, []
    ok = lambda c, w: hf.expect(errs, c, w)
    g, wan, olt, p, o5 = gp.bring_up(a)
    gen = Gen(a.seed)

    def put(m):
        wan.twin.sendall(struct.pack("<III", len(m), 1 << 30 | 1 << 8 | OMCC << 14, 2 << 20 | 0x7fff) + m)

    def alive(tries=10):
        """does it answer a Get of ONT-G?"""
        for _ in range(tries):
            wan.omci.clear()
            m = gen.base(GET, 256, 0, b"\x80\0")
            put(m)
            if g.pump(3, lambda: any(f[:2] == m[:2] and f[2] & 0x3f == 0x20 | GET for f in list(wan.omci))):
                return True
        return False
    done = 0
    try:
        ok(alive(), "no answer before the test")
        while done < a.count and not errs:
            for _ in range(500):
                put(gen.one()); done += 1
                if done % 5 == 0:
                    g.pump(0.02)                # the ring of the ONU is small
            ok(alive(), "no answer after %d messages, seed %d" % (done, a.seed))
            n = g.val("dmesg | grep -cE '%s'" % hf.COMPLAINT)
            ok(n == "0", "kernel complaint within 500 messages before %d, seed %d" % (done, a.seed))
        t = g.sh("omcictl status")
        print("  %d messages; %s" % (done, ", ".join(" ".join(l.split()) for l in t.splitlines() if "rx" in l.lower() or "error" in l.lower())[:300]))
        put(gen.base(RESET, 2, 0, b""))
        ok(alive(), "no answer after a MIB reset")
        ok("RC=0" in g.sh("omcictl apply; echo RC=$?"), "omcictl apply")
    finally:
        g.close(); olt.kill(); errs += hf.KLOG
    print("%s OMCI fuzz%s\nRESULT %s (MODEL-TESTED)" % (("FAIL", "".join("\n  - " + e for e in errs), "FAIL") if errs else ("PASS", "", "PASS")))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
