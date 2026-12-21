# EN7523 PPE: hand-over to the QEMU twin

For the maintainer of the EN7523 QEMU twin. Nothing here changes the twin's
repository; this repository holds the specification and the vectors, and the
twin implements against them.

Everything below is **MODEL-TESTED** at best. A twin pass is not a hardware
result.

## 1. What to take

| File | What it is |
|---|---|
| `docs/en7523-ppe-twin-spec.md` | register map, FOE layout, state machines, profiles, vector list (§6, §8), runner |
| `tests/twin/en7523-ppe-twin.json` | machine-readable version of the same, with evidence labels |
| `tests/twin/ppe_ref_model.py` | executable reference: register-level PPE model plus a replica of the driver's gate (MMIO and DMA accesses only) |
| `tests/twin/ppe_vectors.json` | 18 vectors x 6 hardware profiles, expected values per profile |
| `tests/twin/run_ppe_vectors.sh` | one runner for the model, the twin guest and the modem |
| `docs/HW-NAT-DEVICE-TEST-PROCEDURE.md` | which device steps are read-only and which change the engine |

SHA-256 of the data files at hand-over:

```
  2a8f1d96eb77457ba541db92663207f38a9fab9607ea6cd20c07e83d36bf57d6  tests/twin/ppe_vectors.json
  bd91a4e75bb378af839cccc66e8c606a45a932bd7589727fa5eadf238721fc0f  tests/twin/en7523-ppe-twin.json
  dab0569b848575c916ebe5b90ebc20e8e3746ec0d8af9a2bacd2073c27a0c558  tests/twin/ppe_ref_model.py
```

## 2. Vectors

The first 15 are the hand-over set (SRAM-01/02/03, BIND-01, FLUSH-01, WB-01,
AGE-01, DMA-01, OMCI-01, PPP-01, VLAN-01, GEM-01, BUSY-01, RACE-01,
UNLOAD-01). Three more were added afterwards: UNLOAD-02, DESTROY-01,
DESTROY-02.

| ID | Checks |
|---|---|
| PPE-SRAM-01/02 | SRAM port round trip with the engine running / stopped |
| PPE-SRAM-03 | the gate's canary self-test |
| PPE-BIND-01 | bind, invalidate-first rewrite, delete |
| PPE-FLUSH-01 | stop, BUSY wait, wipe, verify, settle, re-verify, self-test, restart |
| PPE-WB-01 | adversary: write-back with no deadline released after the flush |
| PPE-AGE-01 | hardware aging |
| PPE-DMA-01 | DRAM table addressing |
| PPE-OMCI-01 | O5, O7, O5 |
| PPE-PPP-01 / PPE-VLAN-01 | PPPoE reconnect / VLAN change |
| PPE-GEM-01 | GEM/T-CONT remap under a live binding |
| PPE-BUSY-01 | BUSY never clears: latch the fault, no restart |
| PPE-RACE-01 | bind vs flush ordering |
| PPE-UNLOAD-01 | rmmod with bound entries, reload |
| PPE-UNLOAD-02 | rmmod while BUSY never clears: the table must not be freed |
| PPE-DESTROY-01 | rule removed: DESTROY of a bound entry stops the engine first |
| PPE-DESTROY-02 | the same with the old in-place delete only (documents the stale window; no claim) |

`ppe_ref_model.py --run` prints every vector per profile and ends with the
gate-safety verdict. The one residual is profile `busy_short_unbound` in
PPE-WB-01: no software can close it.

## 3. How to run

```sh
python3 tests/twin/ppe_ref_model.py --check tests/twin/ppe_vectors.json --run
sh tests/twin/run_ppe_vectors.sh --target model
sh tests/twin/run_ppe_vectors.sh --target device    # inside the guest or on the modem (read-only)
```

A twin implementation is acceptable when, for each profile, replaying the
vector's MMIO/DMA accesses yields the same `expect_by_profile` values, and the
driver gate (950-40) running unmodified in the guest produces the same
counters (`late_writeback`, `wipe_retry`, `sram_selftest_fail`,
`engine_busy_timeout`, `flush_verify_fail`) as the vector predicts.

## 4. What the twin has to add

The reference model has entries and a table, not packets. These are the gaps;
none is implemented yet, so none can be claimed.

1. **Concurrency.** Run bind, flush and traffic from separate vCPUs. The
   write-back delay should be a random variable drawn per profile
   (`wb_delay_ms` is a fixed number in the model). `PPE-RACE-01` is only one
   ordering.
2. **Late write-back.** Model a write-back that lands after the restart, for
   both scopes (`ib1` only, full entry), with and without BUSY covering it.
   The vectors only release it explicitly (`PPE-WB-01`).
3. **Packet rewrite.** Send frames through a bound entry and compare the output
   bytes: DMAC/SMAC, VLAN tag and PCP, PPPoE session ID and length, IPv4 TTL,
   addresses and ports, TCP/UDP checksum. Expected values must come from the
   stock field layout (`docs/en7523-hw-nat-re.md` §2), 64-byte entries.
4. **Hardware counters.** Per-entry packet/byte counters, and the QDMA TX
   counters of the queue the entry selected (CHANNEL/QID).
5. **BUSY semantics as a profile.** What sets and clears BUSY, and whether it
   is ever set with EN=0, is unknown. Keep it a profile field; do not hard-code.
6. **DMA lifetime.** After the driver frees (or deliberately leaks) the FOE
   table, a twin that still lets the PPE read or write that memory should
   report it. `PPE-UNLOAD-01/02` check the driver side only.

## 5. Reporting

Label every twin result `MODEL-TESTED`. Use `VERIFIED-HW` only for something
read from the modem (for instance the output of `gw040ns-ppe-diag` in the
RAM-boot image, which can show whether the SRAM port works with the engine
stopped and how BUSY behaves on an idle engine, and nothing about write-back).
