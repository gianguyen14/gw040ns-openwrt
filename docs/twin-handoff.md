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
| `tests/twin/ppe_vectors.json` | 25 vectors x 6 hardware profiles, expected values per profile |
| `tests/twin/run_ppe_vectors.sh` | one runner for the model, the twin guest and the modem |
| `docs/HW-NAT-DEVICE-TEST-PROCEDURE.md` | which device steps are read-only and which change the engine |

SHA-256 of the data files at hand-over:

```
  bb65fbd6704b023a8e51b3c27ead2431f61f6e1a6987eb30febe404279cc5f76  tests/twin/ppe_vectors.json
  bd91a4e75bb378af839cccc66e8c606a45a932bd7589727fa5eadf238721fc0f  tests/twin/en7523-ppe-twin.json
  a11be8f94c7a7b28d4e64a22b609b4a96c76f05ef8180be612479e30e48e1ba6  tests/twin/ppe_ref_model.py
```

## 2. Vectors

The first 15 are the hand-over set (SRAM-01/02/03, BIND-01, FLUSH-01, WB-01,
AGE-01, DMA-01, OMCI-01, PPP-01, VLAN-01, GEM-01, BUSY-01, RACE-01,
UNLOAD-01). Three more were added afterwards: UNLOAD-02, DESTROY-01,
DESTROY-02. exp5 adds four: DRAIN-01/02/03 and REPROBE-01, and exp5b adds INITFAIL-01, MTU-01 and
MTU-02 (25 vectors, 150 cases; the first 18 are unchanged).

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
| PPE-DRAIN-01 | `en7523_drain=0`: EN cleared only, no GDM write |
| PPE-DRAIN-02 | `en7523_drain=1`: GDM1/GDM2 ingress to the CPU port (CDM1 / CDM2) before EN clear, restored after EN set; no packet reaches the PPE while stopped |
| PPE-DRAIN-03 | `drain=1` and the engine is left off: ingress back to PPE1; a port reconfigured meanwhile is kept |
| PPE-REPROBE-01 | a leaked FOE table is never reused or re-allocated |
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

## 6. exp5 additions

- New registers in the model: `GDM1_FWD_CFG` at FE+0x0500 and `GDM2_FWD_CFG`
  at FE+0x1500 (low 16 bits = four 4-bit classes; PPE1 = 4, CDM1 = 0, CDM2 =
  5). The twin's `GDM1_FWD_CFG`/`GDM2_FWD_CFG` already match.
- Packets: with the ingress not PPE1 the model returns `cpu` without a lookup.
  That a CPU-port ingress really bypasses and drains the PPE is an assumption
  the vectors do not test; the real-driver run should leave it configurable.
- Real driver on QEMU: run the unmodified 950-40 gate in the guest with the
  adverse profiles (`ppe-sram-stopped=silent|timeout`, `ppe-force-busy-stuck`,
  `ppe-busy-covers-wb=off`) and require: `en7523_accel` fault/engine/bound
  consistent with the vector expectation, `gdm_redirected 0` whenever the gate
  is not quiesced, no `engine on` with `fault 1`. Useful guest-side commands:
  `sh tests/twin/run_ppe_vectors.sh --target device`, and with
  `en7523_drain=1` the same plus `cat /sys/kernel/debug/ppe/en7523_accel`.
  Late write-back needs a model of the delay as a random variable (section 4).
- A "driver unload with a leaked table, then probe again" case needs the
  driver built in (`=y`): the guest cannot rmmod it; use sysfs unbind/bind.
- Two corrections to the twin's `GPON-PR1-MMIO-AUDIT.md`: the merged PR #1
  does contain the 133-ioctl table and `/dev/pon` section (added after the
  version audited), and the `0xbfb50f18` register it lists under the PPE is a
  VLAN TPID compare in `qdma_lan/wan.ko`, not a PPE control register.

## 7. exp5b: probe-time PPE failure and the egress MTU

- `PPE-INITFAIL-01`: probe-time SRAM wipe fails. Expected: with the engine
  proven stopped (EN reads 0, BUSY clear twice) the probe SUCCEEDS with the
  PPE locked (fault 1, `init_err` -110, `ready` 0, HW NAT refused, GDM ingress
  untouched on PPE1/EN=0); with BUSY stuck the probe FAILS and the table is
  leaked. The model does not re-steer GDM ingress to the CPU port in this
  case: a direct CPU-port ingress is unverified on EN7523.
- `PPE-MTU-01/02`: egress MTU lifecycle (old: 18 at init with eth1 down;
  fixed: configured MTU). Lifecycle only, not the register's meaning.
- Guest-side regression: `tests/twin/guest_ppe_initfail_check.sh --expect
  works|sram_silent|sram_timeout|busy_stuck|isolation_unproven`, run once per
  QEMU profile. `isolation_unproven` needs `ppe-sram-stopped=timeout` AND
  `ppe-force-busy-stuck` together with the engine enabled at probe (or a
  profile that leaves BUSY set), and expects the probe to FAIL.
- Expected dmesg on the new image for `sram_timeout`: `EN7523 PPE unavailable
  (SRAM flush err -110): engine proven stopped, HW NAT locked, Ethernet
  continues on the CPU path; reboot to retry`, and no `probe with driver
  airoha_eth failed`. The `Configuring PPE` line now reads `SRAM 512 entries
  (TB_CFG code 7), DRAM 16384 entries (code 4), stats off`.
- New debugfs lines on `en7523_accel`: `init_err`, `ppe_mtu_regs` (five
  words), `gdm_redirected ...`. Please capture `ppe_mtu_regs` for each
  profile; the reset value is a model parameter on your side.
