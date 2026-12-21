# EN7523 hardware NAT: open issues (v1.3.0-exp4 working tree)

HW NAT is **off by default, non-persistent (off after every boot) and
experimental**. Nothing here has been run on a GW040-NS. Stable v1.2.0 is not
affected: with `en7523_hw_offload=0` the datapath is the v1.2.0 one.

Labels: `VERIFIED-HW` (seen on the modem), `VERIFIED-STOCK-RE` (stock
`hw_nat.ko`/`qdma_wan.ko` disassembly), `VERIFIED-SRC` (read in our source or
upstream's), `MODEL-TESTED` (reference model / twin only, not silicon),
`INFERRED`, `UNVERIFIED`.

Severity: **P0** can forward traffic that must not be forwarded, or can hurt
GPON; **P1** correctness/completeness of the offloaded datapath; **P2**
tooling and hygiene.

Status: `FIXED` (in this tree, with a test), `OPEN`, `BLOCKED` (needs the
modem), `DEFERRED`.

## 1. Summary

| ID | Sev | Issue | Evidence | Status |
|---|---|---|---|---|
| H-01 | P0 | FOE SRAM/DRAM synchronisation: cannot prove that a stopped engine never writes back | UNVERIFIED (profiles) | BLOCKED |
| H-02 | P0 | In-place delete of a bound entry under traffic (firewall reload, flow teardown) is not reliable under a full-entry write-back | MODEL-TESTED (`PPE-BIND-01`) | OPEN |
| H-03 | P0 | PPPoE session / VLAN / MAC change did not stop the engine | VERIFIED-SRC | FIXED (exp4), MODEL-TESTED |
| H-04 | P0 | `airoha_ppe_deinit()` left the engine running on freed DMA memory | VERIFIED-SRC | FIXED (exp4), MODEL-TESTED |
| H-05 | P0 | Global `en7523_ppe` pointed at freed devm memory after a failed probe | VERIFIED-SRC | FIXED (exp4) |
| H-06 | P0 | BUSY timeout was only counted, the engine restarted anyway | VERIFIED-SRC | FIXED (exp4), MODEL-TESTED |
| H-07 | P0 | Userspace fail-open: missing debugfs / counters read as 0 or "ok"; `validate` exit code lost in a pipeline | VERIFIED-SRC | FIXED (exp4), tested |
| H-08 | P1 | Downstream (GPON to LAN) and IPv6 not offloaded | design | DEFERRED |
| H-09 | P1 | Egress fields vs stock: PCP, SHAPER, PSE_QOS, SP_TAG, TX magic | VERIFIED-STOCK-RE for the layout | OPEN (silicon) |
| H-10 | P1 | QDMA1 back-pressure (58c59825) | VERIFIED-STOCK-RE (partial) | DEFERRED |
| H-11 | P1 | IPv4 TCP/UDP checksum and NAT rewrite done by the PPE | INFERRED | BLOCKED |
| H-12 | P2 | `preflight` does not refuse when `tc` is missing | VERIFIED-SRC | OPEN |
| H-13 | P2 | Twin has no packet-level datapath | n/a | OPEN (twin) |

## 2. P0

### H-01 FOE synchronisation (the blocker)

What the code does (VERIFIED-SRC, `950-40`): to stop all hardware flows it
clears `PPE_GLO_CFG_EN`, waits for `BUSY`, zeroes the whole table (SRAM read
back through the SRAM port and rewritten, DRAM in the coherent table), reads
everything back, waits 20 ms, reads it back again, runs an SRAM-port canary
self-test, and requires `BUSY` clear once more. Only then does it restart the
engine, and only if no newer stop request arrived. Any failure latches
`fault` until reboot. Binds are refused while stopped
(`validate_bind()` checks `en7523_quiesced` under `ppe_lock`, and commit and
wipe are both under `ppe_lock`).

What stock does (VERIFIED-STOCK-RE, `docs/en7523-hw-nat-re.md`): it never
stops the engine at runtime, never reads `BUSY`, and deletes an entry in place
under traffic. The SRAM port is only used with `EN=1`.

What cannot be proven from the evidence we have:

1. Whether `EN=0` stops **all** lookups and write-backs. Profile field
   `en_clear_stops_lookup`.
2. Whether `BUSY` covers a pending write-back, and whether it can be set at all
   with `EN=0`. Profile field `busy_covers_wb`.
3. Whether the SRAM port works with `EN=0` (stock never does it). The canary
   self-test detects a port that acknowledges without moving data. A port
   that times out latches the fault.
4. Whether a late write-back is bounded (`late_wb`), and whether it rewrites
   only `ib1` or the whole entry (`wb_scope`).

Model result (MODEL-TESTED, `tests/twin/ppe_vectors.json`): the gate leaves no
stale forwarding under five of the six profiles. Under `busy_short_unbound`
(BUSY does not cover write-back, write-back is unbounded and restores the
whole entry) a write-back that lands **after** the restart brings an old entry
back (`PPE-WB-01`). Software cannot close that case. Two consecutive clean
table scans do not exclude it either, which is why the gate does not rely on
scans alone: it relies on the engine being stopped while it scans.

Decision: **HW NAT stays disabled.** It is not offered by default, it is never
persistent, and no release may call it verified. To unblock, run on the modem,
with HW NAT already enabled by the user for the test:

```sh
sh tests/twin/run_ppe_vectors.sh --target device --cycle
```

and read `late_writeback`, `engine_busy_timeout`, `sram_selftest_fail`,
`flush_verify_fail` and `wipe_retry` from
`/sys/kernel/debug/ppe/en7523_accel`. A device that reports zero late
write-backs and no BUSY timeouts over many cycles under load supports the
`believed` profile. It still would not prove an upper bound; it only makes the
unbounded profiles unlikely.

### H-02 In-place delete under traffic

`PPE-BIND-01` shows that under profiles where the write-back restores the
whole entry (`believed`, `busy_short_bounded`), a runtime delete of a bound
entry is undone: the flow keeps forwarding on the same GEM until hardware
aging removes it. Under the ib1-only profiles the delete holds. Stock deletes
in place, which is consistent with ib1-only write-back (INFERRED).

Consequence: after a firewall rule change, an already-offloaded flow can
outlive its rule until it ages. That is a policy bypass on the **same** GEM,
not cross-GEM traffic. Changes that alter the egress (GEM/T-CONT, O5 loss,
PPPoE/VLAN/MAC) do not use an in-place delete; they use the gate (H-03).

Not fixed. Options: flush on every `FLOW_CLS_DESTROY` of a bound entry
(correct, but a flush per flow expiry is expensive; it would need batching),
or accept the aging bound. Needs the device result of H-01 first.

### H-03 PPPoE / VLAN / MAC change (fixed)

A FOE entry carries the PPPoE session ID (+60), VLAN tags and the egress MAC.
Before exp4, only OMCI service changes and O5 loss stopped the engine. A PPPoE
reconnect with a new session ID left entries holding the old ID forwarding.

Fix (VERIFIED-SRC, compiled with `W=1`, no warnings): a netdev notifier stops
the engine through the same `quiesce()` path on `NETDEV_GOING_DOWN`, `DOWN`,
`UNREGISTER` and `CHANGEADDR` of any ppp or VLAN netdev, only while offload
is on. The table is wiped and verified before the engine restarts; the
reconnected session binds fresh entries. Vectors `PPE-PPP-01`, `PPE-VLAN-01`,
`PPE-GEM-01`, `PPE-OMCI-01` (MODEL-TESTED).

Residual: a flow's old entry is stopped from forwarding because the whole
engine is stopped, not because that entry was invalidated. The restart is
what depends on H-01.

### H-04, H-05, H-06 (fixed)

- **H-04.** `airoha_ppe_deinit()` did not clear `EN`. The FOE table is
  `dmam_alloc_coherent()` memory, freed after remove. The engine could keep
  reading and writing back into it. Now `EN` is cleared under the gate lock
  and `BUSY` is waited for before teardown continues. `PPE-UNLOAD-01`.
- **H-05.** `en7523_ppe` was set early in `airoha_ppe_init()`. A later
  allocation failure left the global (used by the module-parameter handlers)
  pointing at freed devm memory. It is now published at the end of init, after
  the notifier is registered, and cleared in deinit after the notifier is
  unregistered. If the notifier cannot be registered, init fails and the PPE
  is never offered.
- **H-06.** The 20 ms BUSY wait only incremented `engine_busy_timeout`. The
  gate now refuses to restart while BUSY is still set after the settle gap.
  Risk: if BUSY behaves differently on silicon (stays set with `EN=0`), HW NAT
  never enables. That is the safe direction, and the counter says why.
  `PPE-BUSY-01`.

### H-07 Userspace fail-open (fixed)

Found by reading `gw040ns-accel` and the validate script, fixed, tested in
`tests/test_accel_preflight.sh` (45 checks):

- `preflight` accepted a missing debugfs or a missing `fault` key (it only
  refused when the value was exactly 1). It now needs `fault == 0`.
- `disable` reported success when the debugfs was missing, when `ready` or
  `bound` was missing, or when `ready=0` but `engine=1`. All are now
  FAIL-CLOSED.
- `enable` did not check the kernel state after writing the switch, and did
  not roll back when the write failed after the mask was set.
- `validate` treated missing counters (`flush_verify_fail`, `bound`,
  `gpon_revalidate_drop`) as 0; now a FAIL.
- `scripts/gw040ns-validate-v1.3.0.sh` ran `if gw040ns-accel validate | sed ...`.
  ash has no `pipefail`, so the result was `sed`'s and a failing validation
  looked like PASS. It now captures the status first. A lint test fails on any
  `if cmd | sed` in these scripts.

`omcictl` missing, a failing `omcictl status`, a missing `state` / `agent-operational`
/ `fake-omci` / `bosa-alarms` field, an unreadable EN7571 diag and a missing GPON
netdev were already refused in exp2 and remain covered.

## 3. P1

### H-08 Scope

`en7523_gpon_dir` accepts only 0 and 1, and `replace()` offloads only flows
that enter from a LAN GDM port. Downstream and IPv6 stay on the CPU path until
the upstream path is verified on the modem. `b04cf6cb`'s 80-byte IPv6 layout
does not apply (stock runs 64-byte entries).

### H-09 Egress fields against stock

| Field | Stock (`hw_nat.ko`) | Our `950-40` | Status |
|---|---|---|---|
| Entry size | 64 B, `TB_CFG` BIT(3)=0 | 64 B, pinned by `static_assert`s | VERIFIED-STOCK-RE / VERIFIED-SRC |
| IPv4 `ib2` / `data` | +16 / +40 | `static_assert`ed | VERIFIED-STOCK-RE / VERIFIED-SRC |
| IPv6 `data` / `ib2` | +40 / +44 | `static_assert`ed | VERIFIED-STOCK-RE / VERIFIED-SRC |
| SP_TAG (GEM) | `l2.etype` (+46 IPv4, +50 IPv6) | GEM port ID in `etype` | VERIFIED-STOCK-RE / VERIFIED-SRC |
| CHANNEL / QID | copied from the learning packet's QDMA TX message | T-CONT / queue from the OMCI service | VERIFIED-SRC; matches the CPU-path TX message |
| `PSE_QOS`, PSE port | GDM2 for GPON | GDM2 + `PSE_QOS` | VERIFIED-SRC |
| SHAPER | copied from the TX message | fixed `0x7f` | INFERRED |
| PPPoE ID | +60 | via upstream `data->pppoe` | VERIFIED-STOCK-RE |
| VLAN PCP | rewritten from the message | PPE writes PCP 0; `preflight` refuses VLAN devices with a non-zero egress map | VERIFIED-SRC |
| TX magic `0x727a` (GPON) / `0x7275` (LAN) | dispatch keys inside stock's `PpeSetPortInfo`, not FOE fields | not a field in our entries | VERIFIED-STOCK-RE |

Not verifiable without the modem: that a PPE-forwarded frame is accepted by
QDMA1 with the same CHANNEL/QID/SP_TAG semantics as a CPU-built TX message,
and that the OLT sees correct GEM tagging.

### H-10 QDMA1 back-pressure

`58c59825` points every channel at GDM2 queue 0. Our GPON TX uses a per-T-CONT
queue, so that mapping would be wrong. Not integrated. The A/B plan is in
`docs/v130-exp3-upstream-review.md` §1.3.

### H-11 Checksum / NAT rewrite

Stock relies on the PPE to rewrite IPv4 addresses, ports and the TCP/UDP
checksum. Nothing in our tree or the model shows it on this SoC. Needs a
packet capture on the modem.

## 4. Upstream commits, rechecked against `airoha_all`

| Commit | Applies to our 6.18.54 + 950-xx tree? |
|---|---|
| `364d5a16` PPE firewall/panic | No: V1/V2 engine split does not exist here. Same-class paths reviewed in exp3 §1.1; H-03..H-05 are the issues found since. |
| `b04cf6cb` 80-byte IPv6 | No: GW040-NS stock runs 64-byte entries. |
| `58c59825` QDMA back-pressure | Research only (H-10). |
| `553718a4a` PPE entries-shift fix | Already present in our tree (`__ffs(entries >> 10)`, VERIFIED-SRC). Nothing to do. |

## 5. P2

- **H-12.** `preflight` skips the qdisc check when `tc` is not installed. The
  image config does not list `tc`. A missing `tc` cannot show that no shaping is
  active, so this should refuse (or check for `ifb` devices). Left open
  because it changes whether enable works at all on the current image.
- **H-13.** The reference model has entries and a table, not packets. See
  `docs/en7523-ppe-twin-spec.md` §8 for what a QEMU twin has to add.

## 6. Release gate for the next exp

| Condition | State |
|---|---|
| ARM build of the patched driver | `airoha_ppe.o` builds with `W=1`, no warnings; full image build not rerun for this change |
| checkpatch | Not applicable to an OpenWrt overlay patch; the upstream kernel PRs are checked separately |
| Automated regression tests | `tests/test_accel_preflight.sh` (45), `test_accel_safety.sh`, `test_twin_ppe.sh`, model vectors (15 x 6 profiles) |
| Stock-RE vs implementation table | H-09 |
| Known fail-open bugs | None known after H-07; H-02 is a documented policy-bypass window |
| Default | OFF, non-persistent |
| Stable v1.2.0 | Untouched |
| NAND / bootloader / optical safety | Untouched (`950-40` does not touch `airoha_xpon`, PLOAM or OMCI sources; checked by test) |
| Silicon test | **None. No stable release.** |
