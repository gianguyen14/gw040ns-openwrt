#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Random operation sequences against the PPE gate model (ppe_ref_model.py).

Invariant: an entry that was not bound since the last wipe never forwards a
packet. Checked for the DRAM entries in every hardware profile with the table
ring, for an engine that may hold a write back for up to RETIRE_MS. SRAM
entries are left out: they are the documented residual (PPE-AB-03). The
one-table driver must break the invariant somewhere, otherwise the fuzzer finds
nothing.

usage: fuzz_ppe_gate.py [--runs N] [--seed S]"""
import argparse, os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "twin"))
import ppe_ref_model as m

IDX = [m.SRAM_N + i for i in range(4)]


class Bounded(m.Ppe):
    """'unbounded' profiles hold a write until the adversary lets it go, but
    no longer than RETIRE_MS: that is the bound the driver relies on."""

    def packet(self, idx):
        n = len(self.inflight)
        r = super().packet(idx)
        for wb in self.inflight[n:]:
            wb.append(self.now)
        return r

    def tick(self, us):
        while us > 0:
            step = min(us, 1000)
            super().tick(step)
            us -= step
            for wb in [w for w in self.inflight if w[2] is None and
                       self.now - w[4] >= m.RETIRE_MS * 1000 - 1000]:
                self._land(wb[:4])
                self.inflight.remove(wb)

    def release_one(self, rng):
        late = [w for w in self.inflight if w[2] is None]
        if late:
            wb = rng.choice(late)
            self._land(wb[:4])
            self.inflight.remove(wb)


def run(prof, rng, ring, steps=40):
    h = Bounded(m.PROFILES[prof])
    d = m.Driver(h, sram_n=2, dram_idx=IDX)
    d.two_tables = ring
    d.flush()
    valid, log = {}, []
    for _ in range(steps):
        op = rng.choice(("bind", "packet", "packet", "packet", "flush", "stop",
                         "late", "late", "tick", "age"))
        i = rng.choice(IDX)
        log.append((op, i))
        if op == "bind":
            if not d.quiesced and not d.fault and i not in valid:
                valid[i] = rng.randrange(1, 4096)
                h.dma_wr(i, m.entry(m.ST_BIND, gem=valid[i], tcont=1))
        elif op == "packet":
            g = h.packet(i)
            if g not in (None, "cpu") and valid.get(i) != g:
                return "stale entry %d forwarded on GEM %d after %s" % (i, g, log[-8:])
        elif op == "stop":
            d.quiesce()
            valid.clear()
        elif op == "flush":
            valid.clear()
            d.flush()
        elif op == "late":
            h.release_one(rng)
        elif op == "tick":
            h.tick(rng.choice((10, 1000, 30_000)))
        elif op == "age":
            h.age(i)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=400)
    ap.add_argument("--seed", type=int, default=7523)
    a = ap.parse_args()
    bad, control = 0, 0
    for prof in m.PROFILES:
        for n in range(a.runs):
            seed = "%d/%s/%d" % (a.seed, prof, n)
            e = run(prof, random.Random(seed), True)
            if e:
                bad += 1
                print("FAIL seed %s: %s" % (seed, e))
                break
            control += run(prof, random.Random(seed), False) is not None
    print("%d sequences, %d broken with the table ring, %d with one table" %
          (a.runs * len(m.PROFILES), bad, control))
    if not control:
        print("FAIL: the one-table control never broke the invariant")
    return 1 if bad or not control else 0


if __name__ == "__main__":
    sys.exit(main())
