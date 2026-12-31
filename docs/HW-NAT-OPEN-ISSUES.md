# EN7523 hardware NAT: open issues (v1.3.0-rc1 working tree)

HW NAT is **off by default, non-persistent (off after every boot) and
experimental**. It was tried once on a GW040-NS, with v1.3.0-rc3: it did not start and
the Internet connection was lost until a reboot (H-27). With the fixes since then (test3)
it ran there once for 3 minutes and switched itself off cleanly, with Wi-Fi clients only, so without
a flow in hardware ([`PPE-TEST4.md`](PPE-TEST4.md)). Stable v1.2.0 is not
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
| H-01 | P0 | FOE SRAM/DRAM synchronisation: cannot prove that a stopped engine never writes back | UNVERIFIED (profiles) | MITIGATED (950-41, 950-46, `MODEL-TESTED`); what the silicon does is BLOCKED |
| H-02 | P0 | In-place delete of a bound entry under traffic (firewall rule removed, flow teardown) is not reliable under a full-entry write-back | MODEL-TESTED (`PPE-BIND-01`, `PPE-DESTROY-01/02`) | MITIGATED (exp4b); restart still depends on H-01 |
| H-03 | P0 | PPPoE session / VLAN / MAC change did not stop the engine | VERIFIED-SRC | FIXED (exp4), MODEL-TESTED |
| H-04 | P0 | `airoha_ppe_deinit()` left the engine running on freed DMA memory; a BUSY timeout was not treated as unproven | VERIFIED-SRC | FIXED (exp4, exp4b: table leaked on timeout), MODEL-TESTED |
| H-05 | P0 | Global `en7523_ppe` pointed at freed devm memory after a failed probe | VERIFIED-SRC | FIXED (exp4) |
| H-06 | P0 | BUSY timeout was only counted, the engine restarted anyway | VERIFIED-SRC | FIXED (exp4), MODEL-TESTED |
| H-07 | P0 | Userspace fail-open: missing debugfs / counters read as 0 or "ok"; `validate` exit code lost in a pipeline | VERIFIED-SRC | FIXED (exp4), tested |
| H-08 | P1 | Downstream (GPON to LAN) and IPv6 not offloaded | design | FIXED (953-01, 953-06, 953-07), off by default; `MODEL-TESTED`, OPEN (silicon) |
| H-09 | P1 | Egress fields vs stock: PCP, SHAPER, PSE_QOS, SP_TAG, TX magic | VERIFIED-STOCK-RE for the layout | OPEN (silicon) |
| H-10 | P1 | QDMA1 back-pressure (58c59825) | VERIFIED-STOCK-RE (partial) | DEFERRED |
| H-11 | P1 | IPv4 TCP/UDP checksum and NAT rewrite done by the PPE | INFERRED | BLOCKED |
| H-12 | P2 | `preflight` did not refuse when `tc` was missing or failed; the image had no `tc` | VERIFIED-SRC | FIXED (exp4b), tested |
| H-13 | P2 | The twin forwards single flows and offers slots only with `tests/twin/qemu-ppe-learn.patch`; hash, slot choice and FIN handling are choices of the model | n/a | OPEN (twin); the real driver runs against it with real connections (`hil_flow.py`, `hil_gpon_flow.py`) |
| H-14 | P1 | When does the SRAM port answer? The engine runs at boot (read on hardware), so the writes at probe were done with EN=1 and prove nothing about EN=0: "never with EN=0" and "no reads with EN=0" both fit, and the rc3 image shows the values read on the board with the first one too | `VERIFIED-HW` (the state), `INFERRED` (the cause) | OPEN: `gw040ns-ppe-diag port` measures it. 950-90 needs neither, it uses the port with EN and the table on, as stock |
| H-15 | P1 | Stop sequence A (EN only) vs B (steer GDM ingress away first, `en7523_drain`) is unmeasured; the target port for B is stock-inferred | `UNVERIFIED`; knob and model order `MODEL-TESTED` | BLOCKED on `tests/hw/h01-measure.sh` (`docs/HW-NAT-H01-AB-PLAN.md`) |
| H-16 | P1 | Reprobe/unbind after a leaked FOE table: built-in driver keeps the refusal; module build would not | `VERIFIED-SRC` | MITIGATED, residual noted in the plan §5 |
| H-17 | P1 | PPE egress MTU written as 18 for a port that is down when the PPE is initialised; field-to-port mapping on EN7523 unverified | `VERIFIED-SRC` (defect), `UNVERIFIED` (register meaning) | FIXED: 950-44 writes limits that hold for both readings; which reading is right stays open, it no longer matters for safety |
| H-18 | P0 | PPE SRAM flush timeout at probe took Ethernet down (HIL, profile `sram_timeout`) | `MODEL-TESTED` (real driver on QEMU) | FIXED (exp5): probe continues only when EN=0 and BUSY clear are proven, HW NAT locked, else probe fails and the table is leaked; needs a HIL re-run |
| H-19 | P1 | A flow bound only to an INVALID slot. With learning on, the engine offers an UNBIND entry it created itself, so a flow might never bind | `VERIFIED-SRC` (`airoha_all` accepts both) | FIXED (950-42), `PPE-REBIND-01/02` |
| H-20 | P1 | After one wipe or aging a flow was never offered to the hardware again: every PPPoE, VLAN, OMCI or firewall event ended offload for all existing flows | `VERIFIED-SRC` | FIXED (950-42), `PPE-REBIND-01/02` |
| H-21 | P1 | Wi-Fi offload: transmit through the WED implemented, off by default, not run | `VERIFIED-STOCK-RE` (register values), `VERIFIED-SRC` | BLOCKED (`docs/WIFI-OFFLOAD-DESIGN.md`) |
| H-22 | P2 | Published overlay did not contain the mt76 LED/EEPROM changes and the feed revisions the local images were built with, and a build from a clean checkout silently produced the EVB image without Wi-Fi | found by a clean build | FIXED, `check-config.sh` stops such a build |
| H-23 | P0 | Flows stayed in hardware after a firewall reload: nftables unbinds the flow block before it removes the flows, no destroy request arrives | `MODEL-TESTED` (real driver, real connections; rc1 fails) | FIXED (950-46) |
| H-24 | P0 | No flow towards GPON could bind: xPON netdev looked up with the wrong index. The guard of `en7523_diag` against a running GPON never worked for the same reason | `MODEL-TESTED` (rc1 fails) | FIXED (950-46) |
| H-25 | P1 | A closed connection, and every idle one after 30 s, wiped the whole table; above about 3 per second the engine was off all the time | `MODEL-TESTED` | FIXED (950-46) for entries the hardware ended itself. Many bound flows removed at once still do this; traffic then uses the CPU |
| H-26 | P1 | A flush could restart the engine after `remove()`; parameter handlers could use a freed PPE; 32-bit jiffies in the rest time | `VERIFIED-SRC`, `MODEL-TESTED` | FIXED (950-46) |
| H-27 | P0 | rc3 on hardware: engine 0, fault 1, 512 "stale" entries, disable fails. The driver used the SRAM port in a state in which stock never uses it, and counted every unreadable entry as bound | `VERIFIED-HW` (state), `MODEL-TESTED` (rc3 driver and image reproduce it) | FIXED in the model (950-90). One run of test3 on the modem: enable, 3 min, disable, no fault, 0 stale. With bound flows: hardware validation pending |
| H-28 | P0 | `gw040ns-accel enable` reported success with the engine off: the write of 1 set nothing up before the first flow | `VERIFIED-HW`, `VERIFIED-SRC` | FIXED (950-90, script), tested |
| H-29 | P0 | `flow_offloading_hw=1` survived every reboot: `USE_PROCD=0` in the init script selects procd, so the script never ran | `VERIFIED-HW` (seen), `VERIFIED-SRC`, reproduced with the rc3 image | FIXED, tested |
| H-30 | P2 | Preflight took the empty `clsact` of bridger for SQM | `VERIFIED-HW`, `VERIFIED-SRC` | FIXED: the filters decide, tested |
| H-34 | P2 | Preflight took the filter of bridger on an access point (`bridger_input`, bpf, priority 47872) for SQM, so HW NAT could be enabled only with bridger stopped | `VERIFIED-HW` (gone once bridger is stopped), `VERIFIED-SRC`, reproduced with the test3 image | FIXED: exactly this filter on a bridge port or bridge is accepted, any other is still refused; tested |
| H-31 | P1 | Registers the stock module programs and rc3 did not: bind limits (0 after reset), the IP protocol list, bits of `PPE_GLO_CFG` | `VERIFIED-STOCK-RE` | FIXED (950-90); effect on hardware pending |
| H-32 | P1 | Hash configuration differs from stock (`TB_HASH_CFG` bits 24, 28, 29). Not changed: the software index of an entry depends on it | `VERIFIED-STOCK-RE` | OPEN |
| H-33 | P0 | Why the Internet connection was lost in the rc3 run: rc3 stopped the engine and left the ingress of GDM1 and GDM2 on it. The engine at boot and the ingress are read on hardware; that a stopped PPE loses packets is not, but with that the rc3 image loses the connection in the model and otherwise not | `VERIFIED-HW` (EN=1, ingress), `INFERRED` (the loss) | FIXED in the model: ingress to the CPU ports first, off = as found. `gw040ns-ppe-diag path` tests the CPU ports on the board before HW NAT is enabled: passed there twice (`VERIFIED-HW`) |

## 2. P0

### H-01 FOE synchronisation (the blocker)

exp6 (image SHA-256 `b4ad98a44a1fdcf85fbf4b7b1d8e1495478be0b0b824364dbf5c7a3daf6d3ef1`, unpublished): the FOE table is never freed (kept and reused zeroed). That removes the write-into-freed-memory risk only; stale forwarding after a late write-back is still open (`PPE-KEEP-02/03`, `HW-NAT-H01-AB-PLAN.md`).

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

**Update (950-41).** The driver keeps a ring of four DRAM tables. Every wipe
moves `PPE_TB_BASE` to the next one while the engine is off, and a table rests
for at least a second before it is used again. A DRAM write that was issued
before the stop and lands after the restart hits a retired table. Retired
tables are zeroed, so each wipe checks all of them: an entry found there means
the stop did not stop the engine, and HW NAT is latched off until reboot
(`retired_writeback`, `retired_dirty_entries` in debugfs).

Evidence: `tests/twin/hil_late_wb.py` runs the real driver on the QEMU twin. With
exp7 a write that lands after the wipe leaves a live entry; with the ring it
does not, and offload is refused afterwards (`MODEL-TESTED`).
`tests/fuzz_ppe_gate.py` finds no stale forwarding in random sequences, and does
find it with one table. It also broke the first version, which had only two.

**Update (950-46).** Three kinds of late write get past the ring: one into an SRAM
entry (they are inside the engine and cannot be moved), one whose address the
engine computes only after the switch, and one that takes longer than the rest
time. No timeout can rule these out, so they are no longer assumed away:

- The SRAM table is switched off and no flow is bound to an SRAM slot, unless
  `en7523_sram=1`. That the engine then offers DRAM slots only is `UNVERIFIED`
  (`sram_slot_skipped` counts the others).
- Every second an audit compares all bound entries with the flows that own them
  (tuple, egress, GEM, NAT). An entry without an owner latches HW NAT off
  (`orphan_bind`). Such an entry can forward for about 1.1 s at most.
- The settle check covers all retired tables, not only the last one.

The source harness (`tests/test_ppe_gate_source.sh`) runs the driver's own code
with writes up to 6 s late. This limits the damage, it does not close H-01: that
needs to know what the silicon does.

No cache is involved: EN7523 has none (`docs/en7523-hw-nat-re.md` §15). On
reprobe the frame engine also goes through its reset lines before the table is
used (`VERIFIED-SRC` for the order; that the reset stops the DMA is `INFERRED`).

### H-02 In-place delete under traffic (mitigated)

`PPE-BIND-01` shows that under profiles where the write-back restores the
whole entry (`believed`, `busy_short_bounded`), a runtime delete of a bound
entry is undone: the flow keeps forwarding on the same GEM until hardware
aging removes it. Under the ib1-only profiles the delete holds. Stock deletes
in place (zero the whole entry, no stop, `docs/en7523-hw-nat-re.md` §6), which
is consistent with ib1-only write-back (INFERRED) but does not prove it.

Consequence before exp4b: after a firewall rule was removed, an offloaded flow
could outlive it until it aged. That is a policy bypass, even on the same GEM.

Fix (VERIFIED-SRC, compiled `W=1`): `FLOW_CLS_DESTROY` of a flow that is bound
in hardware first stops the engine (`quiesce()`, atomic), then removes the
entry; the flush work wipes and verifies the table and restarts the engine.
Bursts coalesce (a firewall reload is one flush, not hundreds). `PPE-DESTROY-01`
(MODEL-TESTED): no packet forwards between the DESTROY and the verified wipe,
in every profile. `PPE-DESTROY-02` documents the old window.

Cost: every teardown of an offloaded flow pauses all hardware forwarding for
the wipe time (the SRAM wipe is 512 port round trips plus a 20 ms settle, so
tens of ms), and traffic falls back to the CPU path meanwhile. With steady flow
churn the hardware path is used less. That is the price of not tolerating a
stale entry; the pause count is `quiesce_events` / `flush_runs`. If it proves
too costly on the modem, the options are to batch teardowns on a short timer
(which reintroduces a bounded stale window, so it needs a decision) or to
accept H-01's evidence and use in-place delete.

Still open: the **restart** after the wipe depends on H-01. If a late
write-back can land after the restart, a stopped-and-wiped engine does not
help.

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

- **H-04.** `airoha_ppe_deinit()` did not clear `EN`. The FOE table was
  `dmam_alloc_coherent()` memory, freed after remove, so the engine could keep
  reading and writing back into it. Now `EN` is cleared under the gate lock
  and `BUSY` must read clear twice. The table is no longer device-managed: a
  devres action (it runs after `remove()`) frees it only if that check passed;
  if `BUSY` never clears the table (about 1 MiB) is **leaked on purpose** and
  `dev_crit` says so, because a timeout is not quiescence. Even when it
  passes, "EN=0 stops the DMA" is an assumption (stock and upstream V1 also
  rely on it); only the diagnostic image can test it. `PPE-UNLOAD-01/02`.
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

`en7523_gpon_dir` takes 0 to 3 now, bit 1 is GPON to LAN, the default is still 1. It was left
out for fear of going around a check of the GEM port on receive. There is none: `950-30`
chooses the GEM port for what is sent, and a received packet goes to an interface by its VLAN
tag alone. What did matter is that the engine compares addresses and ports only. A flow is
bound only for a packet of its own port and VLAN (`ingress_mismatch` counts the others).

IPv6 uses the entries of 64 bytes of the stock driver. The 80-byte layout of other
projects does not apply. The source address is a slot of the UPD memory (`953-06`).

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

- **H-12 (fixed).** `preflight` skipped the qdisc check when `tc` was not
  installed, and ignored a failing `tc`. The image config had no `tc` at all
  (no busybox `tc` applet, no `tc-tiny`), so the check never ran. Now a missing
  or failing `tc` refuses, and both image configs carry `tc-tiny`. A missing
  `tc` still cannot be worked around by the user without installing it.
- **H-13.** The reference model has entries and a table, not packets. See
  `docs/en7523-ppe-twin-spec.md` §8 for what a QEMU twin has to add.

## 6. Release gate for the next exp

| Condition | State |
|---|---|
| ARM build of the patched driver | `airoha_ppe.o` builds with `W=1`, no warnings. RAM-boot diagnostic image built from this tree (exp5, not published): 9,899,875 B, SHA-256 `24521a53fd51170fbb4e0cb5a445a0b0594585ebd5c1c438b1b9f19cb9b5caf0` (the earlier exp4 image `7e6cab18...` is superseded: it lacks the PPE-init isolation, the MTU fix and the drain knob); HDR2/FIT/RAM-bound checks pass (+3.42 MiB margin), no GPON/Wi-Fi modules, DTB MTD read-only. The full sysupgrade image was **not** rebuilt. Neither image has been booted on the modem. exp6 (FOE table kept, not freed; unpublished): 9,900,663 B, SHA-256 `b4ad98a44a1fdcf85fbf4b7b1d8e1495478be0b0b824364dbf5c7a3daf6d3ef1`, `airoha_ppe.o` and `airoha_eth.o` build with `W=1` and no warnings, HDR2/FIT/RAM checks pass (+3.42 MiB), no GPON/Wi-Fi modules, MTD read-only; supersedes exp5. |
| checkpatch | Not applicable to an OpenWrt overlay patch; the upstream kernel PRs are checked separately |
| Automated regression tests | `tests/test_accel_preflight.sh` (48), `test_accel_safety.sh`, `test_twin_ppe.sh`, model vectors (25 x 6 profiles) |
| Stock-RE vs implementation table | H-09 |
| Known fail-open bugs | None known after H-07; H-02 is a documented policy-bypass window |
| Default | OFF, non-persistent |
| Stable v1.2.0 | Untouched |
| NAND / bootloader / optical safety | Untouched (`950-40` does not touch `airoha_xpon`, PLOAM or OMCI sources; checked by test) |
| Silicon test | **None. No stable release.** |

exp7 (unpublished RAM-boot image, driver change only): `en7523_age_off`
parameter (default 0) and a 20 ms settle before the kept FOE table is zeroed
on reprobe. SHA-256 `47f694d641068972552681917a391454efc9d731e1adb994e0ca2e1d51dbd3cd`,
9,898,695 B, FIT SHA-1 OK, RAM margin +3.42 MiB, all 10 MTD partitions
read-only in the embedded DTB. H-01 stays BLOCKED for silicon.

The single combined device procedure (S0 stock read-only, S1 RAM-boot, S2 lab arms A0..A3) is `docs/SILICON-SESSION-RUNBOOK.md`.

rc1 (unpublished, full and RAM-boot image from a clean checkout): hashes in
`docs/RELEASE-v1.3.0-rc1.md`. Supersedes exp7 for every measurement.
