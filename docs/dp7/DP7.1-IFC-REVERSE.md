# DP7.1 — IFC (Ingress Flow Classification) Reverse Engineering

Source: `extracted/g040e5/rootfs/lib/modules/ifc.ko` (91 functions, `ifc_util.c`) cross-checked with `airoha-linux` `airoha_eth.c` (`264e0299709f3431d48834232251c53ff9148088`) and `dp7-research` `930-45` patch.

---

## 1. Verified FE Register Map (`0x1fb50000` base)

All `ifc.ko` hardware accesses go through `get_frame_engine_data(addr)` / `set_frame_engine_data(addr, val)` (`STOCK-VERIFIED`):

| Address | Name / Role | Observed Callers in `ifc.ko` | OpenWrt `airoha_regs.h` Match |
|---|---|---|---|
| `0x1fb50000` | `FE_GLO_CFG` (TPID/VPM read) | `isTPID`, `transTPIDtoVPM`, `transVPMtoTPID` | Matches FE base |
| `0x1fb50040` | `FE_VIP_PORT_EN` / parser config | `skb_parser` | Note: OpenWrt uses `REG_FE_IFC_PORT_EN = 0x01f4` (`930-45` sets `BIT(AIROHA_GDM2_IDX)`) |
| `0x1fb50044` | Parser config word 1 | `skb_parser` | STOCK-VERIFIED |
| `0x1fb50200` | `IFC_GLO_CFG` (global enable/disable) | `ifc_api_set_global_enable`, `ifc_api_get_global_enable`, `ifc_disable`, `cleanup_module` | STOCK-VERIFIED |
| `0x1fb50204` | `IFC_LUT0_CTRL` (LUT0 write/mask/key trigger) | `set_lut0_mask_key` (RD+WR) | STOCK-VERIFIED |
| `0x1fb50210..0x1fb5021c` | `IFC_ACTION_CTRL` / `DATA` / `ACNT` (4 words) | `ifc_set_action`, `ifc_dump_action`, `ifc_get_acnt`, `ifc_get_rule_from_reg` | STOCK-VERIFIED |
| `0x1fb50220` | `IFC_IGMP_CFG` / general rule | `ifc_api_set_general_by_igmptype`, `ifc_api_del_general_by_igmptype`, `ifc_debug_write_proc` | STOCK-VERIFIED |
| `0x1fb50224` | `IFC_DBG_0` | `ifc_debug_write_proc` | STOCK-VERIFIED |
| `0x1fb5023c` | `IFC_DBG_1` | `ifc_debug_write_proc` | STOCK-VERIFIED |

> **Discrepancy noted for Claude:** `ifc.ko` accesses `0x1fb50200..0x1fb5023c`, while `airoha-linux` `airoha_regs.h:139` defines `REG_FE_IFC_PORT_EN = 0x01f4` (port-level gate). Both must be checked before programming rules!

---

## 2. Rule Architecture (LUT0, LUT1, UDF, Action, Counters)

Extracted directly from `ifc.ko` usage strings and parsers (`STOCK-VERIFIED`):

- **Total IFC rule indices:** `0..35` (`36` rules total):
  - **`LUT0` (`ifcIdx 0..3`, 4 wide rules):**
    - Wide fields `3..13` (32-bit mask/key, `cmd 0..1`): e.g. `9:SIPv6[31:0]`, `10:SIPv6[63:32]`, `11:SIPv6[95:64]`, `12:SIPv6[127:96]`, `13:Flow Label(20)`.
    - Narrow fields `14..31` (16-bit mask/key, `cmd 0..3`).
  - **`LUT1` (`ifcIdx 0..31`, 32 chainable rules):**
    - Fields `14..47`, `end:0/1` (rule chaining flag).
    - **Format Type 0:** `Sel`, `Command`, 16-bit `Mask`/`Key`.
    - **Format Type 1:** `Direction`, `Command`, 32-bit `Mask`/`Key`.
  - **Forbidden cross-subtable:** `ifc.ko` enforces `forbidden cross sub-table!` when combining incompatible field indices.
- **48 Matchable Fields (`0..47`):**
  - `9..12`: `SIPv6[127:0]` (4×32-bit), `13`: `FLOW_LABEL` (20-bit)
  - `14`: `SINF` (5-bit source interface)
  - `15`: `FRAME_TYPE` (3-bit)
  - `16..17`: `VPM0/VPM1` (2-bit TPID mode)
  - `18..21`: `VID0`(12), `PBIT0`(4), `VID1`(12), `PBIT1`(4)
  - `22`: `ETYPE` (16-bit EtherType)
  - `23`: `GEM/LLID` (16-bit)
  - `24`: `IPv4_PROTOCOL` (8-bit), `25`: `IPv6_NEXT_HEADER` (8-bit)
  - `26`: `IPv4_DSCP` (8-bit), `27`: `IPv6_TRAFFIC_CLASS` (8-bit)
  - `28`: `DPORT` (16-bit), `29`: `SPORT` (16-bit)
  - `30`: `PPPoE_SESSION` (16-bit)
  - `31`: `DMAC_TYPE` (2-bit)
  - `32..47`: **`UDF0..UDF15`** (16 User-Defined Fields!)
- **Actions (`ActIdx 0..15`, 4×32-bit `value0..value3`):**
  - Confirmed action fields: `enable`, `OWF` (overwrite flag), `fport`, `nbq` (queue!), `cpu`, `CNT0` (hit counter), `vpm0`/`vo0`/`vid0` (VLAN rewrite), `forceToPPE`, `specialTag`, `oltVlan`, `chksumFault`, `chksumOffload`, `channel`, `queue`, `level`.
- **Hardware Hit Counters:** 16 counters (`0..15`), controlled via `ifc_set_acnt` / `ifc_get_acnt` / `clear_all_ifc_acnt`.

---

## 3. High-Level APIs & Interaction with PPE / QDMA / LRO

- **VIP protection (`ifc_api_set_vip_by_*`):** EtherType, IPv4 proto, IPv6 next-hdr, L4 port, SIP+SPORT, DIP+DPORT. On EN7523, **`airoha-linux` `airoha_eth.c:4768` notes ARP is routed through IFC instead of FE VIP entry 1.**
- **General steering (`ifc_api_set_general_by_*`):** DMAC, IGMP type → specific QDMA RX ring!
- **QoS steering (`ifc_api_set_flow_by_*`):** DSCP, PBIT, Traffic Class → queue/priority (`nbq`/`queue`).
- **LRO steering (`lro_wan.ko::IFC_RULE_GOTO_SPEED_TEST`, `speedtest.ko::speed_test_add_ifc_lro`):** stock uses IFC to steer selected TCP flows directly into HW LRO RX rings (`11–14`) while keeping other traffic on normal RX ring `0` / PPE!
- **PPE interaction:** `forceToPPE` action bit lets IFC explicitly send matched flows to PPE (or bypass PPE straight to CPU/ring).

---

## 4. Risks & Verification

- **Risks:** Wrong `LUT0`/`LUT1` rule with high priority can divert **ARP, DHCP, PPPoE, IPv6 ND, or OMCI** away from ring 0/15 or cause silent blackhole. Never overwrite rules belonging to `airoha_eth` (`REG_FE_IFC_PORT_EN`).
- **Verification plan (for Claude):**
  1. Dump `0x1fb501f4` and `0x1fb50200..0x1fb5023c` **read-only** on silicon / QEMU first.
  2. Model `LUT0`/`LUT1`/action/counter writes in Digital Twin (`en7523-qemu`).
  3. First production use case: **ARP + DHCP + PPPoE control-plane VIP allowlist** and optional **targeted LRO flow steering** — keep disabled by default.
