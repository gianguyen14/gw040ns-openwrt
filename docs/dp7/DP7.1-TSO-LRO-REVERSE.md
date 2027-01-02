# DP7.1 — TSO v2 & HW LRO Reverse Engineering + Full Pipeline Matrix

Sources: stock `tso2.ko` (`tso_v2.c`), `lro_lan.ko` & `lro_wan.ko` (`lro.c`), `airoha-linux` (`264e0299709f3431d48834232251c53ff9148088`), `Documentation/networking/device_drivers/ethernet/airoha/tso.rst`, and `dp7-research` `930-45` patch.

---

## 1. TSO v2 (`tso2.ko` + `airoha_tso.c`)

### Register Map (`0x1fb50000` FE resource, `STOCK-VERIFIED` + `SOURCE-VERIFIED`)

| Address | Role in `tso2.ko` | Callers |
|---|---|---|
| `0x1fb50800` | PDMA TX ring 0 control/base | `cleanup_module` |
| `0x1fb50804` | PDMA TX ring 0 count/idx | `pdma_isr` |
| `0x1fb50814` | PDMA TX ring 1 count/idx | `pdma_isr` |
| `0x1fb50a04` | PDMA `GLO_CFG` | `pdma_isr` |
| `0x1fb50a20` | PDMA `INT_STATUS` | `pdma_isr`, `tso_tdma_dma_config`, `tso_transmit_packet` |
| `0x1fb50a28` | PDMA `INT_MASK` | `pdma_isr` |

Note: `FE_INT_TSO_MASK = GENMASK(15, 12)` in `airoha_regs.h:58`.

### Descriptor, Checksum, and Segmentation Rules (`SOURCE-VERIFIED`)

- **Datapath split on EN7523:**
  - **Nonlinear / SG / GSO TCP packets** → **2 PDMA TX rings** (TSO v2).
  - **Linear packets & OMCI/OAM optical control frames** → remain on **QDMA**!
  - Setting only the QDMA TSO bit (`BIT(10)` v1 / `BIT(28)` EN7528) does **NOT** implement v2 on EN7523.
- **MSS encoding:** passed in `tcp_hdr(skb)->check = htons(skb_shinfo(skb)->gso_size)` (`airoha_tso.c:180`).
- **Parser restrictions (`airoha_tso_valid()`):**
  - Accepts **plain TCP over IPv4 (`ihl == 5`, non-fragmented) or IPv6 (`nexthdr == IPPROTO_TCP`)**, max `65535` B (`U16_MAX`).
  - **Rejected to SW segmentation:** IP options, IPv6 extension headers, **encapsulated tunnels (WireGuard/GRE/VXLAN/IPsec)**, `skb_has_frag_list`.
  - **VLAN:** inherited via `NETIF_F_HW_VLAN_CTAG_TX` / netdev features.
  - **PPPoE:** software-encapsulated `pppoe-wan` carries an 8-byte PPPoE header before IP; `airoha_tso.c` checks `skb_network_offset` / `skb_transport_offset`, so **PPPoE TX must be silicon-validated** before assuming HW TSO v2 works over `pppoe-wan`.
- **Completion ordering:** recycle strictly after **both** `AIROHA_TSO_RING_DMA(id)` has advanced past `tail` **and** `QDMA_DESC_DONE_MASK` is set, followed by `dma_rmb()`.
- **Stock `tso2.ko` TX message fields:** `tso`, `uco` (UDP csum), `tco` (TCP csum), `hwf`, `fport`, `resv`. Includes `tsoRuleList_v4`/`v6` local-out shortcut rules (`/proc/tso_lan/rule`).

### CRITICAL Reset Isolation Bug (`tso.rst`)
- EN7523 TSO v2 **MUST** bind `resets = <&scu EN7523_TDMA_RST>; reset-names = "tdma";`.
- The legacy `"pdma"` reset line on EN7523 actually resets **QDMA0/LAN** — asserting it during link down/up destroys live LAN queues!

---

## 2. HW LRO (`lro_lan.ko`, `lro_wan.ko`, `airoha-linux` `d13713037`/`c6c14098d`/`6550e839b`/`9f9af74f8`)

### Register Map (`STOCK-VERIFIED` + `SOURCE-VERIFIED`)

| Engine | Register | Offset | Fields |
|---|---|---|---|
| **CDM1 (LAN)** | `REG_CDM_LRO_EN(1)` | `0x1fb50480` | EN7523: `bits 27:24` enable per LRO queue, `bits 15:0` RX `qid` map (4×4-bit) |
| **CDM1 (LAN)** | `REG_CDM_LRO_LIMIT(1)` | `0x1fb50484` | `CDM_LRO_AGG_SIZE_MASK` + `CDM_LRO_AGG_NUM_MASK` |
| **CDM1 (LAN)** | `REG_CDM_LRO_AGE_TIME(1)` | `0x1fb50488` | `CDM_LRO_AGE_TIME_MASK` + `CDM_LRO_AGG_TIME_MASK` |
| **CDM2 (WAN/GPON)** | `REG_CDM_LRO_EN(2)` | `0x1fb51480` | Same layout for CDM2 |
| **CDM2 (WAN/GPON)** | `REG_CDM_LRO_LIMIT(2)` | `0x1fb51484` | Same layout |
| **CDM2 (WAN/GPON)** | `REG_CDM_LRO_AGE_TIME(2)` | `0x1fb51488` | Same layout |

### Ring Ownership & Domain Compatibility

- **QDMA RX rings `11–14`** (4 rings, routed to **second IRQ bank** per commit `9f9af74f8`).
- **RX ring `0`:** normal CPU data. **RX ring `15`:** OMCI (never touch!).
- **LAN (`CDM1`, `eth0`):** lowest risk; helps TCP termination (iperf3, Samba, HTTPS/uHTTPd, OpenVPN TCP). Already supported in `airoha-linux` as `NETIF_F_GRO_HW` for IPv4 + IPv6 TCP.
- **GPON WAN (`CDM2`, `eth1`):** **HIGH RISK if enabled blindly** because OMCI shares QDMA1; must verify `OAM/OMCI` ring 15 isolation and `IFC` rule separation (note stock `lro_wan.ko` uses `IFC_RULE_GOTO_SPEED_TEST`!). Keep **OFF** on GPON by default.
- **Wi-Fi (`MT7916`):** NPU walks MT7916 RX rings and feeds `QDMA0 TX ring 6` → `PPE` (NOT `CDM` LRO rings). LRO only applies to flows punted through CDM1/CDM2 to CPU.
- **Compatibility:**
  - **Firewall / Routed forwarding:** **do NOT rely on LRO for routed traffic** (PPE bypasses CPU anyway; Linux disables LRO on bridge/forwarding interfaces to avoid MTU/GRO issues).
  - **SQM (CAKE/fq_codel):** **conflicts** with HW LRO/GRO bursting (inflates packet sizes and distorts AQM latency/sojourn targets). Turn `gro-hw off` when SQM is active.
  - **VPN (WireGuard / IPsec / OpenVPN UDP):** UDP/ESP tunnels are **not** coalesced by TCP LRO (only TCP-terminated outer OpenVPN/TLS benefits).

---

## 3. Full Offload Pipeline Coexistence Matrix

| Engine Pair | Conflict? | Reason & Safe Configuration |
|---|---|---|
| **PPE + NPU + WED/WDMA** | No (proven) | Active on GW040-NS DP5.5/DP5.6/Layout H (`94.3–98.6%` Wi-Fi upload bypass). NPU owns `QDMA0 TX ring 6`, `TX irq q1`, `GDMA ch0`. |
| **PPE + HW LRO (LAN)** | Safe if separated | LRO acts only on CPU-punted TCP flows in rings `11–14`. Keep `gro-hw off` on bridged/routed ports if forwarding anomalies occur. |
| **PPE + HW TSO v2** | Safe **if `tdma` reset** | Routed traffic bypasses via PPE; local TCP uses PDMA TX rings. **Never assert `"pdma"` reset!** |
| **IFC + PPE** | Safe if ordered | Use IFC for control-plane VIP (`ARP`/`DHCP`/`PPPoE`/`ND`) or targeted LRO steering (`forceToPPE` respects PPE). |
| **IFC + OMCI** | **Caution** | Never match/steal `GEM port 2` / OMCI EtherType / ring 15. |
| **LRO + SQM** | **Conflict** | Disable HW LRO when SQM latency shaping is enabled. |
| **TSO v2 + VPN tunnels** | Falls back to SW | `airoha_tso_valid()` rejects `skb->encapsulation` and non-plain TCP. |
