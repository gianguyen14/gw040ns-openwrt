# H-01: A/B plan and measurement protocol

H-01 is the late-write-back question: can the PPE write an old FOE entry
back after the driver stopped it, wiped the table and restarted it. Software
cannot close it; only a hardware measurement can. This document is the plan
and the tooling. **Nothing here has been run on silicon.**

Evidence labels: `VERIFIED-SRC`, `VERIFIED-STOCK-RE`, `MODEL-TESTED`,
`UNVERIFIED`, `VERIFIED-HW` (only for what a script below printed from a
modem).

## 1. The two stop sequences

| | A (`en7523_drain=0`, default) | B (`en7523_drain=1`) |
|---|---|---|
| step 1 | clear `PPE_GLO_CFG.EN` | GDM1/GDM2 ingress (`GDM_FWD_CFG` low 16 bits) -> CPU port, write barrier, read-back, `en7523_drain_us` delay |
| step 2 | wait BUSY, wipe, verify, settle, verify | clear `EN` |
| step 3 | set `EN` | wait BUSY, wipe, verify, settle, verify |
| step 4 | | set `EN`, then put the ingress back (only a port still holding our value) |
| engine left off | | everything is put back as found at boot (since 950-90: engine on, ingress on PPE1) |
| source | v1.2.0 / exp4 | stock `SetGdmaFwd` + upstream V1 `disarm`/`arm` order |

Implemented in `950-40` (item 13). `en7523_drain_port`: 15 (default) = the CPU
port `PPE_DFT_CPORT` already holds for that GDM, 0 = CDM1, 5 = CDM2 (stock's
EN=0 value). State is visible in debugfs `en7523_accel`:
`gdm_redirected`, `gdm1_fwd`, `gdm2_fwd`.

Model (`PPE-DRAIN-01/02/03`, `MODEL-TESTED`): only the driver's register
order and restore rules. That a CPU-port ingress bypasses the PPE and drains
work already in it is **not** modelled as a fact.

Open risk of B: a wrong target port black-holes the GDM while the engine is
stopped (tens of ms per stop). That is why it is opt-in and volatile.

## 2. What would settle H-01

Run both sequences under identical load and count, per stop/restart:

1. entries bound after the verified wipe (debugfs `bound`, `last_stale`,
   `late_writeback`)
2. packets of a destroyed flow that still leave in hardware after the gate
   finished

(2) is measured by `tests/hw/h01-measure.sh`: a steady UDP stream (known pps)
matching one rule; the rule is replaced by `counter drop` and the conntrack
entry deleted; after the gate reports done, every packet must take the CPU
path and hit the drop counter. Drops per second below 90% of the send rate
mean something is still forwarding in hardware.

| Matrix | values |
|---|---|
| sequence | A, B (port auto), B (port 0), B (port 5) |
| trigger | `destroy` (rule + conntrack), `disable` (`gw040ns-accel disable/enable`) |
| load | 1 kpps, 50 kpps, line rate small packets |
| cycles | 50 each |

Reading the result:

| Observation | Means |
|---|---|
| A passes all, `late_writeback` stays 0 | no late write-back seen at this load; **not** proof, but the exp4 gate is not contradicted |
| A fails, B passes | steering helps; B becomes the candidate default after more runs |
| both fail | `EN=0`/BUSY do not stop write-back; HW NAT stays off (no software mitigation exists) |
| B drops traffic (CPU does not receive) | target port wrong for that GDM; try the other value |
| `late_writeback` > 0 in any run | write-back after a clean read-back happened: hardware profile `busy_short_*`; record `last_stale` and timing |

A pass is `VERIFIED-HW` for that stream, build, load and count only.

## 3. Stage 0: RAM-boot diagnostic image (no GPON, no flow)

`gw040ns-ppe-diag sram|busy` answers two things only: does the SRAM port work
with `EN=0`, and does BUSY ever set on an idle engine (and for how long after
`EN=0`). It cannot see write-back (no bound flow). Do this before Stage 1.

## 4. Stage 1: lab modem with GPON (needs an OLT test VLAN)

Preconditions (the script refuses without them): hardware offload on, no
fault, engine on, at least one bound entry, `GW040NS_H01_TEST_VLAN=1`.

```sh
GW040NS_H01_TEST_VLAN=1 sh h01-measure.sh --match 'udp dport 5001' --rate 1000 \
	--drain 0 --cycles 50
GW040NS_H01_TEST_VLAN=1 sh h01-measure.sh --match 'udp dport 5001' --rate 1000 \
	--drain 1 --cycles 50
```

What it changes and reverts on exit: one `inet fw4 forward` rule commented
`h01`, conntrack entries of that stream, the volatile `en7523_drain`
parameter, and (disable trigger) `gw040ns-accel disable/enable`. It never
writes GPON/optics, OMCI, NAND or boot flags.

Abort conditions: `fault 1`, `engine_busy_timeout` > 0, `sram_selftest_fail`
> 0, the OLT drops the ONU, or the stream stops re-offloading. Rollback:
`gw040ns-accel disable`, reboot (HW NAT never persists across boots).

## 5. DMA ownership at unload and reprobe (audit)

| Case | Behaviour | Label |
|---|---|---|
| clean unload | EN cleared, BUSY clear twice, table **kept** (not freed) and reused zeroed at the next probe (exp6) | `VERIFIED-SRC`, `MODEL-TESTED` (`PPE-UNLOAD-01`) |
| BUSY stuck at unload | table leaked on purpose, `dev_crit`; `leak` flag is static and survives the module's own re-probe within the same load | `VERIFIED-SRC`, `MODEL-TESTED` (`PPE-UNLOAD-02`) |
| reprobe after a leak | `foe_alloc` sees the old pointer and refuses (`-ENOMEM`, `dev_crit`): the old region is never handed out again, no second table is allocated, `TB_BASE` is not rewritten | `VERIFIED-SRC`, `MODEL-TESTED` (`PPE-REPROBE-01`) |
| rmmod + insmod | not possible: `CONFIG_NET_AIROHA=y` in this kernel, the driver is built in; only a sysfs unbind/bind exists, and the static `leak` state persists across it, so the refusal above applies. A kernel built with `=m` would lose the flag on rmmod, but then the module's pages stay allocated (leaked, never reused) and a new probe takes a new table: set `=y` or reboot after a leak | `VERIFIED-SRC` (config), `INFERRED` for the `=m` case |
| probe failure after the table is allocated | devres frees the table; the engine was never enabled; `TB_BASE` still points at it until the next probe | `INFERRED` (relies on EN=0 stopping DMA) |

## Arms after the stock hook trace (exp5b, corrected in exp5c)

`en7523-hw-nat-re.md` §9: the stock timer that follows EN is never armed. The
real stock sequence is static, in `hw_nat` unload: steer **all four** classes
(GDM1 -> CDM1, GDM2 -> CDM2) first, then `PpeSetCacheEbl(0)`, then clear EN.
There is no runtime stop in stock at all. Arms to measure:

| Arm | Setting | Relation to stock |
|---|---|---|
| A0 | EN only (`en7523_drain=0`) | not stock; baseline for what BUSY shows |
| A1 | drain all classes to the CPU port in `PPE_DFT_CPORT` (`en7523_drain=1`) | **same as stock unload** (GDM1 -> CDM1, GDM2 -> CDM2) |
| A2 | drain all classes to CDM2 (`en7523_drain=1 en7523_drain_port=5`) | not stock for GDM1; tests whether the target port matters |

Which class carries the flow that matters is not known; the measurement
(`tests/hw/h01-measure.sh`) must record `gdm1_fwd`/`gdm2_fwd` from debugfs per cycle.

## When BUSY does not cover write-back

If silicon shows BUSY=0 can still be followed by a table write-back, no
register sequence can be proven sufficient, so the safe design is to make
the late write harmless rather than to prove it cannot happen:

1. Never return the FOE table to the allocator once the engine has been
   enabled: keep the buffer for the life of the kernel and reuse it at the
   next probe (about 1.08 MiB retained). A late write then lands in memory
   we still own.
2. Re-initialise the table only after EN=0 and a settle time of at least the
   measured late-write window (H-01 measurement), and zero it at reuse.
3. Keep the current rule for unproven isolation (leak, refuse re-probe).

Rule 1 is implemented unconditionally in the exp6 patch (no knob: a freed
table is never the safer choice). It changes memory ownership only, not
the packet path, and is `MODEL-TESTED` at best until measured.

## DMA lifetime of the kept table (exp6)

`VERIFIED-SRC` (patch 950-40, `airoha_ppe_en7523_foe_alloc`):
- The table is one `dma_alloc_coherent()` against the Ethernet platform
  device, remembered in a static (`en7523_foe_buf`). `CONFIG_NET_AIROHA=y`, so
  the only unbind/bind is sysfs; the `struct device` is the same across it and
  EN7523 has no IOMMU, so the bus address stays valid and equal across probes
  (`TB_BASE` is rewritten with the same value).
- The devres action no longer frees. A proven stop keeps the table; the next
  probe zeroes it (`memset`) before `TB_BASE` is written and before any
  engine enable. A size mismatch or the `leak` flag refuses the probe.
- Ownership: only the driver ever frees or reuses it; nothing else holds the
  pointer. A device removal path that really destroys the `struct device`
  (not reachable here) would invalidate the static: out of scope while the
  driver is built in.

What this does **not** do (negative controls, `MODEL-TESTED`, vectors
`PPE-KEEP-02/03`): zeroing the kept table at reprobe does not make a late
write-back harmless. In profile `busy_short_unbound` a write-back that lands
after the probe's flush gate has verified resurrects the bound flow (forward
on GEM 0x102 after the table was zeroed) and, when the firewall rule had been
removed first, forwards traffic the policy dropped. Landing before the gate is
wiped by the gate in every profile. So the allocation policy removes the
memory-corruption risk, not the stale-forwarding risk; H-01 for the second
stays open and needs the silicon measurement (late-write window and whether
EN=0 plus a settle time before re-enable is enough). A longer settle at
reprobe is the only software lever, and its length is a measured value, not
something to guess.

## Arm A3: stop aging before EN (exp7)

Mainline `mtk_ppe_stop()` clears the aging bits in `TB_CFG` and disables the
entry cache before it clears `GLO_CFG.EN`. Our stop path clears EN only (and
steers the GDMs with `en7523_drain`). Aging is the one engine activity that
writes FOE entries without a packet in flight, so it is a plausible source of
a write-back that BUSY does not cover.

`en7523_age_off=1` (volatile, default 0) clears the six aging enable bits
(`PPE_TB_CFG` 6..11) before EN is cleared and sets them again before EN is
set, under the same gate lock. `tests/hw/h01-measure.sh --age-off 1` toggles it
for one run and restores it.

- Evidence: VERIFIED-SRC for the mainline order; stock `hw_nat` has no such
  step (its unload path only calls `PpeSetCacheEbl(0)` and clears EN), so this
  is **not** a stock behaviour.
- Result on silicon: **UNVERIFIED / BLOCKED**. If `late_writeback` stays at 0
  with A3 and moves with A0, aging is the source; if both stay at 0, H-01 is
  not reproduced by this measurement. Neither outcome has been observed.
- Reprobe: the kept table is zeroed only after `EN7523_PPE_SETTLE_MS` (20 ms),
  so a late write-back of the previous session has time to land before the
  memset. That bounds nothing; it only narrows the window.
