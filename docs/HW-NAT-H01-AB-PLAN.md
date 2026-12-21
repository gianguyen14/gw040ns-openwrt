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
| engine left off | | ingress is put back to PPE1 (the v1.2.0 state) |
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
| clean unload | EN cleared, BUSY clear twice, table freed by a devres action after `remove()` | `VERIFIED-SRC`, `MODEL-TESTED` (`PPE-UNLOAD-01`) |
| BUSY stuck at unload | table leaked on purpose, `dev_crit`; `leak` flag is static and survives the module's own re-probe within the same load | `VERIFIED-SRC`, `MODEL-TESTED` (`PPE-UNLOAD-02`) |
| reprobe after a leak | `foe_alloc` sees the old pointer and refuses (`-ENOMEM`, `dev_crit`): the old region is never handed out again, no second table is allocated, `TB_BASE` is not rewritten | `VERIFIED-SRC`, `MODEL-TESTED` (`PPE-REPROBE-01`) |
| rmmod + insmod | not possible: `CONFIG_NET_AIROHA=y` in this kernel, the driver is built in; only a sysfs unbind/bind exists, and the static `leak` state persists across it, so the refusal above applies. A kernel built with `=m` would lose the flag on rmmod, but then the module's pages stay allocated (leaked, never reused) and a new probe takes a new table: set `=y` or reboot after a leak | `VERIFIED-SRC` (config), `INFERRED` for the `=m` case |
| probe failure after the table is allocated | devres frees the table; the engine was never enabled; `TB_BASE` still points at it until the next probe | `INFERRED` (relies on EN=0 stopping DMA) |

## Arms after the stock hook trace (exp5b)

`en7523-hw-nat-re.md` §8 shows stock moves only three of the four GDM classes
to CDM2 (port 5), from an asynchronous timer, never UCFQ. Arms to measure:

| Arm | Setting |
|---|---|
| A0 | EN only (`en7523_drain=0`) |
| A1 | drain all classes to the CPU port in `PPE_DFT_CPORT` (`en7523_drain=1`) |
| A2 | drain all classes to CDM2 (`en7523_drain=1 en7523_drain_port=5`) |

Which class carries the flow that matters is not known; the measurement
(`tests/hw/h01-measure.sh`) must record `gdm1_fwd`/`gdm2_fwd` from debugfs per cycle.
