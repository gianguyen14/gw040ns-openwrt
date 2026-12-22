#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Random operation sequences against the PPE gate model (ppe_ref_model.py).

Invariant: an entry that was not bound since the last wipe never forwards a
packet, for an engine that may hold a write back for up to RETIRE_MS. For
longer delays, and for SRAM entries, the table ring alone cannot give that (the
controls show it); the audit then bounds the time such an entry can forward to
one period.

usage: fuzz_ppe_gate.py [--runs N] [--seed S]"""
import argparse, os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "twin"))
import ppe_ref_model as m

IDX = [m.SRAM_N + i for i in range(4)]


class Held(m.Ppe):
    """'unbounded' profiles hold a write until the adversary lets it go, at the
    latest hold_ms after the packet."""
    hold_ms = m.RETIRE_MS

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
                       self.now - w[4] >= self.hold_ms * 1000 - 1000]:
                self._land(wb[:4])
                self.inflight.remove(wb)

    def release_one(self, rng):
        late = [w for w in self.inflight if w[2] is None]
        if late:
            wb = rng.choice(late)
            self._land(wb[:4])
            self.inflight.remove(wb)


def run(prof, rng, ring=True, hold_ms=m.RETIRE_MS, audit=False, sram=False, steps=40):
    """hold_ms up to RETIRE_MS: a stale entry must never forward. Longer, or
    with SRAM entries: it may, but not once an audit has run since it landed."""
    h = Held(m.PROFILES[prof])
    h.hold_ms = hold_ms
    d = m.Driver(h, sram_n=2, dram_idx=IDX)
    d.two_tables, d.sram_on = ring, sram
    if d.flush() == "EIO":
        return None
    idx = IDX + ([0, 1] if sram else [])
    valid, log, next_audit = {}, [], h.now + m.AUDIT_MS * 1000
    stale = None
    for _ in range(steps):
        op = rng.choice(("bind", "packet", "packet", "packet", "flush", "stop",
                         "late", "late", "tick", "age") if hold_ms <= m.RETIRE_MS else
                        # reach the reuse of a table: writes held to the end
                        ("bind", "bind", "packet", "packet", "flush", "flush",
                         "flush", "tick", "tick", "age"))
        i = rng.choice(idx)
        log.append((op, i))
        if audit and h.now >= next_audit:
            d.audit()
            next_audit = h.now + m.AUDIT_MS * 1000
            stale = None
        if op == "bind":
            if i not in valid:
                gem = rng.randrange(1, 4096)
                if d.bind(i, m.entry(m.ST_BIND, gem=gem, tcont=1)):
                    valid[i] = gem
        elif op == "packet":
            g = h.packet(i)
            if g not in (None, "cpu") and valid.get(i) != g:
                stale = stale or h.now
                if not audit or h.now - stale > m.AUDIT_MS * 1000:
                    return "stale entry %d forwarded on GEM %d after %s" % (i, g, log[-8:])
        elif op == "stop":
            d.quiesce()
            valid.clear()
        elif op == "flush":
            valid.clear()
            d.flush()
            stale = None
            next_audit = h.now + m.AUDIT_MS * 1000
        elif op == "late":
            h.release_one(rng)
        elif op == "tick":
            h.tick(rng.choice((10, 1000, 30_000, 400_000)))
        elif op == "age":
            h.age(i)                    # same binding: still valid until a wipe
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=400)
    ap.add_argument("--seed", type=int, default=7523)
    a = ap.parse_args()
    # (name, arguments, must hold)
    modes = (("ring, writes held up to the rest time", {}, True),
             ("one table", dict(ring=False), False),
             ("ring, writes held up to 5 s", dict(hold_ms=5000, steps=150), False),
             ("ring and audit, writes held up to 5 s", dict(hold_ms=5000, audit=True, steps=150), True),
             ("ring with SRAM entries", dict(sram=True), False),
             ("ring and audit with SRAM entries, up to 5 s",
              dict(sram=True, audit=True, hold_ms=5000, steps=150), True))
    rc = 0
    for name, kw, hold in modes:
        broken = 0
        for prof in m.PROFILES:
            for n in range(a.runs):
                seed = "%d/%s/%d" % (a.seed, prof, n)
                e = run(prof, random.Random(seed), **kw)
                broken += e is not None
                if e and hold:
                    print("FAIL %s, seed %s: %s" % (name, seed, e))
                    break
        ok = not broken if hold else broken > 0
        rc |= not ok
        print("%s %s: %d of %d sequences broken%s" % (
            "ok  " if ok else "FAIL", name, broken, a.runs * len(m.PROFILES),
            "" if hold else " (control, must be > 0)"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
