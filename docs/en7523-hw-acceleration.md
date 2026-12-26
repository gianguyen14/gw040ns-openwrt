# EN7523 hardware acceleration (v1.3.0-gw040ns)

Status: **experimental (v1.3.0-exp3), disabled by default, not validated on
physical hardware.**
v1.3.0 adds host-programmed PPE flow offload for LAN↔GPON traffic (patch
`950-40`). With the switch off (the default), v1.3.0 forwards traffic exactly
like v1.2.0.

Every statement below is labelled with how it was established:

| Label | Meaning |
|---|---|
| **[HW]** | Observed on a running GW040-NS |
| **[STOCK-RE]** | Read from the disassembly or DTS of the GW040-NS stock firmware (MTD dump) |
| **[SRC]** | Read from the Linux 6.18.54 source used for this build |
| **[INFERRED]** | Deduced from the above, not observed directly |

Nothing about the new datapath is **[HW]** yet.

---

## 1. Evidence base

All stock evidence comes from the device's own rootfs (`mtd3`, squashfs at offset 0),
read from a private backup that is not published. The same files appear byte-identical in two other
EN7523 stock images (`42x6`, `G040E5`).

| Item | Value |
|---|---|
| `userfs/npu_rv32.bin` | 60 552 B, sha256 `672713bed56b29fe73f4c0bf357502ccff206b7a0cf78c802c0761f8174b11e0` |
| `userfs/npu_data.bin` | 712 B, sha256 `546d7e0bcf97b7d7e80808c236f8afacecf03db6b43003c74bc197a5d973219a` |
| `lib/modules/npu.ko` | `license=GPL`, "EcoNet NPU Host Driver" |
| `lib/modules/hw_nat.ko` | `license=Proprietary` (used only for analysis, never shipped) |
| `lib/modules/fe_core.ko` | `license=Proprietary` |
| `lib/modules/mt_whnat.ko` | `license=GPL`, "Register for MTK WIFI-to-Eth Offload Engine" |
| `lib/modules/gpon_flow.ko`, `xponmap.ko` | `license=GPL` |

The disassembly was done with the OpenWrt `arm-openwrt-linux-objdump -dr`
(relocations resolved). No stock binary or firmware blob is redistributed.

---

## 2. NPU

| Finding | Label |
|---|---|
| The stock DTS has `npu@1e800000`, `compatible = "econet,ecnt-npu"`, `reg = <0x1e800000 0x60000 0x1e900000 0x313000>`, 7 interrupts (SPI 0x76–0x7b, 0x7d), and `memory-region` = `npu_binary@84000000` (1 MiB, no-map). | [STOCK-RE] |
| The second window `0x1e900000/0x313000` matches the upstream EN7581 `npu@1e900000` size exactly. | [STOCK-RE]+[SRC] |
| `npu.ko init_module` copies `npu_rv32.bin` (limit `0x200000`) into the reserved region and `npu_data.bin` (limit `0x10000`) into the NPU-local SRAM window, then boots cores 0–3. These limits equal `NPU_EN7581_FIRMWARE_RV32_MAX_SIZE` / `..._DATA_MAX_SIZE` in `airoha_npu.c`. | [STOCK-RE]+[SRC] |
| The core is RV32 ("Cyc_Cnt", "MCAUSE", "MEPC" CSR dump strings). Version string `V1.001`, build date `Nov 10 2022`. | [STOCK-RE] |
| **The firmware implements only Wi-Fi offload.** Its strings cover MT7916/MT7915 RX descriptors, BA reordering (`npu_ba_reorder`, `ba_indicate_reordering_mpdus_le_seq`), `wifi_mail_*` mailbox handling, PCIe base and `hw_rx_desc` setup, and "Support NPU Wifi offload". It contains no PPE, HWNAT, FOE-init or flow function. | [STOCK-RE] |
| The upstream `airoha_npu` PPE protocol (`NPU_FUNC_PPE`, `PPE_FUNC_SET_WAIT_HWNAT_INIT`) therefore has no counterpart in the EN7523 firmware. | [INFERRED] |

**Consequence:** hardware NAT on EN7523 does not need the NPU. The stock
`hw_nat.ko` programs the FOE table from the host. v1.3.0 does the same and does
**not** boot the NPU. That also keeps the proprietary NPU firmware out of the
image.

---

## 3. PPE / FOE flow entry

### 3.1 Register use (host-side, from `airoha_ppe_hw_init()`, EN7523 branch) [SRC]

| Register | Value programmed |
|---|---|
| `REG_PPE_TB_BASE(i)` | `foe_dma + sram_table_size` (DRAM part of the table) |
| `REG_PPE_TB_CFG(i)` (FE+0x0e1c) | SRAM+DRAM tables on, hash modes, **entry size 64 B (BIT(3)=0, fixed by 950-40)**, age enables, keepalive 3, search-miss 3 |
| `REG_PPE_PPE_FLOW_CFG(i)` | IPv4 NAPT/NAT, IPv6 3T/5T route, L2 bridge on, 6RD off |
| `REG_PPE_BND_AGE0/1`, `REG_PPE_UNBIND_AGE`, `REG_PPE_BIND_RATE` | 60 s / TCP-FIN 1 s / bind after 0x1e packets |
| `REG_PPE_HASH_SEED` | `PPE_HASH_SEED` |
| `REG_PPE_GLO_CFG(i)` | `PPE_GLO_CFG_EN` |
| `REG_PPE_DFT_CPORT(ppe, fport)` | CDM1 for QDMA0 ports, CDM2 for QDMA1 (xPON) |
| `REG_PPE_RAM_CTRL` / `REG_PPE_RAM_ENTRY` | direct host write of SRAM entries (no NPU) |

These registers were already used by the community EN7523 port. Before v1.3.0
they were never reached on GW040-NS: `airoha_ppe_offload_setup()` required an
NPU device, and no NPU node existed.

### 3.1a Entry size: a latent bug fixed in 950-40 [STOCK-RE]+[SRC]

In `hw_nat.ko init_module`, the code at `0x3cb0` sets `TB_CFG(0xbfb50e1c) |= BIT(3)`
when `foeSize == 80`, and the code at `0x4124` clears BIT(3) when `foeSize == 64`.
So BIT(3)=1 means 80-byte entries.

The 6.18 tree defines `PPE_ENTRY_SIZE 64`, with an IPv6 layout that has data@40,
ib2@44 and l2@48. The community EN7523 `hw_init` nevertheless set BIT(3)=1. The
host would then write 64-byte entries while the PPE walked them with an 80-byte
stride. This was never seen in practice because the PPE was never initialised
on GW040-NS.

The stock `PpeSetPortInfo` IPv6 offsets (+41, +45, +50) are the 64-byte
layout. 950-40 therefore programs BIT(3) from `PPE_ENTRY_SIZE`, which gives 0.
It also pins these offsets with `static_assert()`:

- `sizeof == 64`
- `ipv4.ib2 @16`, `ipv4.data @40`, `ipv4.l2.etype @46`
- `ipv6.data @40`, `ipv6.ib2 @44`, `ipv6.l2.etype @50`

The build fails if any of them drifts.

**exp3 confirmation [STOCK-RE].** The GW040-NS `hw_nat.ko` from the MTD dump
(SHA-256 `08d7e292…`) is loaded as `insmod hw_nat.ko SRAM_FOE_NUM=7` with
the default `PPE_FOE_LEN=64`. That gives `foeSize` 64, 512 SRAM entries and
BIT(3)=0. Its 64-byte IPv6 fill path writes data@40, ib2@44, SP_TAG@50 and
SMAC_ID. The 80-byte IPv6 layout of upstream b04cf6cb applies only to
`PPE_FOE_LEN=80` and is **not** used. Details:
[`en7523-hw-nat-re.md`](en7523-hw-nat-re.md).

### 3.2 FOE entry layout used for GPON egress

IB2 bit layout in stock `PpeSetInfoBlk2` (`0x1c4f4`): PSE port `[8:5]`, QoS
bit 9, `[23:13]` port-AG. This matches `AIROHA_FOE_IB2_*` in the source.
[STOCK-RE]+[SRC]

Stock `hw_nat.ko PpeSetPortInfo` (`0x1d7a0`) dispatches on the TX magic. The
GPON WAN magic `0x727a` is set by `xpon.ko gwan_prepare_tx_message`, and
`0x7275` by `eth.ko` for LAN. For an IPv4 entry (`r4` = FOE entry, `r6` = QDMA
TX message of the learning packet), the stock code at `0x1dd64…0x1dda0` does
the following [STOCK-RE]:

| Entry byte offset | Field (6.18 struct) | Source |
|---|---|---|
| +41 bits 7:3 | `ipv4.data` `AIROHA_FOE_CHANNEL` | TX-msg channel |
| +41 bits 2:0 | `ipv4.data` `AIROHA_FOE_QID` | TX-msg queue |
| +42 | `ipv4.data` `AIROHA_FOE_SHAPER_ID` | TX-msg byte 0 |
| +17 bit 1 (IB2 bit 9) | `ipv4.ib2` `AIROHA_FOE_IB2_PSE_QOS` | set to 1 |
| +46 (u16) | `ipv4.l2.etype` = **SP_TAG** | TX-msg SP_TAG (GEM port) |

The IPv6 branch (`0x1da78…`) writes the same fields at +45 (IB2) and +50
(`ipv6.l2.etype`). The offsets match the 6.18 structures exactly:
`ipv4.ib2`@16, `ipv4.data`@40, `ipv4.l2.etype`@46, `ipv6.l2.etype`@50. [SRC]

`PpeGemportCheck` (`0x1b7f4`) and `PpeTxHandler` (`0x217d0`) keep the learning
packet's GEM (`skb+0xc6`) in a host-side extension table (`foe_ext[idx]+0x48`).
They delete the hardware entry when a later packet arrives with a different
GEM ("Gemport changed, delete the original entry"). [STOCK-RE]

### 3.3 GPON metadata relationship [SRC]+[STOCK-RE]+[INFERRED]

```
OMCI (GEM port CTP / T-CONT / priority queue / VLAN filter)
  └─ airoha_xpon.c installs services → airoha_eth xpon_services[] (gem, tcont, queue, vlan, pcp)
       ├─ CPU path  : QDMA TX msg0 {CHAN=T-CONT, QUEUE=queue, SP_TAG=GEM}, msg1 {NBOQ=T-CONT, FPORT=GDM2}   [HW: works in v1.2.0]
       └─ PPE path  : FOE {data.CHANNEL=T-CONT, data.QID=queue, IB2.PSE_PORT=GDM2, IB2.PSE_QOS=1, l2.etype(SP_TAG)=GEM}  [STOCK-RE layout, not yet HW]
```

In v1.3.0 the PPE values come from the same service lookup the CPU path uses.
`airoha_eth_xpon_flow_tx_info()` calls `airoha_eth_xpon_lookup_service()`, so a
hardware flow selects the same GEM, T-CONT and queue as the software path would
for the same VLAN.

---

## 4. Wi-Fi (MT7916) acceleration

| Finding | Label |
|---|---|
| The stock DTS declares `wdma` (`en751221,wdma`, `0x1fa06000`+`0x1fa06400`, 6 IRQs) and `wed`/`wed2` (`en751221,wed`, `0x1fa02000`, `0x1fa03000`, `wed_num = 2`, `pci_slot_map = <0 1>`). | [STOCK-RE] |
| `mt_whnat.ko` (GPL) exports `wed_init`, `wed_ring_init`, `wed_tx_ring_init`, `token_info_init`, `wdma_init` and `wdma_rx_ring_init`. This is the MediaTek WHNAT/WED v1 driver model. | [STOCK-RE] |
| **Correction to v1.2.0 docs:** v1.2.0 said EN7523 has no WED/WDMA. The stock DTS and `mt_whnat.ko` show that EN7523 has WED v1–style blocks. Their compatibility with Linux `mtk_wed` has not been established. | [STOCK-RE] |
| The NPU firmware also carries a Wi-Fi RX-offload path (BA reorder, RX descriptors), used by the stock `mt7916_ap.ko` stack. | [STOCK-RE] |

Transmit offload through the WED is in the tree, off by default and not run on
hardware: see [WIFI-OFFLOAD-DESIGN.md](WIFI-OFFLOAD-DESIGN.md). With the default
setting Wi-Fi uses the validated mt76 software path and the PPE refuses Wi-Fi
flowtable entries.

---

## 5. Checksum, SG and TSO

| Finding | Label |
|---|---|
| `airoha_eth` already advertises `NETIF_F_IP_CSUM / IPV6_CSUM / SG / TSO / TSO6` (`AIROHA_HW_FEATURES`). It fills the QDMA TX message TCO/UCO/ICO/TSO bits. | [SRC] |
| Stock `tso2.ko` is a LAN-only helper (`tso_lan`, `qdma_bm_transmit_packet_tso`, `tsoShortcut`) on top of the same QDMA descriptor bits. No separate checksum or segmentation engine was found. | [STOCK-RE] |
| GDM2/xPON generic offloads stay as in v1.2.0. The spec forbids re-enabling the GDM2 features known to stall. | — |

**No change in v1.3.0.** The hardware capability is already in use where it is
safe (LAN). Nothing new was found to justify touching GPON TX.

---

## 6. Capability matrix

| Capability | v1.2.0 | v1.3.0 default | v1.3.0 enabled | Evidence level |
|---|---|---|---|---|
| Software flow offload (nftables) | on | on | on (fallback) | [HW] |
| PPE IPv4 TCP/UDP NAPT, LAN→GPON | — | off | yes (GEM/T-CONT from OMCI service) | [STOCK-RE]+[SRC], **not HW** |
| PPE IPv4 TCP/UDP, GPON→LAN | — | off | **not supported** (ingress allow-list), see §9 | design |
| PPE IPv6 5-tuple route | — | off | opt-in (`ipv6_tcp/udp`) | [SRC], **not HW** |
| PPPoE / single 802.1Q on WAN, upstream | sw | sw | yes (PPE VLAN/PPPoE insert, PCP 0) | [SRC]+[INFERRED], **not HW** |
| VLAN whose GEM depends on 802.1p | sw | sw | **always sw** (refused) | design |
| QinQ / DS-Lite / 6RD | sw | sw | sw | — |
| LAN→Wi-Fi (WED transmit) | sw | sw | `en7523_wed=2` + `wed_enable=1` | [STOCK-RE]+[SRC], **not HW** |
| Wi-Fi↔GPON, Wi-Fi receive (NPU) | sw | sw | sw | §4 |
| NPU boot | no | no | no | §2 |
| LAN TSO/CSUM | on | on | on | [SRC] |
| OMCI / PLOAM / management | CPU | CPU | CPU (never in the flowtable) | design |

---

## 7. Design of patch 950-40

- **Master switch** `airoha_eth.en7523_hw_offload` (default `N`).
  - While off, the driver refuses `FLOW_CLS_REPLACE` and xPON tc/flowtable
    binds (950-31 behaviour), and never initialises the PPE.
  - `DESTROY`, `STATS` and `UNBIND` always pass.
  - Writing `0` at runtime is **synchronous and fail-closed** (see *Engine gate*
    below): the write returns only after the PPE engine is stopped and the whole
    FOE table has been wiped and read back. If that read-back fails, the write
    returns an error and the PPE stays off until reboot.
- **No NPU, no `request_module()`** on EN7523. The 950-31 D-state hang happened
  while hardware offload was being set up on `eth1`. The old code called
  `request_module("airoha-npu")` from the flowtable workqueue while holding
  `flow_offload_mutex`, once per flow. That is the most likely cause, but it was
  **not reproduced**.
- **Revalidation.** Every BIND commit of a GPON-egress entry (PSE port GDM2 with
  PSE_QOS) re-resolves the service. A new entry gets the current CHANNEL, QID and
  GEM. If the service is gone, the entry stays unbound (software path). If the
  GEM or T-CONT changed under an entry that is **live** in the table, it is not
  rewritten in place: the commit is refused and the engine gate stops the PPE.
- **Engine gate (exp2, fail-closed).** The events listed below first clear
  `PPE_GLO_CFG_EN`. Clearing it is safe in atomic context and uses
  `en7523_gate_lock`, a leaf spinlock that takes no other lock:
  - disable;
  - `en7523_gpon_dir=0`;
  - leaving O5;
  - an OMCI service-table rebuild;
  - a GEM/T-CONT change under a live entry.

  With the engine off the PPE does no lookups at all, and the ingress is on the
  CPU ports meanwhile. (This said that v1.2.0 runs with the engine off. It does
  not: the engine is on from the boot on, read on hardware.) Every BIND commit is refused while
  the engine is stopped. Then, in process context:
  1. Wait for `PPE_GLO_CFG_BUSY` to clear, then wait 1–2 ms more.
  2. Zero **every** entry:
     - SRAM entries are read back from the PPE, not from the host shadow,
       and rewritten through the SRAM port;
     - DRAM entries are zeroed in the coherent table.
  3. Read everything back independently, up to 3 tries.
  4. Restart the engine only if offload is still on and no newer stop request
     arrived during the wipe (generation counter).

  If anything is still live after the third read-back, `fault` latches:
  - the engine stays off until reboot;
  - enabling returns `-EIO`;
  - the log shows `dev_crit`.

  Writing `1` again wipes and verifies once more before restarting the engine.
  - Lock order:
    `flow_offload_mutex → en7523_flush_mutex → ppe_lock → xpon_service_lock`.
  - The OMCI and link paths take only the leaf gate lock and call
    `schedule_work()`.
- **Gate hardening (exp3).** Based on the stock `hw_nat.ko` reverse
  engineering ([`en7523-hw-nat-re.md`](en7523-hw-nat-re.md)):
  - **First start.** `hw_init` no longer sets `PPE_GLO_CFG_EN` on EN7523.
    The first start runs the same wipe + verify gate as every restart. Stock
    also clears the whole SRAM at init; before exp3 the engine started on
    whatever the SRAM held.
  - **Settle and re-verify.** After a clean read-back, the gate waits
    20 ms and reads everything back again. A write-back that escaped the
    BUSY window is caught (`late_writeback`) and the wipe is retried
    (`wipe_retry`). Stock never polls BUSY, so its semantics are unknown.
  - **SRAM port self-test.** `REG_PPE_RAM_ENTRY` keeps the last value
    written. A port that acknowledged without moving data while the engine
    is stopped would make every read-back look clean. The gate writes a
    pattern into an INVALID entry, overwrites the data registers, reads the
    pattern back and clears it. On failure, `sram_selftest_fail` counts it
    and `fault` latches.
  - **Fewer timeouts.** After one SRAM port timeout, wipe and verify stop
    using the port and report the SRAM as unverifiable (fail closed),
    instead of logging up to 1,500 timeouts.
  - **Teardown.** `airoha_ppe_deinit()` marks the gate dead under the gate
    lock before `cancel_work_sync()`, so no flush work is queued after it.
- **SRAM port (950-90).** The text above describes exp2 and exp3, which used the port
  with the engine stopped. On hardware the port did not answer that way. Now the
  engine is stopped, the DRAM table is replaced by an empty one, and the engine then
  runs only for the SRAM wipe, read-back and self-test, with the SRAM table on, no
  learning on a miss, no aging and binds refused. After that it is stopped again and
  the DRAM table is verified. Unreadable entries are counted in `last_unreadable`,
  not in `last_stale`.
- **Off means off (950-90).** When the engine stays off, 13 PPE registers get the values
  they had before the set-up and are read back (`sw_path`). Writing `0` fails when
  the wipe or the registers cannot be verified.
- **On means running (950-90).** Writing `1` sets the PPE up and returns 0 only when the
  engine runs (`running`). A latched fault turns the switch off; `fault_reason` says why.
- **Upstream only.** `airoha_ppe_flow_offload_replace()` accepts a flow only when
  its ingress device is an airoha LAN GDM port, either directly or through a DSA
  user port. Everything else stays on the CPU path: GPON→LAN, PPPoE or VLAN over
  the WAN, Wi-Fi, and an unknown or missing ingress. This keeps the per-GEM VLAN
  isolation of `950-30`.
  `airoha_eth.en7523_gpon_dir` accepts only `0` and `1`; writing `2` returns `-EINVAL`.
- **No O5, no binding.** A GPON-egress bind is refused without carrier. Leaving
  O5 stops the engine at once, in the link callback itself.
- **Safe rewrite.** On EN7523, committing over a bound entry first sets it to
  INVALID (`wmb()`) and then writes the new data.
  The flow-kind mask `airoha_eth.en7523_offload` is unchanged.
- **Telemetry** in `debugfs ppe/en7523_accel`:
  - state: `ready`, `engine` (live `PPE_GLO_CFG_EN`), `quiesced`, `fault`,
    `last_stale`, `bound`, `bound_gpon_upstream`. Bound entries in SRAM are
    counted by reading SRAM back from the hardware.
  - gate: `quiesce_events`, `commit_quiesced`, `flush_verify_fail`,
    `engine_busy_timeout`
  - hardware evidence (exp3): `wipe_retry`, `late_writeback`,
    `sram_selftest_fail`
  - refusals: `replace_gated`, `commit_gated`, `gpon_lookup_miss`,
    `gpon_pcp_reject`, `gpon_dir_reject`, `ingress_reject`
  - revalidation: `gpon_revalidate_update`, `gpon_revalidate_drop`
  - flushes: `flush_runs`, `flushed_entries`

**Unchanged:** R10 optical safety, the central TX gate, the rogue-ONU and
TX-fault latches, O7, PLOAM, OMCC AES, GEM encryption, BIP, DBA, the
extended-preamble gate, and the dual-slot layout.

---

## 8. Using it

```sh
gw040ns-accel status          # switches, PPE state, counters
gw040ns-accel preflight       # fail-closed checks only (list below)
gw040ns-accel enable          # this boot only: pre-checks, kernel switch, flow_offloading_hw=1, fw reload
                              # (rolls back by itself if fw4 rejects the offload flowtable)
gw040ns-accel validate        # PASS/WARN/FAIL report (run after some WAN traffic)
gw040ns-accel disable         # stops the PPE and wipes it (kernel-verified), flow_offloading_hw=0, fw reload
```

**Pre-checks (exp2: fail-closed).** If a value cannot be read, the check
counts as failed. In exp1 a missing `omcictl` skipped every GPON check, and a
missing `bosa-alarms` line read as 0. `enable` refuses unless all of these hold:

- the kernel has 950-40 and no PPE `fault` is latched;
- no `gw040ns-gpon-guard` safe mode, crash sentinel or RAM-overlay fallback;
- `omcictl status` runs and reports:
  - `state: 5`;
  - `agent-operational: 1`;
  - `fake-omci: 0`;
  - `bosa-alarms: 0`;
  - a numeric `ifindex`;
- EN7571 diag reads exactly `ready: 1 (tx_enabled=1 tx_fault=0 i2c_failed=0)`.
  This is the R10 TX gate state.
- the GPON netdev with that ifindex exists and has carrier;
- every VLAN device can be inspected and has no non-zero egress 802.1p mapping;
- no shaping qdisc (cake, htb, hfsc, tbf, drr, qfq, ingress, clsact) on a WAN
  device, because the PPE would bypass it.

**Disable is verified.** `disable` (and `apply boot`) report success only when
all of these hold:
- the kernel accepted `en7523_hw_offload=0`;
- debugfs shows `engine 0`, `bound 0` and `fault 0`.

Otherwise the command prints `FAIL-CLOSED`, still resets
`flow_offloading_hw`, exits non-zero and tells you to reboot.

LuCI: **Network → Hardware Acceleration**.

**Recommended first test** (the PON is shared, so keep every change reversible):

1. Take a baseline with `gw040ns-validate` and a speed test, with acceleration
   off.
2. Run `gw040ns-accel enable`, generate traffic, then run
   `gw040ns-accel validate`.
3. Check `dmesg` for PPE errors.
4. Confirm the GPON state stays O5 and OMCI stays operational.
5. If anything looks wrong, run `gw040ns-accel disable`. The software path
   resumes immediately.

**Rollback levels:**

1. `gw040ns-accel disable`: runtime, no reboot. The PPE engine is stopped and
   the table is empty (kernel-verified) until it is enabled again or the next reboot.
2. Reboot, or a power loss or crash: HW NAT is **always off after boot**. The
   exact v1.2.0 datapath is back and the PPE is not initialised. There is no
   persistent "enabled" option at all.
3. `sysupgrade` back to the v1.2.0 image (Slot B).
4. `gw040ns-bootflag stock && reboot`: VNPT stock firmware (Slot A).

At every boot, `/etc/init.d/gw040ns-accel` (S18, before the firewall at S19)
writes `en7523_hw_offload=0` and resets `flow_offloading_hw=0` if it is 1 (up to
v1.3.0-rc3 this script never ran). `enable` only stages the firewall option in `/tmp`,
and goes back to software after 180 s unless `gw040ns-accel keep` is given. Failsafe mode runs neither script. The kernel
default is off, so LAN, SSH, LuCI and failsafe keep the v1.2.0 behaviour.

---

## 9. Known limitations

- **None of the new datapath has run on hardware.** The GEM/T-CONT FOE encoding
  is copied from stock `hw_nat.ko`. Whether the 6.18 QDMA1 hardware-forward
  queues deliver PPE traffic to the right T-CONT is unproven.
- Firewall semantics and traffic shaping are the same as for software flow
  offload: offloaded flows bypass egress qdiscs (as in v1.2.0 with
  `flow_offloading=1`).
- After an OMCI service change or an O5 loss, unbound flows are rebound only
  when the PPE reports them to the CPU again. Each rebind is revalidated against
  the current service table. After a runtime disable, nothing is rebound.
- **802.1p:** the PPE inserts the WAN VLAN tag with PCP 0. `gw040ns-accel enable`
  refuses to switch on if any VLAN device has a non-zero egress priority mapping,
  or if a VLAN device cannot be inspected.
- **Shaping:** `enable` refuses while a shaping qdisc is on a WAN device
  (SQM/QoS would be bypassed).
- **Every engine stop drops all hardware flows**, not only GPON ones: after an
  O5 loss or OMCI change, every flow goes through the CPU until the PPE reports
  it again. This is deliberate. It is simpler to verify than a selective
  flush. An OMCI rebuild that leaves the service mapping unchanged does not
  stop the PPE.
- PPPoE over GPON stores the GEM in `l2.etype` and relies on IB1.PPPOE for the
  PPPoE header, as the DSA path does. This is copied from stock and has not been
  validated on hardware.
- Per-flow hardware byte/packet counters are not available (EN7523 64/80-byte
  entries have no NPU stats). `nft` flow counters are not updated for
  hardware-forwarded packets.
- Wi-Fi acceleration and the NPU are not implemented (§2, §4).
- Downstream (GPON→LAN) offload is **not supported** in this release. Its PPE key
  is the 5-tuple, not the ingress GEM, so it could not enforce the 950-30 per-GEM
  VLAN isolation. The stock firmware has the same gap: `PpeGemportCheck` only
  sees packets that reach the CPU.
- The five patches `100-*`, `110-*`, `202-29/30-*` and `610-*` were already in the
  v1.2.0 build tree but were untracked on `main`. v1.3.0 tracks them; their
  content is unchanged.

---

## 10. Safety audit of 950-40 (v1.3.0-exp1, updated for exp2 and exp3)

Every finding below comes from reading the patched source. None of it has been
tested on hardware.

| Area | Finding | Result |
|---|---|---|
| FOE stride | 64-byte struct, TB_CFG BIT(3)=0 (stock: BIT(3) only for foeSize 80), `static_assert` on size and offsets | **fixed** (was 80-byte stride) |
| Alignment | `dmam_alloc_coherent` table, entries at `i*64`; SRAM commit writes 16 words | OK |
| Endianness | LE ARMv7 host, LE FE registers; MAC fields use `get_unaligned_be*` as upstream | OK |
| DMA coherency | FOE table is coherent (uncached on ARMv7); `wmb()` before `ib1`; no PPE DRAM cache register in this tree | OK [INFERRED: no cache] |
| Bind ordering | upstream wrote data with the old BIND still set | **fixed**: INVALID + `wmb()` first |
| Flush race | HW `ib1` timestamp write-back could resurrect BIND | exp1: two passes 2–4 ms apart (time-based only). **exp2: engine stopped first**, wait for BUSY, wipe, read back; re-wipe on enable |
| Async disable | exp1: `=0` scheduled a work item and returned while entries could still forward | **fixed (exp2)**: synchronous stop + wipe + read-back; error return; `fault` latch |
| SRAM invalidation | exp1 trusted the host shadow of SRAM entries | **fixed (exp2)**: SRAM read back from the PPE, every entry rewritten, verified |
| Service change window | exp1: stale GEM entries kept forwarding until the work item ran | **fixed (exp2)**: engine stopped inside the service-table update (leaf lock), before the OMCI path returns |
| Live GEM rewrite | exp1 rewrote a live entry's GEM in place | **fixed (exp2)**: refused + engine stop + wipe |
| Preflight | exp1: missing `omcictl` skipped GPON checks; missing `bosa-alarms` read as 0; unreadable VLAN skipped | **fixed (exp2)**: fail-closed, plus R10 diag, carrier, guard safe mode, fake-OMCI and shaping checks |
| Lock order | `ppe_lock(bh) → xpon_service_lock(bh)`; service/link paths only `schedule_work()`; `flow_offload_mutex` never under either | OK |
| RTNL | no RTNL taken; ingress lookup uses `dev_get_by_index_rcu` under RCU | OK |
| GEM/T-CONT IPv4 | CHANNEL/QID in `ipv4.data@40`, GEM in `l2.etype@46` | matches stock |
| GEM/T-CONT IPv6 | `ipv6.data@40`, `ib2@44`, `etype@50` | matches stock (IPv6 off by default) |
| OMCI change | service rebuild → flush GPON entries; every rebind re-resolved | OK |
| First engine start | exp2: `hw_init` set `PPE_GLO_CFG_EN` with the SRAM content unverified | **fixed (exp3)**: engine started only by the verified gate |
| Silent SRAM port while stopped | exp2 read-back could return the zeros it had just written | **fixed (exp3)**: SRAM port self-test, fail closed |
| Late write-back past BUSY | exp2 relied on BUSY (+1–2 ms) | **narrowed (exp3)**: 20 ms settle + second read-back; unbounded full-entry write-back stays residual (§11) |
| Teardown vs quiesce | a quiesce racing `deinit` could queue work after `cancel_work_sync()` | **fixed (exp3)**: `en7523_dead` under the gate lock |
| Runtime delete vs write-back | a full-entry write-back could undo a `DESTROY` (same GEM, policy only) | profile-dependent; stock deletes in place, which points to ib1-only write-back [INFERRED]; device check in §11 |
| O5 loss | was not handled | **fixed**: bind refused without carrier; exp2 stops the engine in the link callback |
| PPPoE reconnect / VLAN change | netdev teardown removes the nft flows (`FLOW_CLS_DESTROY`); new flows are revalidated | OK (standard flowtable) |
| Downstream | ingress check by ifindex only matched the raw xPON netdev | **fixed**: LAN ingress allow-list, downstream impossible |
| 802.1p | HW tags with PCP 0 | **guarded** in `enable` pre-check |
| Firewall | only established flows that fw4 already accepted are offered; no change to rules | OK |
| OMCI/PLOAM | CPU-generated, never forwarded flows, never offloaded | OK |
| Fallback | every refusal returns `-EOPNOTSUPP` → nft keeps the software flow | OK |
| Optical safety | `airoha_xpon.c`, `airoha_ploam.c` and `airoha_gpon_omci.c` are not touched; in `airoha_eth.c` the xPON link and service paths only gain a call that clears `PPE_GLO_CFG_EN` and queues work | unchanged |

### 10.1 How the races were tested (exp2, exp3)

- `tests/model_ppe_gate.py` checks the engine-gate protocol exhaustively,
  over every interleaving of these agents:
  - two BIND commits;
  - an OMCI service change;
  - an O5 loss;
  - a disable followed by a re-enable;
  - the flush work item;
  - an adversarial PPE that can latch an entry and write the whole entry back
    late.

  It checks two invariants:
  - **I1:** the PPE never forwards on a stale GEM, nor without carrier.
  - **I2:** after a successful disable, the PPE forwards nothing.

  Results:
  - exp2 holds in all 30,031 reachable states (exp3: 37,699) under the
    believed profile.
  - The exp1 protocol violates I2. This shows the checker can find faults.
  - Mutation testing removed each exp2 protection in turn. Removing either the
    engine stop or the BUSY wait gives a violation. The other protections are
    defence in depth under the model.
  - The model checks the protocol at lock granularity. **It is not the C code.**
  - **exp3:** the same checker runs under **hardware behaviour profiles**:
    - BUSY covering write-backs or not;
    - bounded or unbounded late write-back;
    - full or ib1-only write-back;
    - an SRAM port that is silent while stopped.

    Results:
    - exp3 holds under every profile except one residual case: an unbounded
      **full-entry** late write-back, which no software can close.
    - exp2 violates I1 under `busy_short_bounded` and `sram_silent`.
    - Removing the exp3 settle step or the self-test is caught under the
      matching profile.

    **A model PASS is not hardware evidence.**
- `tests/twin/` holds a register-level reference model of the PPE, vectors
  and a runner that works on a host, in the QEMU twin and on the modem. See
  [`en7523-ppe-twin-spec.md`](en7523-ppe-twin-spec.md).
- `tests/test_accel_preflight.sh` runs the real `gw040ns-accel` (busybox ash,
  or dash in CI) against a fake device: `omcictl`, EN7571 diag, sysfs, VLAN proc
  files and PPE debugfs. It covers 33 cases.
  - Every pre-check fails closed.
  - `disable` only reports success after kernel confirmation.
  - The same suite run against the exp1 script fails 25 of 33 cases.
- `tests/test_accel_safety.sh` checks the static invariants of the patch and the
  init script.
- The driver builds with `-Werror` in a clean kernel build. No lockdep or KCSAN
  run was possible: this hardware cannot be emulated.

## 11. Remaining hardware-only uncertainties

None of these is settled without the modem. Each one is a field of the
hardware behaviour profiles (`tests/twin/en7523-ppe-twin.json`). exp3 is
built to fail closed, never open, whichever profile turns out true.

| # | Unknown | Stock RE says | exp3 behaviour if unfavourable | Cheapest device check |
|---|---|---|---|---|
| 1 | `PPE_GLO_CFG_EN`=0 **under traffic** stops all lookups | stock clears EN only at module exit, after redirecting GDM forwarding away from the PPE | **wrong before**: v1.2.0 was said to run with EN=0. Read on hardware on 2026-12-26 with HW NAT never enabled: EN=1, GDM1 and GDM2 → PPE1. 950-90 moves the ingress to the CPU ports before it clears EN | enable once, `disable` under iperf: no stall, `engine 0`, `bound 0` |
| 2 | BUSY (bit 31) covers in-flight write-back | stock never reads BUSY | settle 20 ms + re-read; counted in `late_writeback` | `late_writeback`/`engine_busy_timeout` after a few cycles |
| 3 | write-back width (full vs ib1) | stock deletes entries in place under traffic → ib1-only likely [INFERRED] | full + unbounded is the one **residual** profile | fw4 reload under traffic, then `bound` must fall to 0 |
| 4 | SRAM port with EN=0 | stock uses it only with EN=1; upstream probe flush writes it with EN=0 | rc3 on hardware: port did not answer, fault latched. 950-90 uses it with EN=1 | `gw040ns-ppe-diag port` on the RAM-boot image |
| 5 | runtime stop/restart is safe for other PPE state | stock never restarts at runtime | only the table is reinitialised | throughput after `disable`/`enable` |
| 6 | `TB_HASH_CFG` BIT(24) (stock sets it on HIR 12) | EN7523 = HIR 12 [INFERRED from thermal.ko] | not set by 950-40: hash placement/capacity only | read-only `devmem 0x1fb50e50` |
| 7 | QDMA GEM/T-CONT hardware-forward path, PPPoE, IPv6 | — | see §9 | see §9 |

**Minimum hardware session.** Everything else is covered offline.

1. Run `run_ppe_vectors.sh --target device` with offload off. It is read
   only.
2. Enable offload once, run traffic, then run
   `run_ppe_vectors.sh --target device --cycle`.
3. Reload the firewall under traffic and read `bound`.
4. Run the §8 throughput test.

Mask the kernel command line (stock U-Boot credentials) before sharing any
`dmesg`.
