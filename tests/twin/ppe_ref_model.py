#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""
EN7523 PPE register-level reference model + test-vector generator for the
EN7523 QEMU digital twin (v1.3.0-exp3).

What this is
  * A register-level model of the parts of the EN7523 PPE (FE base
    0x1fb50000, PPE1 at FE+0x0c00) that the 950-40 fail-closed gate uses:
    PPE_GLO_CFG (EN, BUSY), the SRAM port (RAM_CTRL / RAM_ENTRY[0..15]),
    the 512-entry SRAM table and the DRAM (coherent DMA) table, FOE entry
    state, the PPE fast path (lookup -> forward / latch -> write-back),
    and aging.
  * A replica of the driver's gate algorithm (airoha_ppe_en7523_flush(),
    exp3) that talks to the model ONLY through MMIO reads/writes and DMA
    table accesses, so the very same access trace can be replayed against
    a QEMU device model or compared with a trace from the real modem.
  * A generator of deterministic test vectors (tests/twin/ppe_vectors.json)
    for each HARDWARE BEHAVIOUR PROFILE (tests/twin/en7523-ppe-twin.json).

What this is not
  Evidence about the hardware. Every behaviour the GW040-NS has not shown
  yet is a profile parameter, and a vector is only "expected" under the
  profile it names. Which profile the silicon follows is what the modem
  checks (tests/twin/run_ppe_vectors.sh --target device) narrow down.

Usage
  ppe_ref_model.py --generate OUT.json   write vectors
  ppe_ref_model.py --check   VEC.json    regenerate and compare (CI)
  ppe_ref_model.py --run                 run every vector, print summary
"""
import argparse
import copy
import json
import sys

# ---- register map (offsets from FE base 0x1fb50000) ----------------------
FE_BASE = 0x1fb50000
PPE1 = 0x0c00
GLO_CFG = PPE1 + 0x200          # 0x0e00
TB_CFG = PPE1 + 0x21c           # 0x0e1c
TB_BASE = PPE1 + 0x220          # 0x0e20
TB_HASH_CFG = PPE1 + 0x250      # 0x0e50
RAM_CTRL = PPE1 + 0x31c         # 0x0f1c
RAM_ENTRY0 = PPE1 + 0x320       # 0x0f20 .. 0x0f5c

GLO_EN = 1 << 0
# GDM ingress classes (REG_GDM_FWD_CFG low 16 bits) and PSE port numbers
GDM1_FWD = 0x0500
GDM2_FWD = 0x1500
FQ_MASK = 0xffff
PSE_CDM1, PSE_GLO, PSE_PPE1, PSE_CDM2 = 0, 1, 4, 5
# en7523_drain_port=auto: the CPU port PPE_DFT_CPORT holds for that GDM
DRAIN_TARGET = {GDM1_FWD: PSE_CDM1, GDM2_FWD: PSE_CDM2}


def fq_all(port):
    return port * 0x1111


GLO_BUSY = 1 << 31
RAM_REQ = 1 << 0
RAM_WR = 1 << 1
RAM_ACK = 1 << 31
RAM_ENTRY_SHIFT = 8
RAM_ENTRY_MASK = 0xffff << 8

# ---- FOE entry (64 bytes = 16 words, IPv4 HNAPT layout, 950-40) ----------
WORDS = 16
SRAM_N = 512
DRAM_N = 16384                  # driver reserves it; vectors touch a few
ST_INVALID, ST_UNBIND, ST_BIND, ST_FIN = 0, 1, 2, 3
IB1_STATE_SHIFT = 28            # AIROHA_FOE_IB1_BIND_STATE GENMASK(29,28)
IB1_TS_MASK = 0x7fff            # AIROHA_FOE_IB1_BIND_TIMESTAMP GENMASK(14,0)
W_IB2 = 4                       # ipv4.ib2   @16
W_DATA = 10                     # ipv4.data  @40  CHANNEL[15:11] = T-CONT
W_L2C = 11                      # ipv4.l2.common @44: vlan1[15:0], etype[31:16] = GEM
W_PPP = 15                      # ipv4.l2.pppoe_id @60 (VERIFIED-STOCK-RE: +60)
IB2_PSE_PORT_SHIFT = 5          # GENMASK(8,5)
IB2_PSE_QOS = 1 << 9
PSE_GDM2 = 2                    # FE_PSE_PORT_GDM2 (GPON)

TABLES = 4                      # EN7523_FOE_TABLES
RETIRE_MS = 1000                # EN7523_PPE_RETIRE_MS
SETTLE_MS = 20                  # EN7523_PPE_SETTLE_MS
AUDIT_MS = 1000                 # EN7523_PPE_AUDIT_MS
BUSY_POLL_US = 100
BUSY_TIMEOUT_MS = 20
CANARY = 0x7523c0de


def entry(state, gem=None, tcont=0, ts=0, ppp=None, vlan=None):
    w = [0] * WORDS
    w[0] = (state << IB1_STATE_SHIFT) | (ts & IB1_TS_MASK)
    if ppp is not None:
        w[W_PPP] = ppp & 0xffff
    if vlan is not None:
        w[W_L2C] |= vlan & 0xffff
    if gem is not None:
        w[W_IB2] = (PSE_GDM2 << IB2_PSE_PORT_SHIFT) | IB2_PSE_QOS
        w[W_DATA] = (tcont & 0x1f) << 11
        w[W_L2C] = (gem & 0xffff) << 16
    return w


def state_of(w):
    return (w[0] >> IB1_STATE_SHIFT) & 3


def gem_of(w):
    """GEM a bound entry egresses on, None when it goes to the CPU."""
    port = (w[W_IB2] >> IB2_PSE_PORT_SHIFT) & 0xf
    if port != PSE_GDM2 or not (w[W_IB2] & IB2_PSE_QOS):
        return None
    return (w[W_L2C] >> 16) & 0xffff


class Profile:
    FIELDS = ("busy_covers_wb", "wb_scope", "late_wb", "wb_delay_ms",
              "sram_stopped", "ack_clear_on_req", "en_clear_stops_lookup",
              "aging")

    def __init__(self, name, **kw):
        self.name = name
        for f in self.FIELDS:
            setattr(self, f, kw[f])


# Keep in sync with en7523-ppe-twin.json "hardware_profiles" (checked).
PROFILES = {
    "believed": Profile("believed", busy_covers_wb=True, wb_scope="full",
                        late_wb="bounded", wb_delay_ms=0.5,
                        sram_stopped="works", ack_clear_on_req=True,
                        en_clear_stops_lookup=True, aging="bind_to_unbind"),
    "busy_short_bounded": Profile("busy_short_bounded", busy_covers_wb=False,
                                  wb_scope="full", late_wb="bounded",
                                  wb_delay_ms=5.0, sram_stopped="works",
                                  ack_clear_on_req=True,
                                  en_clear_stops_lookup=True,
                                  aging="bind_to_unbind"),
    "busy_short_ib1": Profile("busy_short_ib1", busy_covers_wb=False,
                              wb_scope="ib1", late_wb="unbounded",
                              wb_delay_ms=None, sram_stopped="works",
                              ack_clear_on_req=True,
                              en_clear_stops_lookup=True,
                              aging="bind_to_unbind"),
    "busy_short_unbound": Profile("busy_short_unbound", busy_covers_wb=False,
                                  wb_scope="full", late_wb="unbounded",
                                  wb_delay_ms=None, sram_stopped="works",
                                  ack_clear_on_req=True,
                                  en_clear_stops_lookup=True,
                                  aging="bind_to_unbind"),
    "sram_silent": Profile("sram_silent", busy_covers_wb=True,
                           wb_scope="full", late_wb="bounded",
                           wb_delay_ms=0.5, sram_stopped="silent",
                           ack_clear_on_req=True, en_clear_stops_lookup=True,
                           aging="bind_to_unbind"),
    "sram_timeout": Profile("sram_timeout", busy_covers_wb=True,
                            wb_scope="full", late_wb="bounded",
                            wb_delay_ms=0.5, sram_stopped="timeout",
                            ack_clear_on_req=True,
                            en_clear_stops_lookup=True,
                            aging="bind_to_unbind"),
}


class Ppe:
    """Register-level PPE model. Time in microseconds."""

    def __init__(self, profile):
        self.p = profile
        self.now = 0.0
        self.glo = 0
        self.gdm = {GDM1_FWD: fq_all(PSE_PPE1), GDM2_FWD: fq_all(PSE_PPE1)}
        self.ram_ctrl = 0
        self.ram_entry = [0] * WORDS
        self.sram = [[0] * WORDS for _ in range(SRAM_N)]
        self.drams = [{} for _ in range(TABLES)]    # sw_idx -> words
        self.tb = 0                       # which one PPE_TB_BASE points at
        self.inflight = []                # [idx, words, due_us or None, dram]
        self.trace = []
        self.forwarded = []               # (time, idx, gem)

    @property
    def dram(self):
        return self.drams[self.tb]

    # -- MMIO ------------------------------------------------------------
    def rd(self, off):
        if off == GLO_CFG:
            v = self.glo & ~GLO_BUSY
            if self.p.busy_covers_wb and self.inflight:
                v |= GLO_BUSY
        elif off == RAM_CTRL:
            v = self.ram_ctrl
        elif off in self.gdm:
            v = self.gdm[off]
        elif RAM_ENTRY0 <= off < RAM_ENTRY0 + 4 * WORDS:
            v = self.ram_entry[(off - RAM_ENTRY0) // 4]
        else:
            v = 0
        self.trace.append(("rd", off, v))
        return v

    def wr(self, off, val):
        self.trace.append(("wr", off, val))
        if off == GLO_CFG:
            self.glo = val & ~GLO_BUSY
        elif off in self.gdm:
            self.gdm[off] = val
        elif RAM_ENTRY0 <= off < RAM_ENTRY0 + 4 * WORDS:
            self.ram_entry[(off - RAM_ENTRY0) // 4] = val
        elif off == RAM_CTRL:
            self._ram_req(val)
        elif off == TB_BASE:
            self.tb = val % TABLES          # model: table number, not an address

    def _ram_req(self, val):
        if self.p.ack_clear_on_req:
            self.ram_ctrl = val & ~RAM_ACK
        if not (val & RAM_REQ):
            return
        idx = (val & RAM_ENTRY_MASK) >> RAM_ENTRY_SHIFT
        stopped = not (self.glo & GLO_EN)
        if stopped and self.p.sram_stopped == "timeout":
            return                          # never ACKs
        if not (stopped and self.p.sram_stopped == "silent") and idx < SRAM_N:
            if val & RAM_WR:
                self.sram[idx] = list(self.ram_entry)
            else:
                self.ram_entry = list(self.sram[idx])
        self.ram_ctrl |= RAM_ACK

    # -- DMA (coherent DRAM table) -----------------------------------------
    def dma_rd(self, idx):
        return list(self.dram.get(idx, [0] * WORDS))

    def dma_wr(self, idx, words):
        self.dram[idx] = list(words)

    # -- data path / time ---------------------------------------------------
    def _table(self, idx):
        if idx < SRAM_N:
            return self.sram[idx]
        return self.dram.setdefault(idx, [0] * WORDS)

    def packet(self, idx):
        """One packet hashing to idx. Returns the GEM it was forwarded on,
        'cpu' (no PPE forwarding) or None (PPE stopped: CPU path)."""
        if self.gdm[GDM2_FWD] & FQ_MASK != fq_all(PSE_PPE1):
            return "cpu"            # ingress bypasses the PPE (CDM1)
        if not (self.glo & GLO_EN) and self.p.en_clear_stops_lookup:
            return None
        e = self._table(idx)
        if state_of(e) != ST_BIND:
            return "cpu"
        gem = gem_of(e)
        self.forwarded.append((self.now, idx, gem))
        due = None if self.p.late_wb == "unbounded" else \
            self.now + 1000.0 * self.p.wb_delay_ms
        latched = list(e)
        latched[0] = (latched[0] & ~IB1_TS_MASK) | (int(self.now) & IB1_TS_MASK)
        # the bus address is fixed when the write is issued
        self.inflight.append([idx, latched, due, self.dram])
        return gem if gem is not None else "cpu"

    def _land(self, wb):
        idx, words, _, dram = wb[:4]
        t = self.sram[idx] if idx < SRAM_N else \
            dram.setdefault(idx, [0] * WORDS)
        if self.p.wb_scope == "full":
            t[:] = words
        else:
            t[0] = words[0]

    def tick(self, us):
        self.now += us
        keep = []
        for wb in self.inflight:
            if wb[2] is not None and wb[2] <= self.now:
                self._land(wb)
            else:
                keep.append(wb)
        self.inflight = keep

    def release_unbounded(self):
        """Adversary: land every write-back with no deadline now."""
        keep = []
        for wb in self.inflight:
            if wb[2] is None:
                self._land(wb)
            else:
                keep.append(wb)
        self.inflight = keep

    def age(self, idx):
        """Hardware aging of a bound entry (profile 'aging')."""
        e = self._table(idx)
        if self.p.aging == "bind_to_unbind" and state_of(e) == ST_BIND:
            e[0] = (e[0] & ~(3 << IB1_STATE_SHIFT)) | (ST_UNBIND << IB1_STATE_SHIFT)


class Driver:
    """Replica of the 950-40 exp3 gate, MMIO/DMA only."""

    def __init__(self, ppe, sram_n=SRAM_N, dram_idx=()):
        self.h = ppe
        self.sram_n = sram_n
        self.dram_idx = sorted(dram_idx)    # DRAM entries the vector uses
        self.c = dict(flush_runs=0, flushed_entries=0, wipe_retry=0,
                      late_writeback=0, sram_selftest_fail=0,
                      flush_verify_fail=0, engine_busy_timeout=0)
        self.fault = False
        self.quiesced = False
        self.drain = 0                      # en7523_drain
        self.redirected = False
        self.saved = {}
        self.two_tables = False             # 950-41: a ring of tables
        self.retired_at = {}
        self.c2 = dict(table_switches=0, retired_writeback=0)
        self.sram_on = True                 # en7523_sram (driver default 0)
        self.owners = {}                    # slot -> words a flow was bound with
        self.just_retired = None
        self.scan_all = True                # False: the settle check of 950-41

    # SRAM port helpers (airoha_ppe_foe_get_entry_locked / commit_sram_entry)
    def _poll_ack(self):
        for _ in range(10):                 # 10 us step, 100 us timeout
            if self.h.rd(RAM_CTRL) & RAM_ACK:
                return True
            self.h.tick(10)
        return False

    def sram_read(self, idx):
        self.h.wr(RAM_CTRL, (idx << RAM_ENTRY_SHIFT) | RAM_REQ)
        if not self._poll_ack():
            return None
        return [self.h.rd(RAM_ENTRY0 + 4 * i) for i in range(WORDS)]

    def sram_write(self, idx, words):
        for i, w in enumerate(words):
            self.h.wr(RAM_ENTRY0 + 4 * i, w)
        self.h.wr(RAM_CTRL, (idx << RAM_ENTRY_SHIFT) | RAM_WR | RAM_REQ)
        return self._poll_ack()

    def gdm_redirect(self, redirect):
        """airoha_ppe_en7523_gdm_redirect(): GDM1/GDM2 ingress PPE1 <-> CDM1.
        Restore touches only a port that still holds the value we wrote."""
        if redirect == self.redirected:
            return
        for reg in (GDM1_FWD, GDM2_FWD):
            cur = self.h.rd(reg)
            if redirect:
                self.saved[reg] = cur & FQ_MASK
                self.h.wr(reg, (cur & ~FQ_MASK) | fq_all(DRAIN_TARGET[reg]))
            elif cur & FQ_MASK == fq_all(DRAIN_TARGET[reg]):
                self.h.wr(reg, (cur & ~FQ_MASK) | self.saved[reg])
        self.h.tick(20)                     # barrier + readback + drain_us
        self.redirected = redirect

    def engine(self, on):
        if not on and self.drain == 1:
            self.gdm_redirect(True)
        v = self.h.rd(GLO_CFG)
        self.h.wr(GLO_CFG, (v | GLO_EN) if on else (v & ~GLO_EN))
        if on:
            self.gdm_redirect(False)        # EN first, ingress last

    def engine_on(self):
        return bool(self.h.rd(GLO_CFG) & GLO_EN)

    def busy(self):
        return bool(self.h.rd(GLO_CFG) & GLO_BUSY)

    def quiesce(self):
        """airoha_ppe_en7523_quiesce(): atomic stop, wipe is deferred."""
        self.quiesced = True
        self.engine(False)

    def netdev_event(self, kind="ppp"):
        """NETDEV_GOING_DOWN/DOWN/UNREGISTER of a ppp or VLAN netdev."""
        self.quiesce()

    def deinit(self):
        """airoha_ppe_deinit(): engine off, BUSY clear (twice) before the
        coherent table is freed. Returns True when the table may be freed;
        False means it is leaked on purpose (a timeout is not quiescence)."""
        self.engine(False)
        ok = self.wait_idle()
        return ok and not self.busy()

    def probe_wipe(self):
        """airoha_ppe_flush_sram_entries() at probe: False on a port timeout."""
        for i in range(self.sram_n):
            if not self.sram_write(i, [0] * WORDS):
                return False
        return True

    def isolate(self):
        """airoha_ppe_en7523_isolate(): EN cleared and read back 0, BUSY
        clear twice. Reads only, no SRAM port."""
        self.engine_raw(False)
        if self.engine_on():
            return False
        if not self.wait_idle() or self.busy():
            return False
        return not self.engine_on()

    def engine_raw(self, on):
        v = self.h.rd(GLO_CFG)
        self.h.wr(GLO_CFG, (v | GLO_EN) if on else (v & ~GLO_EN))

    def probe(self):
        """airoha_ppe_init() tail: wipe, and on failure isolate or fail.
        Returns (probe_ok, fault, table_leaked)."""
        if self.probe_wipe():
            return True, False, False
        if self.isolate():
            self.fault = True
            return True, True, False
        return False, False, True

    def wait_idle(self):
        waited, ok = 0, True
        while self.h.rd(GLO_CFG) & GLO_BUSY:
            if waited >= BUSY_TIMEOUT_MS * 1000:
                self.c["engine_busy_timeout"] += 1
                ok = False
                break
            self.h.tick(BUSY_POLL_US)
            waited += BUSY_POLL_US
        self.h.tick(1000)                   # usleep_range(1000, 2000)
        return ok

    def wipe(self):
        bound, ok = 0, True
        for i in range(self.sram_n):
            cur = self.sram_read(i) if ok else None
            if cur is None:
                ok = False
            elif state_of(cur) == ST_BIND:
                bound += 1
            if ok and not self.sram_write(i, [0] * WORDS):
                ok = False
        for i in self.dram_idx:
            if state_of(self.h.dma_rd(i)) == ST_BIND:
                bound += 1
            self.h.dma_wr(i, [0] * WORDS)
        return bound

    def count_live(self):
        live, ok = (1 if self.engine_on() else 0), True
        for i in range(self.sram_n):
            w = self.sram_read(i) if ok else None
            if w is None:
                ok = False
                live += 1
            elif state_of(w) != ST_INVALID:
                live += 1
        for i in self.dram_idx:
            if state_of(self.h.dma_rd(i)) != ST_INVALID:
                live += 1
        return live

    def selftest(self):
        if self.sram_n < 2:
            return True
        a, b = self.sram_n - 1, self.sram_n - 2
        pat = [0] + [(CANARY ^ (i * 0x01010101)) & 0xffffffff
                     for i in range(1, WORDS)]
        ok = self.sram_write(a, pat)
        ok = ok and self.sram_write(b, [0] * WORDS)
        if ok:
            r = self.sram_read(a)
            ok = r is not None and r == pat
        ok = self.sram_write(a, [0] * WORDS) and ok
        r = self.sram_read(a)
        return ok and r is not None and not any(r)

    def flush(self, offload_wanted=True):
        self.quiesced = True
        self.engine(False)
        self.wait_idle()
        self.owners.clear()                 # flows go back to pending
        live, flushed, switch_ok = 0, 0, True
        if self.two_tables:
            flushed = self.wipe()
            switch_ok = self.switch_table()
        for t in range(3):
            if t:
                self.c["wipe_retry"] += 1
            if t or not self.two_tables:
                flushed += self.wipe()
            live = self.count_live()
            if not live:
                self.h.tick(SETTLE_MS * 1000)
                live = self.count_live()
                if self.two_tables and self.just_retired is not None and \
                   self.retired_dirty(self.just_retired):
                    self.retire(self.just_retired)
                    live = max(live, 1)
                # 950-46: older tables have had their settle time
                older = self.retired_dirty() if self.two_tables and self.scan_all else 0
                if older:
                    self.c2["retired_writeback"] += older
                    switch_ok = False
                if live or older:
                    self.c["late_writeback"] += 1
            if not live:
                break
            self.wait_idle()
        if not switch_ok:
            live = max(live, 1)
        if not live and not self.selftest():
            self.c["sram_selftest_fail"] += 1
            live = 1
        # exp4: BUSY that never clears means a write-back may still be
        # pending; quiescence cannot be proven, so fail closed
        if not live and self.busy():
            self.c["engine_busy_timeout"] += 1
            live = 1
        self.c["flush_runs"] += 1
        self.c["flushed_entries"] += flushed
        if live:
            self.fault = True
            self.engine(False)
            self.c["flush_verify_fail"] += 1
            self.gdm_redirect(False)        # left off: back to PPE1 ingress
            return "EIO"
        if offload_wanted and not self.fault:
            self.quiesced = False
            self.engine(True)
            return "restarted"
        self.gdm_redirect(False)
        return "left_off"

    def retired_dirty(self, table=None):
        return sum(1 for t in ([table] if table is not None else self.retired_at)
                   if t != self.h.tb
                   for w in self.h.drams[t].values() if w[0])

    def retire(self, t):
        self.h.drams[t].clear()
        self.retired_at[t] = self.h.now

    def switch_table(self):
        """airoha_ppe_en7523_switch_table(): engine stopped. False when the
        engine wrote into any table after it was retired."""
        old, new = self.h.tb, (self.h.tb + 1) % TABLES
        rest = self.retired_at.get(new, -1e18) + RETIRE_MS * 1000 - self.h.now
        if rest > 0:
            self.h.tick(rest)
        dirty = self.retired_dirty()
        self.c2["retired_writeback"] += dirty
        if dirty and self.scan_all:
            return False                    # 950-46: engine stays off
        self.h.drams[new].clear()
        self.h.wr(TB_BASE, new)
        self.retire(old)
        self.just_retired = old
        self.c2["table_switches"] += 1
        return not dirty

    def bind(self, idx, words):
        """airoha_ppe_foe_insert_entry() for a slot the engine offers."""
        if self.quiesced or self.fault or (idx < SRAM_N and not self.sram_on):
            return False
        if idx < SRAM_N:
            self.sram_write(idx, words)
        else:
            self.h.dma_wr(idx, words)
        self.owners[idx] = list(words)
        return True

    def audit(self):
        """airoha_ppe_en7523_audit_work(): a bound slot without the flow that
        bound it latches the fault. True when it did."""
        if self.quiesced or self.fault:
            return False
        for i in (list(range(self.sram_n)) if self.sram_on else []) + self.dram_idx:
            w = self.sram_read(i) if i < SRAM_N else self.h.dma_rd(i)
            if w is None or state_of(w) != ST_BIND:
                continue
            o = self.owners.get(i)
            if o is None or o[1:] != w[1:]:
                self.fault = self.quiesced = True
                self.engine(False)
                return True
        return False

    def commit_bind(self, idx, words):
        """invalidate-first rewrite of a live SRAM entry (commit_entry)."""
        if self.quiesced or self.fault:
            return "refused"
        cur = self.sram_read(idx)
        if cur is not None and state_of(cur) == ST_BIND:
            cur[0] &= ~(3 << IB1_STATE_SHIFT)
            self.sram_write(idx, cur)
        self.sram_write(idx, words)
        return "committed"


# ---- vectors ----------------------------------------------------------------
def v_sram_roundtrip(prof, stopped):
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=4)
    if not stopped:
        h.wr(GLO_CFG, GLO_EN)
    pat = entry(ST_UNBIND, gem=0x123, tcont=3)
    w_ok = d.sram_write(2, pat)
    d.sram_write(1, [0] * WORDS)            # overwrite the data registers
    r = d.sram_read(2)
    return dict(write_ack=w_ok, read_ack=r is not None,
                read_matches=(r == pat))


def v_selftest(prof):
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=8)
    return dict(selftest_pass=d.selftest())


def _bound_world(prof, sram_n=8, dram=(SRAM_N + 5,)):
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=sram_n, dram_idx=dram)
    h.wr(GLO_CFG, GLO_EN)
    d.sram_write(3, entry(ST_BIND, gem=0x101, tcont=1))
    for i in dram:
        h.dma_wr(i, entry(ST_BIND, gem=0x102, tcont=2))
    return h, d


def v_bind_unbind(prof):
    h, d = _bound_world(prof)
    r1 = h.packet(3)
    r2 = d.commit_bind(3, entry(ST_BIND, gem=0x105, tcont=1))
    h.tick(10_000)
    r3 = h.packet(3)
    d.sram_write(3, [0] * WORDS)            # driver unbind/delete
    h.tick(10_000)
    r4 = h.packet(3)
    return dict(fwd_before=r1, commit=r2, fwd_after_rewrite=r3,
                fwd_after_delete=r4)


def v_flush(prof, unbounded_release=False):
    h, d = _bound_world(prof)
    h.packet(3)                              # write-back in flight at stop
    h.packet(SRAM_N + 5)
    res = d.flush()
    if unbounded_release:
        h.release_unbounded()
    after = [h.packet(3), h.packet(SRAM_N + 5)]
    stale = [g for g in after if g not in (None, "cpu")]
    return dict(result=res, fault=d.fault, engine_on=d.engine_on(),
                stale_forwarding_after_flush=bool(stale),
                counters={k: d.c[k] for k in ("wipe_retry", "late_writeback",
                                              "sram_selftest_fail",
                                              "flush_verify_fail")})


def v_aging(prof):
    h, d = _bound_world(prof)
    h.age(3)
    r = d.sram_read(3)
    return dict(state_after_age=state_of(r) if r else None,
                fwd_after_age=h.packet(3))


def v_dma_layout(prof):
    """DRAM table addressing: hw_idx = ppe_dram_entries + sw - sram_n,
    TB_BASE = foe_dma + sram_n * 64 (airoha_ppe_sw_to_hw_idx / hw_init)."""
    sw = SRAM_N + 5
    hw_idx = DRAM_N + sw - SRAM_N
    return dict(entry_size=64, tb_base_offset=SRAM_N * 64,
                sw_idx=sw, hw_idx=hw_idx,
                dma_byte_offset_from_foe_dma=sw * 64)


def _flush_outcome(h, d, res, idxs):
    after = [h.packet(i) for i in idxs]
    stale = [g for g in after if g not in (None, "cpu")]
    return dict(result=res, fault=d.fault, engine_on=d.engine_on(),
                stale_forwarding_after_flush=bool(stale))


def v_omci_cycle(prof):
    """O5 -> O7 -> O5: leaving O5 stops the engine at once, the wipe is
    verified, and the flow binds again after O5 returns."""
    h, d = _bound_world(prof)
    h.packet(3)
    d.quiesce()                              # O5 lost (link callback)
    gap = h.packet(3)                        # packet before the wipe ran
    res = d.flush()
    out = _flush_outcome(h, d, res, [3, SRAM_N + 5])
    rebind = d.commit_bind(3, entry(ST_BIND, gem=0x101, tcont=1))
    out.update(fwd_during_o7_gap=gap, rebind=rebind,
               fwd_after_rebind=h.packet(3) if rebind == "committed" else None)
    return out


def _session_change(prof, field):
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=8)
    h.wr(GLO_CFG, GLO_EN)
    old = entry(ST_BIND, gem=0x101, tcont=1,
                ppp=0x1111 if field == "ppp" else None,
                vlan=35 if field == "vlan" else None)
    d.sram_write(3, old)
    h.packet(3)                              # traffic in flight
    d.netdev_event(field)                    # ppp0 / vlan netdev goes down
    gap = h.packet(3)
    res = d.flush()
    out = _flush_outcome(h, d, res, [3])
    tbl = d.sram_read(3) if not d.fault else None
    out["old_session_in_table"] = bool(tbl and any(tbl))
    new = entry(ST_BIND, gem=0x101, tcont=1,
                ppp=0x2222 if field == "ppp" else None,
                vlan=36 if field == "vlan" else None)
    out["rebind"] = d.commit_bind(3, new)
    out["fwd_during_gap"] = gap
    return out


def v_gem_remap(prof):
    """GEM/T-CONT remap under a live binding: never rewritten in place."""
    h, d = _bound_world(prof)
    h.packet(3)
    d.quiesce()                              # validate_bind(): -EAGAIN + quiesce
    res = d.flush()
    out = _flush_outcome(h, d, res, [3])
    out["rebind_new_gem"] = d.commit_bind(3, entry(ST_BIND, gem=0x105, tcont=1))
    out["fwd_after_rebind"] = h.packet(3) if out["rebind_new_gem"] == "committed" else None
    return out


def v_busy_stuck(prof):
    """BUSY never clears (adversary, any profile): quiescence cannot be
    proven, the gate must latch the fault instead of restarting."""
    p = copy.copy(PROFILES[prof])
    p.busy_covers_wb, p.late_wb, p.wb_delay_ms = True, "unbounded", None
    h = Ppe(p)
    d = Driver(h, sram_n=8)
    h.wr(GLO_CFG, GLO_EN)
    d.sram_write(3, entry(ST_BIND, gem=0x101, tcont=1))
    h.packet(3)
    res = d.flush()
    return dict(result=res, fault=d.fault, engine_on=d.engine_on(),
                busy_timeouts=d.c["engine_busy_timeout"] > 0)


def v_race(prof):
    """bind vs flush: a commit before the wipe is wiped, one after the stop
    flag is refused. Commit and wipe are serialised by ppe_lock."""
    h, d = _bound_world(prof)
    before = d.commit_bind(4, entry(ST_BIND, gem=0x102, tcont=1))
    d.quiesce()
    after = d.commit_bind(5, entry(ST_BIND, gem=0x103, tcont=1))
    res = d.flush()
    out = _flush_outcome(h, d, res, [3, 4, 5, SRAM_N + 5])
    out.update(commit_before_stop=before, commit_after_stop=after)
    return out


def v_unload_reload(prof):
    """rmmod with entries bound: deinit stops the engine; the reload
    starts through the same wipe + verify gate."""
    h, d = _bound_world(prof)
    h.packet(3)
    may_free = d.deinit()
    engine_after_unload = d.engine_on()
    gap = h.packet(3)                        # table kept, engine stopped
    d2 = Driver(h, sram_n=8, dram_idx=(SRAM_N + 5,))   # module reload
    res = d2.flush()
    out = _flush_outcome(h, d2, res, [3, SRAM_N + 5])
    out.update(engine_on_after_unload=engine_after_unload,
               fwd_after_unload=gap, table_may_be_freed=may_free)
    return out


def v_unload_busy_stuck(prof):
    """rmmod while BUSY never clears: the coherent table must NOT be freed
    (the engine may still own it); it is leaked instead."""
    p = copy.copy(PROFILES[prof])
    p.busy_covers_wb, p.late_wb, p.wb_delay_ms = True, "unbounded", None
    h = Ppe(p)
    d = Driver(h, sram_n=8)
    h.wr(GLO_CFG, GLO_EN)
    d.sram_write(3, entry(ST_BIND, gem=0x101, tcont=1))
    h.packet(3)
    may_free = d.deinit()
    return dict(table_may_be_freed=may_free, engine_on=d.engine_on(),
                busy_timeouts=d.c["engine_busy_timeout"] > 0)


def v_drain(prof, mode):
    """en7523_drain A/B: order of the register writes around a stop/restart,
    and whether packets arriving while stopped can still reach the PPE.
    The model only encodes the DRIVER order; that a CDM1 ingress bypasses
    the PPE and drains in-flight work is an UNVERIFIED hardware assumption."""
    h, d = _bound_world(prof)
    d.drain = mode
    h.trace.clear()
    d.quiesce()
    during = h.packet(3)                     # arrives after the stop request
    seq_stop = [(k, o, v) for k, o, v in h.trace
                if k == "wr" and o in (GLO_CFG, GDM1_FWD, GDM2_FWD)]
    res = d.flush()
    wr = [(o, v) for k, o, v in h.trace if k == "wr"
          and o in (GLO_CFG, GDM1_FWD, GDM2_FWD)]
    def first(pred):
        return next((i for i, w in enumerate(wr) if pred(w)), None)
    redir = first(lambda w: w[0] == GDM1_FWD and w[1] & FQ_MASK == fq_all(DRAIN_TARGET[GDM1_FWD]))
    en_off = first(lambda w: w[0] == GLO_CFG and not w[1] & GLO_EN)
    en_on = first(lambda w: w[0] == GLO_CFG and w[1] & GLO_EN)
    back = first(lambda w: w[0] == GDM1_FWD and w[1] & FQ_MASK == fq_all(PSE_PPE1))
    return dict(mode=mode, flush=res,
                redirect_before_en_clear=(redir is not None and en_off is not None and redir < en_off),
                ingress_restored_after_en_set=(back is not None and en_on is not None and back > en_on),
                no_gdm_writes=(redir is None and back is None),
                pkt_during_stop=during,
                gdm_end=[h.gdm[GDM1_FWD], h.gdm[GDM2_FWD]],
                redirected_at_end=d.redirected)


def v_drain_off(prof):
    return v_drain(prof, 0)


def v_drain_on(prof):
    return v_drain(prof, 1)


def v_drain_left_off(prof):
    """drain=1 and the engine is left off after the flush (offload turned
    off meanwhile): ingress must come back to PPE1, the verified state. A
    port reconfigured while redirected must be left alone."""
    h, d = _bound_world(prof)
    d.drain = 1
    d.quiesce()
    h.gdm[GDM2_FWD] = (h.gdm[GDM2_FWD] & ~FQ_MASK) | fq_all(PSE_GLO)
    res = d.flush(offload_wanted=False)
    return dict(flush=res, gdm1_end=h.gdm[GDM1_FWD] & FQ_MASK,
                gdm2_end=h.gdm[GDM2_FWD] & FQ_MASK,
                gdm1_restored=(h.gdm[GDM1_FWD] & FQ_MASK) == fq_all(PSE_PPE1),
                gdm2_reconfigured_kept=(h.gdm[GDM2_FWD] & FQ_MASK) == fq_all(PSE_GLO),
                redirected_at_end=d.redirected)


def v_reprobe(prof):
    """Reprobe after unload. A table leaked because the engine was not
    proven stopped is never reused or re-allocated; a freed one may be."""
    p = copy.copy(PROFILES[prof])
    p.busy_covers_wb, p.late_wb, p.wb_delay_ms = True, "unbounded", None
    h = Ppe(p)
    d = Driver(h, sram_n=8)
    h.wr(GLO_CFG, GLO_EN)
    d.sram_write(3, entry(ST_BIND, gem=0x101, tcont=1))
    h.packet(3)
    leaked = not d.deinit()
    stuck = dict(table_leaked=leaked, reprobe_allowed=not leaked)
    h2 = Ppe(PROFILES[prof])
    d2 = Driver(h2, sram_n=8)
    h2.wr(GLO_CFG, GLO_EN)
    clean_freed = d2.deinit()
    return dict(stuck=stuck,
                clean=dict(table_freed=clean_freed, reprobe_allowed=clean_freed))


def v_keep(prof):
    """exp6 policy (H-01 mitigation): the FOE table is never returned to the
    allocator once handed out. A proven stop keeps it and the next probe
    reuses it zeroed; an unproven stop marks it leaked and refuses a
    re-probe. Either way a late write-back lands in memory the driver still
    owns. Driver-policy model only: it says nothing about whether a late
    write-back exists on silicon."""
    p = copy.copy(PROFILES[prof])
    p.busy_covers_wb, p.late_wb, p.wb_delay_ms = True, "unbounded", None
    h = Ppe(p)
    d = Driver(h, sram_n=8)
    h.wr(GLO_CFG, GLO_EN)
    d.sram_write(3, entry(ST_BIND, gem=0x101, tcont=1))
    h.packet(3)
    leaked = not d.deinit()
    stuck = dict(table_freed=False, table_leaked=leaked,
                 reprobe_allowed=not leaked)
    h2 = Ppe(PROFILES[prof])
    d2 = Driver(h2, sram_n=8)
    h2.wr(GLO_CFG, GLO_EN)
    proven = d2.deinit()
    clean = dict(table_freed=False, table_kept=proven,
                 reprobe_allowed=proven, reuse_zeroed=proven)
    return dict(clean=clean, stuck=stuck, late_write_target="driver-owned")


def _kept_world(prof, policy_drop=False):
    """Unload with a write-back in flight, then the kept table is zeroed at
    the next probe (the exp6 policy). Returns (h, d_new, idx)."""
    h = Ppe(PROFILES[prof])
    idx = SRAM_N + 5
    d = Driver(h, sram_n=8, dram_idx=(idx,))
    h.wr(GLO_CFG, GLO_EN)
    h.dma_wr(idx, entry(ST_BIND, gem=0x102, tcont=2))
    h.packet(idx)                     # write-back of the bound entry in flight
    if policy_drop:                   # firewall rule removed just before
        d.quiesce()
        h.dma_wr(idx, [0] * WORDS)    # in-place invalidate
    d.deinit()
    h.dma_wr(idx, [0] * WORDS)        # memset at the next probe
    return h, Driver(h, sram_n=8, dram_idx=(idx,)), idx


def v_keep_stale(prof, policy_drop=False):
    """NEGATIVE CONTROL: keeping the allocation does not remove stale
    write-back. Late write lands (A) before the probe's flush gate or (B)
    after the gate's last verify. (A) must be cleaned by the gate; (B) is the
    residual only silicon can close: the flow comes back although the table
    was zeroed, and for policy_drop although the firewall rule was removed."""
    h, d, idx = _kept_world(prof, policy_drop)
    h.release_unbounded()
    h.tick(10_000)                    # bounded profiles land here
    resA = d.flush()
    liveA = state_of(h.dma_rd(idx)) == ST_BIND
    fwdA = h.packet(idx)
    h2, d2, idx = _kept_world(prof, policy_drop)
    resB = d2.flush()
    h2.release_unbounded()
    h2.tick(10_000)
    fwdB = h2.packet(idx)
    return dict(gate_result_A=resA, stale_entry_live_after_gate_A=liveA,
                forwarded_A=fwdA, gate_result_B=resB, forwarded_B=fwdB,
                resurrected_B=fwdB not in (None, "cpu"),
                policy_violation_B=(policy_drop and fwdB not in (None, "cpu")))


def v_keep_policy(prof):
    return v_keep_stale(prof, policy_drop=True)


def v_keep_phase(prof):
    """exp7 negative control: where the late write-back of the previous
    session lands relative to the 20 ms settle, the memset and the probe's
    flush gate. P1 = inside the settle (before the memset), P2 = after the
    memset but before the gate, P3 = after the gate's last verify. 20 ms is
    NOT a safety bound: a profile whose write-back is unbounded can land
    anywhere, and only P1/P2 are cleaned (by the memset / the gate)."""
    out = {}
    for phase in ("P1_in_settle", "P2_before_gate", "P3_after_verify"):
        h = Ppe(PROFILES[prof])
        idx = SRAM_N + 5
        d = Driver(h, sram_n=8, dram_idx=(idx,))
        h.wr(GLO_CFG, GLO_EN)
        h.dma_wr(idx, entry(ST_BIND, gem=0x102, tcont=2))
        h.packet(idx)
        d.deinit()
        if phase == "P1_in_settle":
            h.release_unbounded()
            h.tick(20_000)                 # settle elapsed, write landed
        h.dma_wr(idx, [0] * WORDS)         # memset at the next probe
        d2 = Driver(h, sram_n=8, dram_idx=(idx,))
        if phase == "P2_before_gate":
            h.release_unbounded()
            h.tick(10_000)
        res = d2.flush()
        if phase == "P3_after_verify":
            h.release_unbounded()
            h.tick(10_000)
        f = h.packet(idx)
        out[phase] = dict(gate=res, forwarded=f,
                          resurrected=f not in (None, "cpu"))
    return out


def v_two_tables(prof, two=True, idx=SRAM_N + 5):
    """950-41. A write-back of a bound entry is still in flight when the
    engine stops and lands after the last verify and the restart, with no
    deadline (adversary). idx in DRAM: with two tables it hits the retired
    one, so the flow does not come back, and the next wipe finds it and latches
    the fault. two=False is the negative control. idx in SRAM: the
    switch does not help (documented residual)."""
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=8, dram_idx=(idx,) if idx >= SRAM_N else ())
    d.two_tables = two
    h.wr(GLO_CFG, GLO_EN)
    if idx < SRAM_N:
        d.sram_write(idx, entry(ST_BIND, gem=0x102, tcont=2))
    else:
        h.dma_wr(idx, entry(ST_BIND, gem=0x102, tcont=2))
    h.packet(idx)
    first = d.flush()
    h.release_unbounded()
    h.tick(10_000)
    fwd = h.packet(idx)
    dirty = d.retired_dirty() if two else None
    second = d.flush()
    return dict(first=first, forwarded_after=fwd,
                resurrected=fwd not in (None, "cpu"),
                retired_dirty_entries=dirty, second=second, fault=d.fault,
                table_switches=d.c2["table_switches"])


def v_audit(prof, idx, rounds):
    """950-46. Like PPE-AB-01, but the write lands when the table it is aimed at
    is in use again (rounds wipes later), or in the SRAM (en7523_sram=1). Nothing
    can stop that; the audit must find the entry."""
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=8, dram_idx=(idx,) if idx >= SRAM_N else ())
    d.two_tables = True
    h.wr(GLO_CFG, GLO_EN)
    d.bind(idx, entry(ST_BIND, gem=0x102, tcont=2))
    h.packet(idx)
    res = [d.flush() for _ in range(rounds)]
    h.release_unbounded()
    fwd = h.packet(idx)
    caught = d.audit()
    return dict(flushes=res, forwarded_before_audit=fwd, caught=caught,
                forwarded_after_audit=h.packet(idx), fault=d.fault)


def v_audit_quiet(prof):
    """950-46: entries the driver bound itself never trip the audit."""
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=8, dram_idx=(SRAM_N + 5, SRAM_N + 6))
    d.two_tables, d.sram_on = True, False
    d.flush()
    out = dict(sram_bind=d.bind(3, entry(ST_BIND, gem=0x101, tcont=1)),
               dram_bind=d.bind(SRAM_N + 5, entry(ST_BIND, gem=0x102, tcont=2)))
    h.packet(SRAM_N + 5)
    h.tick(10_000)                          # its own write-back lands
    out["caught"] = d.audit()
    h.age(SRAM_N + 5)
    out["caught_after_aging"] = d.audit()
    return out


def v_older_table(prof, fixed=True):
    """950-46. A write lands in a table that was retired two wipes ago, while
    the third wipe settles."""
    h = Ppe(PROFILES[prof])
    idx = SRAM_N + 5
    d = Driver(h, sram_n=8, dram_idx=(idx,))
    d.two_tables, d.scan_all = True, fixed
    d.flush()
    d.flush()
    old = h.drams[(h.tb - 2) % TABLES]
    # due inside the settle of the next wipe, whatever the wipe itself takes
    real, seen = d.count_live, []

    def count_live():
        if not seen:
            seen.append(1)
            h.inflight.append([idx, entry(ST_BIND, gem=0x102, tcont=2),
                               h.now + 5000.0, old])
        return real()
    d.count_live = count_live
    return dict(third=d.flush(), fault=d.fault)


class FlowList:
    """Which software flow a CPU-path packet can bind: the lookup of
    airoha_ppe_foe_insert_entry() on EN7523, before and after 950-42."""

    def __init__(self, fixed):
        self.fixed = fixed
        self.pending, self.slots = {"f"}, {}

    def packet(self, slot, state):
        if state == ST_BIND:
            return "hw"
        if self.fixed:
            if state == ST_FIN:
                return "cpu"
            for f in [f for f, i in self.slots.items() if i == slot]:
                del self.slots[f]
                self.pending.add(f)
        elif state != ST_INVALID:
            return "cpu"                # software hash never equals the slot
        if "f" not in self.pending:
            return "cpu"
        self.pending.discard("f")
        self.slots["f"] = slot
        return "bound"

    def wiped(self):
        if self.fixed:
            self.pending |= set(self.slots)
            self.slots.clear()


def v_rebind(prof, fixed=True):
    """950-42: software flow list only, the same in every profile."""
    out = {}
    fl = FlowList(fixed)
    out["empty_slot"] = fl.packet(7, ST_INVALID)
    fl.wiped()
    out["after_wipe_other_slot"] = fl.packet(9, ST_INVALID)
    out["after_aging_same_slot"] = fl.packet(9, ST_UNBIND)
    out["learned_slot"] = FlowList(fixed).packet(7, ST_UNBIND)
    return out


def v_initfail(prof):
    """Probe-time SRAM wipe fails. Ethernet (the probe) must survive only
    when the engine is proven stopped; otherwise the probe fails and the
    table is leaked. Also: the later HW NAT path stays locked."""
    h = Ppe(PROFILES[prof])
    d = Driver(h, sram_n=8)
    ok, fault, leaked = d.probe()
    plain = dict(probe_ok=ok, fault=fault, table_leaked=leaked,
                 engine_on=d.engine_on(),
                 offload_replace="refused" if (fault or not ok) else "gated_by_param",
                 commit_after=d.commit_bind(2, entry(ST_BIND, gem=0x101, tcont=1))
                 if fault else "n/a")
    # a flow was in flight when EN was cleared (BUSY will not clear) and the
    # SRAM port is dead: nothing can be proven
    p = copy.copy(PROFILES[prof])
    p.sram_stopped = "timeout"
    p.busy_covers_wb, p.late_wb, p.wb_delay_ms = True, "unbounded", None
    h2 = Ppe(p)
    d2 = Driver(h2, sram_n=8)
    h2.wr(GLO_CFG, GLO_EN)
    h2.sram[3] = entry(ST_BIND, gem=0x101, tcont=1)
    h2.packet(3)
    h2.wr(GLO_CFG, 0)                        # EN cleared; the write-back is still pending
    ok2, fault2, leaked2 = d2.probe()
    stuck = dict(probe_ok=ok2, fault=fault2, table_leaked=leaked2)
    return dict(plain=plain, busy_stuck=stuck)


VLAN_ETH_HLEN = 18


class MtuModel:
    """airoha_ppe_set_mtu() lifecycle. One field per GDM port (upstream
    FP_EGRESS_MTU(index)); which field the EN7523 hardware really uses per
    port is UNVERIFIED (stock names them PPE_MTU_DRP / PPE_MTU_VLYR_n), so
    only the DRIVER's lifecycle is modelled, not the datapath."""

    def __init__(self, fixed):
        self.fixed = fixed                  # False = the exp4 code
        self.ports = {1: dict(mtu=1500, up=False), 2: dict(mtu=1500, up=False)}
        self.reg = {1: None, 2: None}
        self.writes = []

    def set_mtu(self, port):
        ln = self.ports[port]["mtu"] if self.ports[port]["up"] else 0
        if ln == 0 and self.fixed:
            ln = self.ports[port]["mtu"]   # configured MTU of the device
        ln += VLAN_ETH_HLEN
        self.reg[port] = ln
        self.writes.append((port, ln))

    def hw_init(self):                      # lazy, at the first offload request
        for p in self.ports:
            self.set_mtu(p)

    def open(self, port):
        self.ports[port]["up"] = True
        self.set_mtu(port)

    def change_mtu(self, port, mtu):
        self.ports[port]["mtu"] = mtu
        if self.ports[port]["up"]:         # airoha_dev_change_mtu: port->users
            self.set_mtu(port)

    def stop(self, port):
        self.ports[port]["up"] = False      # users -> 0: register untouched


def v_mtu(prof, fixed):
    """eth1 (GDM2) is DOWN when the PPE is initialised, then comes UP, its
    MTU changes, PPPoE reconnects, GPON goes O5->O7->O5. The egress limit of
    GDM2 must never sit below the frame the port can carry while the engine
    is on."""
    m = MtuModel(fixed)
    m.open(1)                               # LAN up, WAN down
    m.hw_init()
    at_init = m.reg[2]
    m.open(2)
    after_up = m.reg[2]
    n_before = len(m.writes)
    m.change_mtu(2, 1492)
    after_change = m.reg[2]
    m.stop(2)
    m.change_mtu(2, 1500)                   # while down: no write
    down_change_wrote = len(m.writes) > n_before + 1
    stale_after_down_change = m.reg[2]
    m.open(2)
    after_reopen = m.reg[2]
    n_pp = len(m.writes)
    # PPPoE reconnect / VLAN change / GPON O5-O7-O5 have no set_mtu call
    # site (traced in docs/HW-NAT-MTU-AUDIT.md); nothing to replay here
    no_write_on_ppp_gpon = len(m.writes) == n_pp
    ppp_frame = 1492 + 8 + 14               # PPPoE payload + PPPoE hdr + Ethernet
    return dict(fixed=fixed,
                limit_at_init_eth1_down=at_init,
                limit_below_any_frame_at_init=at_init <= VLAN_ETH_HLEN,
                after_up=after_up, after_change_1492=after_change,
                down_change_wrote=down_change_wrote,
                limit_after_down_change_stale=stale_after_down_change,
                after_reopen=after_reopen,
                no_write_on_ppp_gpon=no_write_on_ppp_gpon,
                pppoe_frame_fits=after_reopen >= ppp_frame)


def v_mtu_old(prof):
    return v_mtu(prof, False)


def v_mtu_new(prof):
    return v_mtu(prof, True)


def v_mtu_both(prof, fixed=True):
    """950-44. The meaning of the eight limit fields is not established:
    H-A = field k limits frames with k VLAN tags, H-B = field n limits frames
    leaving through port n. The limits must be right under both: a frame that
    fits the port is forwarded when it carries at most one tag, one that does
    not fit is never forwarded. 950-40 wrote only fields 1 and 2."""
    mtu = {1: 1500, 2: 1500, 3: 1400}       # GDM1 LAN, GDM2 WAN, a smaller port
    if fixed:
        f = [min(mtu.values()) + VLAN_ETH_HLEN] * 8
        same = [1500 + VLAN_ETH_HLEN] * 8
    else:
        f = [0] * 8
        for port, m in mtu.items():
            f[port] = m + VLAN_ETH_HLEN
        same = [0, 1518, 1518, 0, 0, 0, 0, 0]
    out = {}
    for hyp in ("H-A", "H-B"):
        ok_fit, bad = True, False
        for port, m in ((1, 1500), (2, 1500)):
            for tags in (0, 1):
                k = tags if hyp == "H-A" else port
                ok_fit &= m + 14 + 4 * tags <= same[k]
        for port, m in mtu.items():
            for tags in (0, 1, 2):
                k = tags if hyp == "H-A" else port
                # payload over the port MTU by more than the one-tag slack
                bad |= m + 5 + 14 + 4 * tags <= f[k]
        out[hyp] = dict(full_frame_forwarded=ok_fit, oversize_forwarded=bad)
    return out


def v_destroy(prof):
    """Firewall rule removed: FLOW_CLS_DESTROY of a bound entry. In-place
    invalidate alone may be undone by a write-back; the gate stops the
    engine first, so no stale forwarding even on the same GEM."""
    h, d = _bound_world(prof)
    h.packet(3)
    d.quiesce()                              # airoha_ppe_en7523_flow_destroyed()
    d.sram_write(3, [0] * WORDS)             # in-place invalidate
    gap = h.packet(3)
    res = d.flush()
    out = _flush_outcome(h, d, res, [3, SRAM_N + 5])
    out["fwd_during_destroy_gap"] = gap
    return out


def v_destroy_inplace_only(prof):
    """Same event handled by the old in-place delete alone (exp3): shows the
    stale window the gate closes."""
    h, d = _bound_world(prof)
    h.packet(3)
    d.sram_write(3, [0] * WORDS)
    h.tick(10_000)
    return dict(fwd_after_inplace_delete=h.packet(3))


VECTORS = [
    ("PPE-SRAM-01", "SRAM port round trip, engine running "
     "(stock FoeDelSramEntryAll path: VERIFIED-STOCK-RE usage)",
     lambda p: v_sram_roundtrip(p, stopped=False)),
    ("PPE-SRAM-02", "SRAM port round trip, engine stopped (UNVERIFIED: "
     "profile field sram_stopped)", lambda p: v_sram_roundtrip(p, stopped=True)),
    ("PPE-SRAM-03", "exp3 SRAM canary self-test with engine stopped",
     v_selftest),
    ("PPE-BIND-01", "bind, invalidate-first rewrite to new GEM, delete",
     v_bind_unbind),
    ("PPE-FLUSH-01", "exp3 gate: stop, wait BUSY, wipe, verify, settle, "
     "re-verify, self-test, restart", lambda p: v_flush(p)),
    ("PPE-WB-01", "late write-back with no deadline released after the "
     "flush (adversary)", lambda p: v_flush(p, unbounded_release=True)),
    ("PPE-OMCI-01", "O5 -> O7 -> O5: stop, verified wipe, rebind",
     v_omci_cycle),
    ("PPE-PPP-01", "PPPoE reconnect: ppp netdev down stops the engine, old "
     "session wiped, new session id binds fresh",
     lambda p: _session_change(p, "ppp")),
    ("PPE-VLAN-01", "VLAN netdev change: same gate as PPPoE",
     lambda p: _session_change(p, "vlan")),
    ("PPE-GEM-01", "GEM/T-CONT remap under a live binding", v_gem_remap),
    ("PPE-BUSY-01", "BUSY never clears: latch the fault, no restart",
     v_busy_stuck),
    ("PPE-RACE-01", "bind vs flush ordering", v_race),
    ("PPE-UNLOAD-01", "module unload with bound entries, then reload",
     v_unload_reload),
    ("PPE-UNLOAD-02", "unload while BUSY never clears: table is leaked, "
     "not freed", v_unload_busy_stuck),
    ("PPE-DRAIN-01", "en7523_drain=0: EN cleared only, no GDM writes "
     "(the exp4 behaviour)", v_drain_off),
    ("PPE-DRAIN-02", "en7523_drain=1: GDM ingress to CDM1 before EN clear, "
     "restored after EN set (driver order only)", v_drain_on),
    ("PPE-DRAIN-03", "drain=1, engine left off: ingress back to PPE1; a "
     "port reconfigured meanwhile is kept", v_drain_left_off),
    ("PPE-REPROBE-01", "reprobe: leaked FOE table is never reused", v_reprobe),
    ("PPE-KEEP-01", "exp6: FOE table never freed; proven stop keeps and "
     "reuses it zeroed, unproven stop leaks and refuses re-probe", v_keep),
    ("PPE-KEEP-02", "NEGATIVE CONTROL: stale write-back after unbind/bind "
     "into the kept, zeroed table (before / after the gate)", v_keep_stale),
    ("PPE-KEEP-03", "NEGATIVE CONTROL: same with the firewall rule removed "
     "before the unload (policy violation if the flow returns)",
     v_keep_policy),
    ("PPE-KEEP-04", "exp7 NEGATIVE CONTROL: late write-back inside the 20 ms "
     "settle / before the gate / after the last verify; 20 ms is not a bound",
     v_keep_phase),
    ("PPE-AB-01", "950-41: write-back lands after the restart, DRAM entry: "
     "hits the retired table, found at the next wipe", v_two_tables),
    ("PPE-AB-02", "950-41 NEGATIVE CONTROL: the same with one table",
     lambda p: v_two_tables(p, two=False)),
    ("PPE-AB-03", "950-41 RESIDUAL: the same for an SRAM entry, which cannot "
     "be switched", lambda p: v_two_tables(p, idx=3)),
    ("PPE-AB-04", "950-46: write into a table that is in use again: the audit "
     "latches the fault", lambda p: v_audit(p, SRAM_N + 5, TABLES)),
    ("PPE-AB-05", "950-46: the same for an SRAM entry with en7523_sram=1",
     lambda p: v_audit(p, 3, 1)),
    ("PPE-AB-06", "950-46: own entries do not trip the audit; SRAM slots are "
     "refused by default", v_audit_quiet),
    ("PPE-AB-07", "950-46: write into an older retired table during the settle "
     "time latches the fault", v_older_table),
    ("PPE-AB-08", "950-46 NEGATIVE CONTROL: settle check of the last table only",
     lambda p: v_older_table(p, fixed=False)),
    ("PPE-REBIND-01", "950-42: a flow binds to an empty or a learned slot and "
     "binds again after a wipe or aging", v_rebind),
    ("PPE-REBIND-02", "950-42 NEGATIVE CONTROL: lookup before the fix",
     lambda p: v_rebind(p, fixed=False)),
    ("PPE-INITFAIL-01", "probe-time SRAM wipe fails: Ethernet survives only "
     "when the engine is proven stopped, else the probe fails and the table "
     "is leaked", v_initfail),
    ("PPE-MTU-01", "egress MTU lifecycle, exp4 code: eth1 DOWN at PPE init "
     "programs 18 (documents the defect)", v_mtu_old),
    ("PPE-MTU-02", "egress MTU lifecycle, fixed: init with eth1 DOWN, UP, "
     "change MTU, down+change, reopen, PPPoE/GPON events", v_mtu_new),
    ("PPE-MTU-03", "950-44: egress limits hold whether the fields mean VLAN "
     "layers or egress ports", v_mtu_both),
    ("PPE-MTU-04", "950-44 NEGATIVE CONTROL: only fields 1 and 2 written",
     lambda p: v_mtu_both(p, fixed=False)),
    ("PPE-DESTROY-01", "firewall rule removed: DESTROY of a bound entry "
     "stops the engine first", v_destroy),
    ("PPE-DESTROY-02", "same event with the old in-place delete only "
     "(shows the stale window)", v_destroy_inplace_only),
    ("PPE-AGE-01", "hardware aging of a bound entry (UNVERIFIED)", v_aging),
    ("PPE-DMA-01", "DRAM table addressing (VERIFIED-SRC)", v_dma_layout),
]


def generate():
    out = {"schema": "en7523-ppe-vectors/1",
           "generator": "tests/twin/ppe_ref_model.py",
           "note": "expected values are model outputs under the named "
                   "hardware profile, not hardware observations",
           "vectors": []}
    for vid, title, fn in VECTORS:
        res = {}
        for prof in PROFILES:
            res[prof] = fn(prof)
        out["vectors"].append({"id": vid, "title": title,
                               "expect_by_profile": res})
    return out


def check_safety(vecs):
    """Safety claims the gate must meet per profile (model level)."""
    fails = []
    for v in vecs["vectors"]:
        if v["id"] == "PPE-BUSY-01":
            for prof, r in v["expect_by_profile"].items():
                if r["engine_on"] or not r["fault"]:
                    fails.append("%s/%s: stuck BUSY did not latch the fault"
                                 % (v["id"], prof))
            continue
        if v["id"] == "PPE-DRAIN-01":
            for prof, r in v["expect_by_profile"].items():
                if not r["no_gdm_writes"] or r["redirected_at_end"]:
                    fails.append("%s/%s: GDM touched with drain=0" % (v["id"], prof))
            continue
        if v["id"] == "PPE-DRAIN-02":
            for prof, r in v["expect_by_profile"].items():
                ok = (r["redirect_before_en_clear"] and not r["redirected_at_end"]
                      and (r["flush"] != "restarted" or r["ingress_restored_after_en_set"]))
                if not ok:
                    fails.append("%s/%s: wrong drain order" % (v["id"], prof))
                if r["pkt_during_stop"] not in (None, "cpu"):
                    fails.append("%s/%s: packet forwarded during the stop" % (v["id"], prof))
            continue
        if v["id"] == "PPE-DRAIN-03":
            for prof, r in v["expect_by_profile"].items():
                if not (r["gdm1_restored"] and r["gdm2_reconfigured_kept"]
                        and not r["redirected_at_end"]):
                    fails.append("%s/%s: ingress not restored/kept" % (v["id"], prof))
            continue
        if v["id"] == "PPE-INITFAIL-01":
            for prof, r in v["expect_by_profile"].items():
                pl, st = r["plain"], r["busy_stuck"]
                if pl["probe_ok"] and not pl["fault"] and PROFILES[prof].sram_stopped == "timeout":
                    fails.append("%s/%s: timeout not noticed" % (v["id"], prof))
                if pl["fault"] and (pl["engine_on"] or pl["commit_after"] != "refused"):
                    fails.append("%s/%s: engine on or bind accepted after init fault" % (v["id"], prof))
                if st["probe_ok"] or not st["table_leaked"]:
                    fails.append("%s/%s: probe continued without proof of isolation" % (v["id"], prof))
            continue
        if v["id"] == "PPE-MTU-01":
            continue            # documents the old behaviour, no claim
        if v["id"] == "PPE-MTU-03":
            for prof, r in v["expect_by_profile"].items():
                for hyp, x in r.items():
                    if not x["full_frame_forwarded"] or x["oversize_forwarded"]:
                        fails.append("%s/%s: %s %s" % (v["id"], prof, hyp, x))
            continue
        if v["id"] == "PPE-MTU-04":
            r = v["expect_by_profile"]["believed"]["H-A"]
            if r["full_frame_forwarded"]:
                fails.append("%s: control no longer shows the defect" % v["id"])
            continue
        if v["id"] == "PPE-MTU-02":
            for prof, r in v["expect_by_profile"].items():
                if r["limit_below_any_frame_at_init"] or r["limit_at_init_eth1_down"] <= VLAN_ETH_HLEN:
                    fails.append("%s/%s: egress limit %s at init" % (v["id"], prof, r["limit_at_init_eth1_down"]))
                if r["after_up"] != 1500 + VLAN_ETH_HLEN or r["after_change_1492"] != 1492 + VLAN_ETH_HLEN:
                    fails.append("%s/%s: UP/CHANGEMTU not tracked" % (v["id"], prof))
                if r["down_change_wrote"] or r["after_reopen"] != 1500 + VLAN_ETH_HLEN:
                    fails.append("%s/%s: stale/early MTU after down+change+reopen" % (v["id"], prof))
                if not r["pppoe_frame_fits"] or not r["no_write_on_ppp_gpon"]:
                    fails.append("%s/%s: PPPoE frame does not fit" % (v["id"], prof))
            continue
        if v["id"] == "PPE-KEEP-01":
            for prof, r in v["expect_by_profile"].items():
                if r["clean"]["table_freed"] or r["stuck"]["table_freed"]:
                    fails.append("%s/%s: table freed" % (v["id"], prof))
                if r["stuck"]["reprobe_allowed"] or not r["stuck"]["table_leaked"]:
                    fails.append("%s/%s: unproven stop reusable" % (v["id"], prof))
            continue
        if v["id"] in ("PPE-KEEP-02", "PPE-KEEP-03"):
            for prof, r in v["expect_by_profile"].items():
                if r["stale_entry_live_after_gate_A"] or r["forwarded_A"] not in (None, "cpu"):
                    fails.append("%s/%s: gate left a stale entry live" % (v["id"], prof))
            continue
        if v["id"] == "PPE-KEEP-04":
            for prof, r in v["expect_by_profile"].items():
                for ph in ("P1_in_settle", "P2_before_gate"):
                    if r[ph]["resurrected"]:
                        fails.append("%s/%s: %s left a stale flow live" % (v["id"], prof, ph))
            continue
        if v["id"] == "PPE-AB-01":
            for prof, r in v["expect_by_profile"].items():
                if r["resurrected"]:
                    fails.append("%s/%s: flow came back" % (v["id"], prof))
                if r["retired_dirty_entries"] and not r["fault"]:
                    fails.append("%s/%s: late write-back did not latch the fault"
                                 % (v["id"], prof))
            continue
        if v["id"] in ("PPE-AB-02", "PPE-AB-03"):
            # the controls must keep showing the hazard, else AB-01 proves nothing
            if not v["expect_by_profile"]["busy_short_unbound"]["resurrected"]:
                fails.append("%s: control no longer shows the hazard" % v["id"])
            continue
        if v["id"] in ("PPE-AB-04", "PPE-AB-05"):
            for prof, r in v["expect_by_profile"].items():
                if r["forwarded_after_audit"] not in (None, "cpu"):
                    fails.append("%s/%s: stale entry survives the audit" % (v["id"], prof))
            if not v["expect_by_profile"]["busy_short_unbound"]["caught"]:
                fails.append("%s: nothing to catch" % v["id"])
            continue
        if v["id"] == "PPE-AB-06":
            for prof, r in v["expect_by_profile"].items():
                if r["sram_bind"] or r["caught"] or r["caught_after_aging"]:
                    fails.append("%s/%s: %s" % (v["id"], prof, r))
            continue
        if v["id"] in ("PPE-AB-07", "PPE-AB-08"):
            r = v["expect_by_profile"]["busy_short_unbound"]
            if (r["third"] == "EIO" and r["fault"]) != (v["id"] == "PPE-AB-07"):
                fails.append("%s: %s" % (v["id"], r))
            continue
        if v["id"] == "PPE-REBIND-01":
            for prof, r in v["expect_by_profile"].items():
                if set(r.values()) != {"bound"}:
                    fails.append("%s/%s: flow left on the CPU path: %s" % (v["id"], prof, r))
            continue
        if v["id"] == "PPE-REBIND-02":
            r = v["expect_by_profile"]["believed"]
            if r["learned_slot"] != "cpu" or r["after_wipe_other_slot"] != "cpu":
                fails.append("%s: control no longer shows the defect" % v["id"])
            continue
        if v["id"] == "PPE-REPROBE-01":
            for prof, r in v["expect_by_profile"].items():
                if r["stuck"]["reprobe_allowed"] or not r["stuck"]["table_leaked"]:
                    fails.append("%s/%s: leaked table reusable" % (v["id"], prof))
            continue
        if v["id"] == "PPE-UNLOAD-02":
            for prof, r in v["expect_by_profile"].items():
                if r["table_may_be_freed"]:
                    fails.append("%s/%s: table freed although BUSY never "
                                 "cleared" % (v["id"], prof))
            continue
        if v["id"] == "PPE-DESTROY-02":
            continue            # documents the old behaviour, no claim
        if v["id"] == "PPE-DESTROY-01":
            for prof, r in v["expect_by_profile"].items():
                if r["fwd_during_destroy_gap"] not in (None, "cpu"):
                    fails.append("%s/%s: forwarding after DESTROY"
                                 % (v["id"], prof))
        if v["id"] == "PPE-UNLOAD-01":
            for prof, r in v["expect_by_profile"].items():
                if r["engine_on_after_unload"] or r["fwd_after_unload"] not in (None, "cpu"):
                    fails.append("%s/%s: engine still forwarding after unload"
                                 % (v["id"], prof))
        if v["id"] in ("PPE-PPP-01", "PPE-VLAN-01"):
            for prof, r in v["expect_by_profile"].items():
                if r["fwd_during_gap"] not in (None, "cpu"):
                    fails.append("%s/%s: old session forwarded after the "
                                 "netdev event" % (v["id"], prof))
        if v["id"] == "PPE-RACE-01":
            for prof, r in v["expect_by_profile"].items():
                if r["commit_after_stop"] != "refused":
                    fails.append("%s/%s: bind accepted while stopped"
                                 % (v["id"], prof))
        if "stale_forwarding_after_flush" not in \
                next(iter(v["expect_by_profile"].values())):
            continue
        for prof, r in v["expect_by_profile"].items():
            residual = prof == "busy_short_unbound" and v["id"] == "PPE-WB-01"
            if r["stale_forwarding_after_flush"] and not residual:
                fails.append("%s/%s: stale forwarding after flush" % (v["id"], prof))
            if residual and not r["stale_forwarding_after_flush"]:
                fails.append("%s/%s: residual profile no longer shows the "
                             "hazard (model changed?)" % (v["id"], prof))
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--generate")
    ap.add_argument("--check")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    vecs = generate()
    if a.generate:
        with open(a.generate, "w") as f:
            json.dump(vecs, f, indent=1, sort_keys=True)
            f.write("\n")
        print("wrote %d vectors x %d profiles" % (len(vecs["vectors"]), len(PROFILES)))
    if a.check:
        with open(a.check) as f:
            ref = json.load(f)
        if json.loads(json.dumps(vecs, sort_keys=True)) != ref:
            print("FAIL: %s is stale: regenerate with --generate" % a.check)
            return 1
        print("PASS vectors up to date (%d vectors)" % len(vecs["vectors"]))
    fails = check_safety(vecs)
    for fl in fails:
        print("FAIL", fl)
    if a.run or not (a.generate or a.check):
        for v in vecs["vectors"]:
            print("%-12s %s" % (v["id"], v["title"]))
            for prof, r in v["expect_by_profile"].items():
                print("    %-18s %s" % (prof, json.dumps(r, sort_keys=True)))
    if not fails:
        print("PASS gate safety per profile (model; residual: busy_short_unbound)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
