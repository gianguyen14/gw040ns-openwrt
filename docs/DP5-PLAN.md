# DP5: what an outside review proposed, checked against v1.3.0

Compared with the driver sources of v1.3.0 and the named commits of
[airoha_kernel](https://github.com/Sirherobrine23/airoha_kernel). Nothing here has run on a modem.

| Proposal | Found in v1.3.0 | Decision |
|---|---|---|
| PSE reservations (`2e451b23`) | **true.** 36 queues get 64 pages each, 2304 of a pool of 1280, and the low shared threshold is written as 0 | `954-01`, needs a comparison on a modem |
| QDMA1 flow control (`05678ca8`) | **only with the test switch `txfc`**, which is off and which the firewall option does not use. The mapping after reset is left alone otherwise | `954-02`: `txfc` no longer touches the WAN side |
| Drop bits not put back exactly | no effect: the driver sets both at the start, so both on is what was found | put back what was read, in `954-02` |
| Congestion thresholds of the WAN | the chip already has the dynamic drop on, with the same triggers and 250 us as the commit sets (`0xe00700fa` in the log of a modem). Only the limits differ | compare later, small |
| Forward descriptors in DRAM (`ee7da07c`) | true, v1.3.0 sets the SRAM mode. HW NAT ran with it on a modem | read first, then a comparison of its own |
| Multicast only on the LAN side (`ee7da07c`) | true, set on both | with the descriptors |
| Accounting bits (`5ba3edf2`) | true, packets of the CPU count in group 0 | counters only, no speed |
| CPU frequency (`1551e953`) | no driver. The package number of one modem (`0x0203e80e`, 14) is EN7529CT in the table of that commit, limit 1.0 GHz. So nothing above 1.0 GHz; whether it runs at that is not known | read first |
| Thermal calibration (`8649e407`) | the driver of v1.3.0 already reads the revision, the package and the eFuse, and falls back when it is not valid | nothing to do |
| RPS and IRQ placement | measured before on this board | not again |
| Wi-Fi uploads past the CPU | the CPU still forwards them: with all three on, 63 downloads were bound and 0 uploads. The code named in the review refuses to run together with the WED. The EX530v does it with both, see below | DP5.3, the largest gain left for Wi-Fi |
| 512 flows in SRAM | off on purpose, the access port failed on a modem | not now |

`scripts/fe-read` reads the values marked "read first" on a running v1.3.0, without a new image.
It writes no register. It does load a kernel module for a moment, which always has some risk.

## Order

1. Measure with `fe-read`, then `954-01` in an image of its own against v1.3.0, same test, same place.
2. Wi-Fi uploads: NPU, ring 6 of QDMA0, PPE, GPON, with GEM port, T-CONT, VLAN and PPPoE. O5 must not suffer.
3. IPv6 in hardware, tried on a modem.
4. Mesh with the NPU on and off.
5. CPU frequency, only if the CPU runs below 1.0 GHz.
6. Quick setup, UPnP, DDNS.

None of the patches counts as an improvement before a comparison on a modem shows one.

## From a second review: NPU receive and mesh

- AlphaWRT switched NPU receive off on the GN630V: 2300 frames a second at most, a mesh link at 25 to
  30 Mbit/s instead of 380 to 510. Their release of that day (0.7.0) had also changed to the open
  firmware (OpenNPU). Whether that firmware is the reason is not stated.
- The GW040-NS runs the vendor's firmware. One modem received 39894 frames in 3 s, 13300 a second, so
  that limit is not there. **Mesh over the NPU was never measured.** Measure it with the NPU on and off
  before the NPU is called safe for mesh nodes.
- [EX530v](https://github.com/laserbirdx/tplink-ex530v-openwrt) (EN7523, MT7916): the NPU sends received frames through TX ring 6 of QDMA0 into the PPE,
  with the WED on for the other direction. About 58 MB/s up at 6 % CPU, by its author, with OpenNPU
  and an Ethernet WAN. GPON needs the GEM port and T-CONT in the entry as well. v1.3.0 already keeps ring 6 free for the NPU.

## Measured on a modem, 2027-01-01

v1.3.0 in software (HW NAT, WED and NPU off), `fe-read` around one speed test over 5 GHz Wi-Fi,
530 MB down and 228 MB up in a window of 45 s.

| Question | Answer |
|---|---|
| Does anything drop? | No. No drop counter of eth0, eth1, the Wi-Fi or the softnet moved. The interrupt bit for an empty PSE pool was not set |
| QDMA1 flow control | 1:1 already (`0x40` to `0x47`). Nothing to restore in the normal setup |
| Congestion control of both QDMAs | dynamic drop is on, set by the chip |
| Forward descriptors | the SRAM bit reads 0 although the driver writes 1, so the chip does not keep it. That part of `ee7da07c` would most likely change nothing |
| CPU | 950 MHz by the PLL, 949 MHz by a timed loop, limit 1000 MHz. At most 5 % to gain |
| Load | 55 % over both cores, 6.4 ticks for each MB |

So `954-01` corrects a wrong setting, but there is no drop it could take away in this test. No image of its
own; it goes into the next one. CPU frequency is off the list for speed. Next: the same test with
the three engines on. Ticks for each MB is the number to compare, and the upload speed.

Same test a little later with the firewall option on. The NPU had already been used since the last boot,
so it was HW NAT only, as designed: 57 downloads bound, 0 uploads, no fault, no drops. PPPoE saw 58 kB of
the 515 MB that came down, so the PPE did forward them. The load stayed: 54 %, 6.7 ticks for each MB.
**HW NAT alone saves nothing for Wi-Fi clients here**; the time goes into handing the frames to the Wi-Fi chip.
One run each. With WED and NPU: not measured yet, needs a restart.

## The tick of the firewall page, and the NPU that starts once

Taking the tick away used to load the Wi-Fi driver again without WED and NPU. The driver starts the NPU
only once after a boot, so a second tick gave HW NAT only. Now WED and NPU stay with the Wi-Fi when the tick
goes, if both bands were heard through the NPU, and only HW NAT stops. `gw040ns-accel disable`
still takes everything out. A missing line of the optical alarms is read again before HW NAT is refused.

MODEL-TESTED: tick, away, tick, away with a stand-in for the status of the NPU. Not tried on a modem.

Open:
- The option changed several times within seconds can end in software although the tick was set last
  (seen on the twin in 2 of 3 runs, "firewall reload failed" in the log). The reason is not known. The test that should
  have caught it had switched the service off before, so it proved nothing for v1.3.0.
- On the twin HW NAT did not come back in time after `disable` with an NPU firmware that does not start.
- After `disable`, a crash of the NPU or a reload of the Wi-Fi driver a restart is still needed. To lift that the driver has to
  reset the NPU for real; EN7523 has a reset line for it, not tried.

### v1.3.0: the tick does not start HW NAT when the NPU firmware is there

Seen on a modem on 2027-01-01. WED and NPU started, the next step waited for a lock that the writer of the
NPU log kept for almost five minutes, and gave up after four: everything goes back to software, and
the NPU is used up for that boot. Without the NPU firmware nothing of this happens. Fixed in the branch and in the live patch;
`tests/test_accel_preflight.sh` fails with the old script. Confirmed on the modem: with the patch the tick started all three.

### All three on, same modem, one run

| Best 3 s | Software | HW NAT, WED, NPU |
|---|---|---|
| Down | 494 Mbit/s, 80 % CPU | 582 Mbit/s, 71 % CPU |
| Up | 219 Mbit/s, 63 % CPU | 281 Mbit/s, 85 % CPU |
| Nothing going on | 8 to 10 % CPU | 24 to 31 % CPU |

9 % of the bytes that came down went through PPPoE in Linux, the rest was forwarded by the PPE. Uploads are not: they
cost as much CPU for each Mbit/s as before. No drops, no fault. The run began within the five minutes in which the NPU log is
written every second, so the CPU numbers of the right column are probably too high. To be repeated after that.

Second run, 7 minutes at most after the first: 600 Mbit/s down at 58 %, 266 up at 83 %, 21 to 29 % with
nothing going on. 3.0 ticks of CPU for each MB against 6.4 in software, 3 % of the bytes that came down went through PPPoE in Linux.
One upload was bound. What keeps the CPU at 21 to 29 % is not known yet.

Found with `top` on the modem: nothing big runs, but 14 to 20 processes start each second. The watcher of HW NAT started 30
for each look, every 2 s, and `loop-guard.sh` about 18 each second. Both now read the files in the shell (0 for the watcher).
Something also asks for `phy0-ap0`, a name that is gone after the Wi-Fi driver was loaded again; usteer is suspected.

Confirmed on the modem (`cpu.sh`, 2027-01-01):
- Before patch: idle CPU 23 %, 42 proc/s.
- After patching `gw040ns-accel` watch + `loop-guard.sh`: idle CPU 19 %, 18 proc/s.
- After restarting `usteer`: idle CPU 17 %, 11 proc/s.
`gw040ns-accel` now restarts `usteer` (when running) right after reloading `mt7915e` and `wifi up`.

## DP5.3: Wi-Fi upload offload (`en7523_wifi_up`, off by default)

Verified against stock GW040-NS firmware (`npu_rv32.bin`, `hostadpt.ko`, `mt7916_ap.ko`, `hw_nat.ko`):
- NPU firmware V1 submits BA-reordered RX frames (using the real BA sessions already registered by `en7523_npu_rx_ba`,
  so `IS_TEST_NOBA` is not needed) to QDMA0 TX ring 6 with `msg1 = 0x7f4087ff` (`FPORT = 4 = PPE1`) when `FORCE_TO_CPU = 0`.
- Unbound frames return from PPE1 to the NPU host RX ring with FOE hash in `desc->info[14:0]` (`0x7fff` invalid) and
  PPE CPU reason in `desc->info[19:15]` (`0x0d` UNHIT, `0x0e` HIT_UNBIND, `0x0f` RATE_REACHED).
- Because ring 6 targets `PPE1`, `FORCE_TO_CPU` is kept at `1` by default, cleared only after PPE is confirmed running,
  and restored to `1` (with a 1–2 ms drain) before any synchronous PPE stop/wipe/fault/O5-loss flush.
- Controlled by a separate switch: `airoha_eth.en7523_wifi_up` (default `0`) / `gw040ns-accel set wifi_up on|off`
  (requires NPU running, not enabled automatically by the firewall checkbox). Reuses `950-40` + `953-08` GPON
  GEM/T-CONT/802.1p/VLAN/PPPoE preparation and O5/OMCI bind revalidation unchanged.
- Status: `VERIFIED-STOCK-RE` / `SOURCE-VERIFIED` / `MODEL-TESTED` (ASan PPE gate + preflight). Not verified on hardware yet.

## DP5.4: Reduce full-table wipes, add BUSY grace wait, and isolate Wi-Fi on PPE fault (`954-04`)

Seen on a modem on 2027-01-01 after ~52 min uptime with HW NAT + WED + NPU running (`VERIFIED-SILICON`):
- `quiesce_events = 1544`, `flush_runs = 1243`, `table_switches = 1243`, `flushed_entries = 13243`
  (~24 full engine stops/table wipes per minute, aligned to exact 1.040 s multiples from `nf_flowtable` GC
  `FLOW_CLS_DESTROY`; `wdma_dropped = 116`, `unbind_dropped = 38`, `gpon_revalidate_update = 0`).
- Across all 1243 wipes and 13243 bound entries: `wipe_retry = 0`, `late_writeback = 0`, `retired_writeback = 0`,
  `retired_dirty_entries = 0`, `orphan_bind = 0` (2846 `audit_runs`).
- `flush_verify_fail = 7` with `engine_busy_timeout = 20` (`2 + 6*3`): on the initial failure, `wait_idle()` at flush
  start succeeded, and `PPE_GLO_CFG.BUSY` (`0x8002070e`, bit 31) wedged permanently after `port_close()` (which
  previously overwrote `REG_PPE_TB_BASE(0)` immediately after clearing `EN`, before waiting for `BUSY == 0`).
- On rollback, `gw040ns-accel` reloaded `mt7915e` without WED/NPU, dropping Wi-Fi even though WED and NPU were healthy.

Implemented in `954-04-airoha-ppe-en7523-reduce-wipes-and-busy-grace.patch` and `gw040ns-accel`:
1. **Per-cause quiesce counters** in `/sys/kernel/debug/ppe/en7523_accel`: `quiesce_destroy`, `quiesce_block`,
   `quiesce_wdma`, `quiesce_xpon`, `quiesce_netdev`, `quiesce_revalidate`, `quiesce_sram_err`, `quiesce_orphan`,
   plus `destroy_inplace_ok`, `destroy_inplace_bounce`, `destroy_inplace_overflow`, `busy_recovered`, `busy_wait_max_ms`.
2. **Verified in-place single-flow teardown** (`en7523_destroy_wipe=0` default): for single L4 DRAM `FLOW_CLS_DESTROY`,
   zero `hwe->ib1` first (`wmb()`) then zero the 64 B DRAM entry, hold the slot out of reuse for 25 ms, and verify in
   `en7523_inv_work`. If hardware resurrects the slot (`PPE-BIND-01`) or >64 bound destroys burst in one settle window,
   immediately fall back to a full engine stop and table wipe. `airoha_ppe_flow_block_released()` coalesces into one
   `QUIESCE_BLOCK`; WDMA drops, xPON service changes, and PPP/VLAN netdev events continue to quiesce immediately.
3. **Safe `port_close()` + Bounded BUSY grace wait (5 s)**: in `airoha_ppe_en7523_port_close()`, wait for `BUSY == 0`
   after clearing `EN` before restoring `REG_PPE_TB_BASE(0)`. If `PPE_GLO_CFG.BUSY` stays `1` past the initial 20 ms
   poll, keep the PPE stopped on the CPU path and recheck every 50 ms up to 5000 ms before latching `EN7523_FAULT_BUSY`.
   Never open the SRAM port (`EN=1`), write `TB_BASE`, or restart the engine while `BUSY == 1`; if `BUSY` clears within
   5 s, re-settle and re-verify clean first.
4. **Wi-Fi isolation on PPE fault**: on a PPE-only rollback in `gw040ns-accel watch`, stop HW NAT and drop `en7523_wed`
   to `1`, while keeping `mt7915e` + WED + NPU running whenever `knobs_off` succeeded (`en7523_wifi_up=0`) and NPU is
   proven healthy (`running=1`, `dead=0`, both bands receiving, `force_to_cpu!=0`).
- Status: `VERIFIED-SILICON` for `954-04` (2027-01-02 live modem: `destroy_inplace_ok 155`, `destroy_inplace_bounce 0`,
  `destroy_inplace_overflow 0`, `quiesce_destroy 0`, `quiesce_block 3`, `table_switches 4`, `flush_verify_fail 0`,
  `engine_busy_timeout 0`, `late_writeback 0`, `orphan_bind 0`, `fault 0`, `OMCI state: 5`).
- Live modem test of `wifi_up` (`954-03`): NPU accepted `FORCE_TO_CPU=0` (`wifi_up_force_cpu 0`, `mbox_ok 36`,
  `mbox_refused 0`, `band1_rx_packets 572738`, `drops 0`), speedtest upload reached 364 Mbps, but `bound_wifi_upstream`
  remained `0` (`wifi_up_prepared 7`, `ingress_reject 2091`).
- Root cause (`SOURCE-VERIFIED`): with WED enabled, `mt7915_net_fill_forward_path()` emits `DEV_PATH_MTK_WDMA`,
  which `net/netfilter/nf_flow_table_path.c` maps to `default: info->indev = NULL`, leaving the reverse tuple's
  `ingress_ifindex` pointing at the bridge master `br-lan` (`ieee80211_ptr == NULL`).
- Fix (`954-05`): accept bridge master with Wi-Fi lower device as `AIROHA_FLOW_FROM_WIFI` when `en7523_wifi_up=1`
  (binding in `ingress_match()` still requires `skb->dev->ieee80211_ptr` from `mt7915_npu_check_ppe()`), and add
  read-only counters (`wifi_up_from_br`, `wifi_up_match`, `wifi_up_commit_err`, `ingress_reject_br`, plus
  `bandX_foe_valid`, `bandX_crsn_hit`, `bandX_info_last`, `bandX_info_sample` in `airoha_npu/status`).

## DP5.2: Fix GPON upstream `IB2_NBQ` (`954-06`)

Live GW040-NS testing of `v1.3.1-dp5.1` (`57f28a2`, first build where Wi-Fi upload flows actually bound in PPE1)
exposed a latent GPON upstream bug present since `950-40` (`VERIFIED-SILICON` + `VERIFIED-STOCK-RE`):
- `954-05` worked as intended: `wifi_up_prepared 1307`, `wifi_up_from_br 1289`, `wifi_up_match 52`, `wifi_up_commit_err 0`,
  `ingress_reject 0`, `band1_foe_valid 54100`, `band1_crsn_hit 54100`.
- However, every bound GPON upstream entry in `/sys/kernel/debug/ppe/bind` (both LAN and Wi-Fi) carried
  `ib2=0003e240` (`pse_port=2 GDM2`, `pse_qos=1`, **`nbq=0`**) while Internet VLAN 226 uses **T-CONT 1** (`data=007f0800`).
- `ethtool -S eth1` proved zero PPE1-forwarded packets exited GDM2:
  `hw_tx_ok_pkts (237,082) == xpon_tx_qdma_enq (236,682) + xpon_tx_oam (400)`.
- Stock binary verification (`xpon.ko::gwan_prepare_tx_message` and `hw_nat.ko::PpeSetPortInfo` for EN7523 HIR 10/12)
  confirmed EN7523 requires writing `tcont` into **both** `AIROHA_FOE_CHANNEL` and **`AIROHA_FOE_IB2_NBQ`** (`ib2[4:0]`)
  for IPv4 and IPv6 GPON egress (matching CPU TX `QDMA_ETH_TXMSG_NBOQ_MASK = xpon->tcont`).
- Because GDM2 has 32 PSE output queues (`OQ N = T-CONT N`) and T-CONT 0 has no OLT upstream grant, packets forwarded
  by PPE1 with `NBQ=0` sat trapped in PSE GDM2 OQ 0 (shared 1280-page pool, `REG_PSE_SHARE_USED_THD=0x01e001f4`),
  causing upload to drop to 23.6 Mbps, download loaded ping to spike to 310 ms, and `xpon_tx_ring_high_watermark=358` /
  `xpon_tx_bql_stop=734` to persist even after `gw040ns-accel set wifi_up off` until reboot.
- Fix (`954-06`): set `FIELD_PREP(AIROHA_FOE_IB2_NBQ, xi.tcont)` in `airoha_ppe_foe_entry_prepare()` and revalidate /
  update `AIROHA_FOE_IB2_NBQ` in `airoha_ppe_en7523_validate_bind()`.
- Live GW040-NS verification (`v1.3.1-dp5.2`, `f4237ee5`, `VERIFIED-SILICON`):
  - All bound GPON upstream entries carry `ib2=0003e241` / `2003e241` (`nbq=1` = T-CONT 1).
  - PSE GDM2 OQ 0 starvation cleared: upload recovered from 23.6 Mbps to 285 Mbps, download loaded ping dropped from
    310 ms to 23 ms, `fault 0`, `destroy_inplace_ok 45`, `destroy_inplace_bounce 0`, `table_switches 4`.
  - However, `hw_tx_ok_pkts (266,768) == xpon_tx_qdma_enq (266,370) + xpon_tx_oam (399)` proved **zero** upstream
    packets (neither LAN nor Wi-Fi) were forwarded by PPE1, and `band1_foe_valid 264,627 == band1_crsn_hit 264,627`
    with `band1_info_last 0x0006eb67` (`sw_idx=0x2d67`, `CRSN=0x0d` `FOE_UNHIT`) while every client's flows collapsed
    into a single 2-slot bucket (`192.168.1.111 -> 00c1a/b`, `192.168.1.244 -> 0103e/f`, `192.168.1.201 -> 02d66/7`).

### FE_LAN_MAC mismatch (`954-07`, `VERIFIED-SILICON` + `VERIFIED-STOCK-RE`)

Root cause proved mathematically against live silicon telemetry and stock `hw_nat.ko::FoeHashFun` +
`fe_core.ko::setup_mac_reg`:
- On GW040-NS, `02_network` sets `br-lan` (`lan1..lan4`) to the board factory MAC (`ethaddr=`) and `99_gw040ns_defaults`
  sets `eth1` to the same factory MAC, while `eth0` (DSA conduit, GDM1) kept a random MAC from `eth_hw_addr_random()`.
- `airoha_eth.c` programmed `REG_FE_LAN_MAC_H/LMIN/LMAX` (`FE+0x40..0x48`) with `eth0`'s random MAC, whereas stock
  `fe_core.ko::setup_mac_reg()` writes the factory MAC into both `FE_LAN_MAC` (`0x40..0x48`) and `FE_WAN_MAC`
  (`0x30..0x38`).
- Every upstream LAN and Wi-Fi packet arrives at PPE1 with `DMAC == br-lan != FE_LAN_MAC`. PPE1 therefore classified
  100% of upstream packets as **L2 Bridge (`L2B`)** instead of routed IPv4/IPv6 5T: computing `FoeHashFun(L2B, mode=3)`
  on the live Wi-Fi client MAC + `br-lan` MAC yields `dram_idx=0x2b66` (`sw_idx=0x2d66`) — an exact 1-in-8192 match
  with live `/sys/kernel/debug/ppe/bind` (`02d66/02d67`) and `band1_info_last=0x0006eb67`. Because PPE1 searched the
  L2B bucket with an L2B key while Linux bound IPv4 5T entries there, every upstream packet missed (`CRSN=0x0d`).
- Fix (`954-07` + `99_gw040ns_defaults`):
  1. Set `IFF_LIVE_ADDR_CHANGE` on `airoha_eth` netdevs so `eth0` MAC can be updated while the DSA conduit is up.
  2. Sync `REG_FE_LAN_MAC_H/LMIN/LMAX` to cover the L3 ingress interface MAC (`br-lan` for bridged LAN/Wi-Fi ports)
     whenever a routed upstream flow is installed on EN7523, and expose `fe_lan_mac`, `fe_wan_mac`, and `lan_mac_sync`
     in `/sys/kernel/debug/ppe/en7523_accel`.
  3. Set `eth0` (`lan_conduit_dev`) to `$base_mac` in `99_gw040ns_defaults` so `eth0`, `lan1..lan4`, `br-lan`, and
     `eth1` share the factory MAC from boot.
- Status: `VERIFIED-SILICON` on `v1.3.1-dp5.3` (`a49c92cc`):
  - `fe_lan_mac` and `fe_wan_mac` match the gateway factory MAC from boot (`lan_mac_sync 0`, `fault 0`, `table_switches 4`).
  - **LAN upstream HW offload confirmed on silicon:** 15/15 sampled LAN upstream and downstream entries match exact
    stock `hw_nat.ko::nextCRC32_D16` / `FoeHashFun(mode=3, hir=12)` (`xor = 0x0000`). Before/after speedtest delta
    showed `hw_tx_ok_pkts +68,797` vs `xpon_tx_qdma_enq +67,066` (**`+1,731` HW-forwarded packets**).
  - **Wi-Fi 5 GHz upload (`en7523_wifi_up=1`) remains broken** (`457/24 Mbps`, restoring immediately to `545/340 Mbps`
    when `gw040ns-accel set wifi_up off`). Two separate 5 GHz stations hash to `L2B(smac, br-lan, 0, 0)` XOR a
    constant DRAM bucket delta `0x0294` (`lin(0x0000015c) == lin(0x00fc0800) == lin(0x00180040) == 0x0294`), while
    two background flows from station A in the same boot matched exact `5T` (`xor = 0x0000`), and earlier `dp5.1`/`dp5.2`
    snapshots showed `L2B(0, 0)` (`xor = 0x0000`).

### Read-only Wi-Fi upload & FE/PPE diagnostics (`954-08`, `SOURCE-VERIFIED` / `MODEL-TESTED`)

Stock `hw_nat.ko::init_module()` also programs `0x1fb50e04` (`0x06baf7c0` vs our `0x0001b300`), `0x1fb50e50` (`BIT(24)`),
and `0x1fb50e88` (`0x0010077f`, `bit 1 = foeHashL2bSmacEn`), and OpenWrt does not ship `devmem` on the image. Rather
than writing speculative register values, `954-08` adds strictly read-only telemetry to `/sys/kernel/debug/ppe/en7523_accel`:
1. `ppe_diag_regs`, `fe_diag_regs`, and `fe_npu_regs` (`0x0e04`, `0x0e44`, `0x0e50`, `0x0e88`, `0x0024`, `0x0070`,
   `0x0190`, `0x0408`, `0x1408`, `0x0fe0..0x0fe8`, QDMA0 global config and TX ring 6 base/cpu/dma indices).
2. Four bounded snapshots (`wifi_diag_unb_other`, `wifi_diag_inv`, `wifi_diag_unb_5t`, `wifi_diag_last`) capturing the
   pre-overwrite hardware FOE words (`w[0..5]`, `w12[0..2]`) and up to 18 bytes of the incoming L2 header when Wi-Fi
   RX hits `airoha_ppe_foe_insert_entry()`.

No register writes or default-path changes; `en7523_wifi_up` remains off by default.

#### Live GW040-NS Verification (`v1.3.1-dp5.4-gw040ns`, `VERIFIED-SILICON`)

Testing `v1.3.1-dp5.4-gw040ns` (`b01c6c69493fa4e2555f96d21a2e6e5887eec7fd2189910f963ad05ceb3f3c03`) confirmed end-to-end
Wi-Fi 5 GHz upload hardware offload (`MT7916 -> NPU -> QDMA0 TX ring 6 -> PPE1 -> GDM2/GPON`):
- **Run 1 (`wifi_up on`, `force_to_cpu=0`, `fw_0xfc0=0x01000000`):**
  - Speedtest: **`473 down / 362 up Mbps`** (vs `457 / 24 Mbps` on `dp5.3`).
  - `16/16` sampled upstream `IPv4 5T` entries (including slot-1 `01171` and Wi-Fi station flows) matched exact stock
    `hw_nat.ko::nextCRC32_D16` / `FoeHashFun(mode=3, hir=12)` (`xor = 0x0000`).
  - `bound 163`, `bound_gpon_upstream 57`, `bound_gpon_downstream 106`, `bound_wifi_upstream 29`, `wifi_up_commit_err 0`,
    `wifi_up_reject 0`, `fault 0`.
  - `wifi_diag_unb_5t` confirmed a clean L2 header entering `PPE1` (zero 2-byte shift); `wifi_diag_unb_other` captured
    `ty=4` (`IPv6 3T` link-local), with no `ty=2` (`L2B`).
  - Live EN7523 registers read from silicon for the first time:
    - `ppe_diag_regs`: `flow=0x0001b300`, `seed=0x12345678`, `hash=0x00003001`, `cfg2=0x00010f03`
      (`bit 1 = foeHashL2bSmacEn = 1` from reset).
    - `fe_diag_regs`: `wan_port=0x00011002`, `pce=0x00000006`, `fc_wifi=0x00000040`, `cdm1_fwd=0x14000000`,
      `cdm2_fwd=0xf4000000`.
    - `fe_npu_regs`: `fe8=0x9b190110` (matches `npu_rv32.bin`'s `(val & 0xc0e200ff) | 0x1b190100`),
      `q0_glb=0x76380065`, `q0_r6_base=0x83268000`, `q0_r6_cpu == q0_r6_dma` wrapping cleanly mod 1024.
- **Run 2 (isolated before/after Wi-Fi 5 GHz speedtest delta, `327 down / 308 up Mbps`):**
  - `hw_tx_ok_pkts`: `204,864 -> 415,830` (**`+210,966`**)
  - `xpon_tx_qdma_enq`: `17,055 -> 20,068` (**`+3,013`**, `1.43%` via CPU)
  - `xpon_tx_oam`: `399 -> 399` (`+0`)
  - **HW bypass (`PPE1 -> GDM2/GPON`):** **`+207,953` packets (`98.57%`)**
  - `eth1.226 TX`: `+3,015` pkts (`+953 KB`); `phy3-ap0 RX`: `+3,504` pkts (`+1.13 MB`)
  - `bound`: `1 -> 200` (`upstream 0 -> 68`, `downstream 1 -> 132`, `bound_wifi_upstream 0 -> 42`),
    `wifi_up_prepared +201`, `wifi_up_from_br +198`, `wifi_up_match +150`, `wifi_up_commit_err 0`, `wifi_up_reject 0`
  - `q0_r6_cpu == q0_r6_dma`: `0x2fa -> 0x030` (`+310` mod 1024)
  - Stability under load: `table_switches 23 -> 23` (`+0`), `quiesce_events 19 -> 19` (`+0`), `quiesce_block 17`,
    `quiesce_wdma 2`, `quiesce_destroy 0`, `destroy_inplace_ok 287 -> 351` (`+64`, `bounce 0`, `overflow 0`),
    `fault 0`, `busy_recovered 0`, `busy_wait_max_ms 0`.
  - `wifi_diag_unb_other` (`n=114 -> 293`): last sample `ty=1` (`PPE_PKT_TYPE_IPV4_ROUTE`, `len=58`,
    `w[3]=0xa5a5a501`, matching `hw_nat.ko`'s `0x5a5a5a00 | proto` class), zero `ty=2` (`L2B`) seen.
- **Pre-test `table_switches = 23` root cause (`SOURCE-VERIFIED` + `VERIFIED-SILICON`):**
  - `dmesg` matched all 23 wipes; 20/23 were `(0 bound)` or `(1-5 bound)` in `200-400 ms` pairs/clusters.
  - `gw040ns-accel` calls `/etc/init.d/firewall reload` after changing `downstream|wifi|wifi_up|ipv6|wdma`, triggering
    `airoha_ppe_flow_block_released()` (`allow_inplace = false`, `quiesce_block = 17`), while `en7523_wifi_up_set(0)`
    already calls `airoha_ppe_en7523_sync_flush()`, producing double-wipes (e.g. `164 bound` followed 411 ms later by
    `0 bound`). Normal traffic produced `quiesce_destroy = 0` and zero wipes.
- **Open before enabling by default:**
  1. It is not yet explained why `dp5.3` hit `L2B ^ 0x0294` (`24 Mbps`) while `dp5.4` (read-only `954-08`) passed 2/2
     runs cleanly (`473/362` and `327/308 Mbps`, `98.57%` bypass). Keep `en7523_wifi_up` off by default until sustained
     soak testing and repeated `off -> on` toggles confirm zero `ty=2` (`L2B`) recurrence.
  2. Avoid the redundant double-wipe on `gw040ns-accel set wifi_up off` / `flow_block_released()` when `0` entries are
     bound.

### Dedup Wi-Fi parameter wipes & latched `unb_l2b` diagnostic (`954-09`, `SOURCE-VERIFIED` / `MODEL-TESTED`)

Follow-up to `v1.3.1-dp5.4` live findings (`v1.3.1-dp5.5-gw040ns`):
1. **Idempotent parameter setters (`954-09`):** `en7523_wifi_up_set()` and `en7523_wifi_cpu_set()` skip `sync_flush()`
   when the requested value matches the current state (and `FORCE_TO_CPU` is already asserted for `wifi_up=0`).
2. **Eliminate `wifi_up off` double-wipe (`954-09` + `gw040ns-accel`):**
   - On `en7523_wifi_up` `1 -> 0`, after restoring `FORCE_TO_CPU=1`, `airoha_ppe_en7523_drop_ingress(AIROHA_FLOW_FROM_WIFI)`
     unlinks Wi-Fi flows from `ppe->flows` before `sync_flush()`.
   - `gw040ns-accel do_set()` checks actual parameter state (`was`) before reloading `fw4`, skips reload when unchanged,
     and skips the duplicate `fw4 reload` after `wifi off` / `wifi_up off` (direct sysfs writes still flush in-kernel).
3. **Latched `wifi_diag_unb_l2b` slot (`954-09`):** dedicated slot 4 (`en7523_wifi_diag[5]`) captures and freezes the
   first `UNBIND` `PPE_PKT_TYPE_BRIDGE` (`ty=2`) entry (incrementing `n=` on repeat hits) so subsequent `ty=1` or `ty=4`
   packets in `wifi_diag_unb_other` can never overwrite it if `L2B ^ 0x0294` ever recurs.

`en7523_wifi_up` remains off by default; all `BUSY` and fail-closed guards are unchanged.
Verified offline (`test_ppe_gate_source.sh` ASan/UBSan + 600 fuzz + negative controls `rc3`/`test2`,
`test_patch_series.sh` 116/116 with `--fuzz=0` round-trip on 47 patches / 21 files, `driver.inc` byte-identical to
the built kernel tree, `unb_l2b` latch unit test, `gw040ns-accel` reload-dedup test, NPU/WED/GPON/shell/secret/MD/DT
checks) and QEMU HIL 6/6 (`validate`, `ipv6`, `down`, `gpon`, `wifi`, `waccel` all `rc=0`).
Note: in `test_accel_preflight.sh`, 4 `gw040ns-wifi-check` mock assertions read the host Linux `dmesg` (1 unrelated host
kernel error line), returning `RESULT: FAIL` in that host environment.

#### Live GW040-NS Verification (`v1.3.1-dp5.5-gw040ns`, `VERIFIED-SILICON`)

1. **Double-wipe & idempotency verified on silicon:**
   - Before `set wifi_up off`: `table_switches 5`, `quiesce_events 4`, `quiesce_block 4`.
   - After `set wifi_up off` (`1 -> 0`) + second `set wifi_up off` (`0 -> 0`): `table_switches 6` (**`+1` wipe only**:
     `wiped table (1 bound)`), `quiesce_events 4 -> 4` (**`+0`**), `quiesce_block 4 -> 4` (**`+0`**).
2. **Wi-Fi 5 GHz upload HW offload (`540 down / 333 up Mbps`):**
   - `hw_tx_ok_pkts`: `233,332 -> 421,735` (**`+188,403`**, `+198.30 MiB`)
   - `xpon_tx_qdma_enq`: `229,219 -> 232,230` (**`+3,011`**, `1.60%` via CPU)
   - `xpon_tx_oam`: `399 -> 399` (`+0`)
   - **HW bypass (`PPE1 -> GDM2/GPON`):** **`+185,392` packets (`98.40%`)**
   - `bound`: `7 -> 185` (`upstream 3 -> 56`, `downstream 4 -> 129`, `bound_wifi_upstream 0 -> 30`),
     `wifi_up_match 1 -> 89`, `wifi_up_commit_err 0`, `wifi_up_reject 0`, `fault 0`.
   - Stability under load: `table_switches 8 -> 8` (`+0`), `quiesce_events 6 -> 6` (`+0`).
3. **`wifi_diag_unb_l2b` latch verified + real type-mismatch bug found:**
   - `wifi_diag_unb_l2b` froze the first `ty=2` (`L2B`) hit on `phy2-ap1` (`sw=0x2790`, `n=3 -> 6 -> 18`) without being
     overwritten by `wifi_diag_unb_other` (`ty=1`, `sw=0x3ac6`, `n=11`) or `wifi_diag_unb_5t` (`ty=0`, `sw=0x3c6e`, `n=89`).
   - `sw=0x2790` matched `hw_nat.ko::FoeHashFun(L2B)` with `dram_xor = 0x0000` (destination MAC belongs to a secondary
     router on `br-lan`, not `FE_LAN_MAC`).
   - Before the speedtest, `wifi_diag_unb_5t n=1` captured that exact `ty=2` (`sw=0x2790`) slot being committed for a
     pending `IPv4 5T` flow (`e != NULL`): `airoha_ppe_foe_insert_entry()` does not check that the hardware `UNBIND`
     slot's packet type matches `e->data`'s packet type, allowing a `5T` flow to be written into a dead `L2B` bucket.
   - Follow-up candidate (`dp5.6`): add a `hw_type == sw_type` guard in `airoha_ppe_foe_insert_entry()` on EN7523.
4. **22-minute soak test (`uptime 22 min`, `load 0.19, 0.25, 0.25`):**
   - `hw_tx_ok_pkts`: `421,735 -> 1,230,656` (`+808,921`, `+587.47 MiB`); `xpon_tx_qdma_enq`: `232,230 -> 278,482`
     (`+46,252`, `5.72%` via CPU); `xpon_tx_oam`: `399 -> 400`.
   - **HW bypass (`PPE1 -> GDM2/GPON`):** **`+762,668` packets (`94.28%`)** during 18 minutes of normal use (`951,774`
     total since boot).
   - **Zero wipes for 18 straight minutes** (`table_switches 8 -> 8`, last wipe at `232.9 s`); `quiesce_events 6 -> 6`,
     `quiesce_destroy 0`, `destroy_inplace_ok 2,272` (`bounce 0`, `overflow 0`), `destroy_not_bound 842`, `fault 0`,
     `busy_recovered 0`, `busy_wait_max_ms 0`, `wifi_up_commit_err 0`, `wifi_up_reject 0`, `omcictl state: 5`,
     `agent-operational: 1`, `bosa-alarms: 0`.
   - Confirmed smoking-gun dead-bucket thrash: `wifi_diag_unb_5t n=947 sw=0x2791 st=1 ty=2 rw=1 dev=phy2-ap1` showed
     `w12` containing the rewritten PPPoE BRAS MAC and gateway MAC from a prior `IPv4 5T` commit inside `L2B` slot
     `0x2791`, recurring `n=18 -> 324` (`+306` hits in 18 minutes). Zero `L2B ^ 0x0294` recurrence on `phy3-ap0`.

### Refuse commit on `STATE_UNBIND` packet-type mismatch (`954-10`, `SOURCE-VERIFIED` / `MODEL-TESTED`)

- In `airoha_ppe_foe_insert_entry()` on EN7523, when `state == AIROHA_FOE_STATE_UNBIND` and
  `FIELD_GET(AIROHA_FOE_IB1_BIND_PACKET_TYPE, hwe->ib1) != FIELD_GET(AIROHA_FOE_IB1_BIND_PACKET_TYPE, e->data.ib1)`,
  skip the commit, keep `e` in `pending_flows`, and increment `type_mismatch` in `/sys/kernel/debug/ppe/en7523_accel`.
- `en7523_wifi_up` remains off by default; all `BUSY` and fail-closed guards remain unchanged.
- Verified offline (`test_ppe_gate_source.sh` ASan/UBSan + 600 fuzz + negative controls `rc3`/`test2`,
  `test_patch_series.sh` 117/117 with `--fuzz=0` round-trip on 48 patches / 21 files, `driver.inc` byte-identical to
  the built kernel tree, `test_secret_scan.sh`, `test_markdown_links.py`) and QEMU HIL 6/6 (`ipv6`, `validate`,
  `down`, `gpon`, `wifi`, `waccel` all `rc=0`).

#### Live GW040-NS Verification (`v1.3.1-dp5.6-gw040ns`, `VERIFIED-SILICON`)

At >52 min uptime (`3,167 s`, `wifi_up on`, `force_to_cpu = 0`):
- **`type_mismatch = 25`:** `954-10` actively caught and refused 25 attempts to commit an `IPv4 5T` flow into a
  mismatched `STATE_UNBIND` slot (`L2B`).
- **`wifi_diag_unb_5t` (`n=863`) clean:** `sw=0x2ec8`, `st=1`, `ty=0`, `rw=1`, `dev=phy3-ap0`,
  `w12=00000000,00000000,00000000`.
- **`wifi_diag_unb_l2b` (`n=191`) clean:** `sw=0x2c00`, `st=1`, `ty=2`, `rw=1`, `dev=phy3-ap0`, `len=86` (IPv6 `86dd`
  L2 bridge traffic between two local clients, not `FE_LAN_MAC`), `w12=00000000,00000000,00000000`.
- **`wifi_diag_unb_other` (`n=297`):** `sw=0x1e78`, `st=1`, `ty=4` (IPv6 link-local `fe80::...`).
- **Stability & health:** `running 1`, `fault 0`, `fault_reason none`, `busy_recovered 0`, `busy_wait_max_ms 0`,
  `destroy_inplace_ok 1,737` (`bounce 0`, `overflow 0`), `destroy_not_bound 633`, `quiesce_destroy 0`,
  `quiesce_block 2`, `quiesce_wdma 10`, `table_switches 8` (the last five wipes at `3,116–3,167 s` were driven by
  `quiesce_wdma` station events, not destroys or firewall reloads), `wifi_up_commit_err 0`, `wifi_up_reject 0`,
  `omcictl state: 5`, `agent-operational: 1`, `bosa-alarms: 0`.
- **Cumulative upstream bypass since boot:** `hw_tx_ok_pkts 1,120,377` (`638,661,321 B`),
  `xpon_tx_qdma_enq 492,118`, `xpon_tx_oam 402` → **`627,857` packets (`56.04%`)** bypassed CPU (cumulative figure
  includes earlier intervals before `wifi_up` was turned on).
- Note: `xpon_tx_bql_stop 4,769` and `xpon_tx_ring_high_watermark 352` are cumulative since boot; an isolated speedtest
  delta can verify peak queue pressure if desired.
