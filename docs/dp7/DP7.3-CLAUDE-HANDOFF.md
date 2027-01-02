# DP7.3 — Handoff to Claude (NPU Microarchitecture, Dataplane, RBUS Telemetry & P2 Blocks)

> **Unified Final Entry Point:** All DP7–DP7.3 findings, corrected BL31/MD32RV audits, cross-engine conflict matrices, variant plans, and executable silicon validation tasks are consolidated in **[CLAUDE-MASTER-HANDOFF.md](CLAUDE-MASTER-HANDOFF.md)**. Start there for implementation.

Continues directly from [DP7.2-CLAUDE-HANDOFF.md](DP7.2-CLAUDE-HANDOFF.md) (commit `e37b1651f5ecfd6f661fb9b6d19a5ce7bbbf10e5cfc13551c3720d5195300d44`).
**Research-only scope upheld:** Zero production driver edits, zero firmware builds, zero flashing, zero MMIO writes, zero eFuse operations, zero undocumented SMC calls, zero overclocking, and zero reserved-memory reclamation.

---

## 1. Executive Summary of DP7.3 Discoveries

1. **NPU Core Is MediaTek `MD32RV` (NOT Andes V5!) (`STOCK-VERIFIED`, `SOURCE-VERIFIED`):**
   - Full disassembly of `npu_rv32.bin` (`0x84000000..0x8400dbff`, `18,316` instructions, `179` functions) found **`1,183` non-RV32IMC instruction occurrences (`917` unique 32-bit encodings)** — NOT `669` Andes V5 encodings:
     - `607` `op=0x67` (`f3=1..6`): `beqi`/`bnei`/`blti`/`bgei`/`bltui`/`bgeui` branch-on-5-bit-immediate.
     - `536` `op=0x33` custom `f7`: `bmask`/`zext.imm`, `bexti`, `bclr` (proven @ `0x840035b8`), `sh1add`/`sh2add`, accumulating scaled-index `rd += rs1 << shamt` (proven on GDMA @ `0x84005c98`), `clz` (proven @ `0x840073c2`), plus 52 rare multi-bitfield pack/extract ops (`HYPOTHESIS` exact bit-split).
     - `38` `op=0x0b`: post-increment/decrement loads & stores (`lb.p`/`sb.p`/`lh.p`/`sh.p`/`lw.p`/`sw.p`, proven in `memcpy` `0x8400635c/62` & `np_skb_init` `0x84005780`).
     - `2` `op=0x0f, f3=4` (`0x0005400f` = `md.cache.op a0` at `+0x34/+0x3c` in the `0x108`-byte boot prologue).
   - **Critical takeaway:** Only the two `0x0005400f` boot cache words are mandatory on hardware; all other `1,181` custom instructions are optional compiler optimizations.
2. **NPU Internal Fabric (`0x1ec00000..0x1ec12290`) Decoded (`STOCK-VERIFIED`):**
   - `0x1ec00000..0x1ec06fff` & `0x1ec0a000..0x1ec0b7ff` (`256 × 64-bit` table @ `0x1ec0a800`, status @ `0x1ec0a008`, aux @ `0x1ec0b000`, per-entry ctrl @ `0x1ec0b400`) are a **hardware packet-queue / buffer-manager fabric**, NOT a packet parser, classifier, or crypto accelerator.
   - `0x1ec08800..0x1ec08bff` exposes live per-core `PC`/`SP`/`RA` (`get_npu_dbg_csr`) — safe read-only crash telemetry!
   - `0x1ec09800..0x1ec09fff` provides 64 hardware global mutexes.
3. **GPON -> Wi-Fi Download Cannot Be Improved via NPU (`STOCK-VERIFIED`):**
   - `npu_rv32.bin` has **0 references** to WED (`0x1fa02000`/`0x1fa03000`), WDMA (`0x1fa06000`/`0x1fa06400`), or Wi-Fi TX rings. Download is already hardware-offloaded by `PPE + WED v1 + WDMA` (`564 Mbps` on GW040-NS DP5.6).
   - Stock `npu_rv32.bin` exposes **no unused offload engines** — only 3 unused read-only diagnostic `GET` commands (`GET 2` `COUNTER`, `GET 3` `DBG_COUNTER`, `GET 5` `WCID_DBG_COUNTER`) useful for debugfs telemetry.
4. **Stock vs `OpenNPU` & Mesh RX Limitation (`SOURCE-VERIFIED`, `HYPOTHESIS`):**
   - Open-source pure-RV32IM NPU firmware (GNU GCC 14) is **technically feasible** (`OpenNPU` proves `0x1ec00000..0x1ec0b7ff` and GDMA ch0 can be bypassed with a software 5,600-ID SRAM ring + HW mutexes).
   - However, `OpenNPU` is **not** drop-in ready for GW040-NS due to: (a) 34-cmd GPL vs stock compact mailbox ABI mismatch; (b) **zero MT7916 silicon validation on EN7523** (`EXTERNAL-BLOCKER`); (c) single-hart dual-band sharing on hart 1 (`RX_BUDGET=8`, `EMPTY_SKIP=7`); and (d) non-clean-room provenance (derived from ClankerNPU v24).
   - 802.11s mesh RX cap (`~2,300 fps` / `46%` UDP loss on AlphaWRT) is caused by 100% 4-addr header-translation miss forcing every frame through the double-hop Host Adaptor punt ring (`host_full`/`host_drop`), compounded by hart 1 sharing and possible mesh BA/WCID sync (`HYPOTHESIS`).
5. **RBUS (`0x1fa00000`) & `cpu_top` (`0x1efbc800`) Read-Only Telemetry Spec Complete (`STOCK-VERIFIED`, `HYPOTHESIS`):**
   - Full 32-bit counter rollover spec, strict RO allowlist (`0x1fa000d0/d4`, `0x1fa000ec..0x1fa0014c`, `0x1efbc804..0x1efbc80c`), 1-engine-at-a-time RO silicon isolation plan to identify `DMA_Port0..6`, and synchronized 6-subsystem correlation protocol (`PMU + RBUS + cpu_top + DRAMC + PPE/NPU + QDMA`).

---

## 2. P2 Remaining Partial Hardware Blocks — Full Resolution

All five P2 items from the DP7.3 scope were audited against stock binaries (`eth.ko`, `ecnt_i2c_slave.ko`, `npu_rv32.bin`, `BL31`, `g040e5_kernel.bin`):

| P2 Block | Status & Verified Hardware Details | Classification | Recommendation for Claude |
|---|---|---|---|
| **1. MT7530 Switch ACL (`0x1fb5800c`, `0x1fb58090..98`)** | Decoded from `eth.ko` (`0x16cf8..0x175cc`, `.rodata` @ `0x204b8`):<br>• Global multi-hit enable: **`0x1fb5800c` `BIT(5)`** (`macMT7530SetAclMultiHit`)<br>• Indirect table access: **`0x1fb58090` (`VTCR`/`ACL_CTRL`, `BIT(31)` busy/execute)**, **`0x1fb58094` (`VAWD1` low 32b)**, **`0x1fb58098` (`VAWD2` high 32b)**<br>• **All 5 ACL tables (`macMT7530SetAclTblClr`):**<br>  - `0x80005000` (`func=5`), **`64` entries**: Pattern / Value-Mask (`macMT7530SetAclTblAdd`)<br>  - `0x80007000` (`func=7`), **`32` entries**: Mask / Rule Combination<br>  - `0x80009000` (`func=9`), **`32` entries**: TRTCM / Counter<br>  - `0x8000b000` (`func=11`), **`32` entries**: Rule / Action Control (`macMT7530SetAclRuleTblAdd`)<br>  - `0x8000d000` (`func=13`), **`32` entries**: Rate Limit / Meter (`macMT7530SetAclRateTblAdd`)<br>*Micro-gap:* exact `VAWD1`/`VAWD2` bit packing per table follows standard MT7530 ACL layout (`acl_rule_write_proc` @ `0x3908` / `eth_set_spetype_acl_rule` @ `0x742c`). | `STOCK-VERIFIED` | Usable in future DSA `tc-flower`/ACL offload for LAN switch ports (`lan1..4`); low priority compared to DP6/TSO2/LRO. |
| **2. PCM/ZSI/ISI (`0x1fbd0000..4fff`, SPI 27), I2S (`0x1fbe2200`/`2e00`, SPI 48), I2C Slave (`0x1fbe3300`, SPI 28 + 512 B SRAM `0x1fbe3000`)** | • **PCM/ZSI/ISI & I2S:** No VoIP/audio `.ko` ships in `G040E5` or `42X6`; `BL31` sets `0x1fbe2e04 \|= BIT(12)` during early init (meaning undocumented); `an7581-afe` is incompatible.<br>• **I2C Slave:** `ecnt_i2c_slave.ko` (`4,408 B`, `/proc/tc3162/7523_i2c_slave`) fully disassembled: 4-bit ISR (`0x1`/`0x2`/`0x4`/`0x8` = write done/fail, read done/fail), backed by 512 B `i2c_slave_sram` (`0x1fbe3000`), kernel helpers `hw_init_i2c_slave_module` / `set_i2c_slave_device_addr` / `set_i2c_slave_isr`. No external I2C master connects to GW040-NS as slave. | `EXTERNAL-BLOCKER` (PCM/I2S), `STOCK-VERIFIED` (I2C slave) | **Skip all three.** Zero practical benefit on GW040-NS router hardware (no FXS/audio codec/external I2C master populated). |
| **3. PCIe Inbound SRAM Ownership (`0x1fa90030..0x1fa9003c`)** | `npu_rv32.bin` (`0x8400299e..0x84002aa2`) exclusively programs `PCIE1_WIN_BASE/END` (`0x1fa90030/34`) and `PCIE0_WIN_BASE/END` (`0x1fa90038/3c`) to map `0x1e800000..0x1e806000` (band 0, 24 KiB) and `0x1e806020..0x1e80c020` (band 1, 24 KiB) — `48 KiB` total on DBDC port 3 (GW040-NS) — directly to MT7916 Wi-Fi RX DMA. | `STOCK-VERIFIED` | **Hard ownership boundary:** Linux PCIe driver **MUST NOT** overwrite `0x1fa90030..0x1fa9003c`. |
| **4. CPU Idle / WFI & Power Management (`BL31` `plat_psci_ops` @ `0x80009518`)** | • `cpu_standby` (`0x800058d0`): sets `SCR_EL3.IRQ=1`, `isb`, `dsb sy`, `wfi`, restores `SCR_EL3` (clean standby WFI).<br>• `validate_power_state` (`0x80005908`): accepts `0x00000000` (core standby WFI) and power-down states `0x00010000` (core), `0x01010000` (cluster), `0x02010000` (system); deep power-down saves/restores `cntkctl/cntp/cntv` (`0x80005a18`/`0x80005980`) and toggles `0x1efbc01c` (`0x80005ae0`).<br>• Neither stock DTB nor OpenWrt `en7523.dtsi` defines `idle-states`, so Linux uses native EL1 `wfi` (`cpu_do_idle`) directly. | `STOCK-VERIFIED` | **Keep EL1 `wfi` as-is.** Do NOT enable deep PSCI core/cluster power-down without wake-latency testing (risk to GPON OMCI & Wi-Fi IRQ latency). |
| **5. NPU 39 MiB Reserved DRAM (`0x84000000..0x86e00000`)** | Active proven regions = **`25 MiB`** (`1 MiB` code/stacks @ `0x84000000` + `22 MiB` pkt pool @ `0x85000000` + `2 MiB` BA pool @ `0x86600000`); `12–14 MiB` (`0x84100000..0x84ffffff` and `0x86800000..0x86dfffff`) is unreferenced by `airoha_npu_en7523.c`. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` | **DO NOT reclaim** unless a poison-pattern silicon soak test under heavy `wifi_up` + `downstream` traffic proves zero DMA/NPU writes to those gaps. |

---

## 3. Preserved Mandatory Safety Invariants (DP7 -> DP7.3)

Claude **MUST** preserve every single safety guardrail established across DP7, DP7.1, DP7.2, and DP7.3:

1. **NEVER invoke BL31 SMC `0x82000001` (`"PKID"` / `"SKEY"`):** Disassembly of `0x80004d3c` proves `"PKID"` burns eFuse row 0 (`0x1fbf8208..1c` + VPP rail `0x1fbf0200`/`0x1fbf0214`) and `"SKEY"` burns the secure key eFuse. **Permanent hardware brick risk.**
2. **NEVER assume upstream `AIROHA_SIP_AVS_HANDLE` (`0x82000301`) supports `0xddddddd1`/`0xddddddd2`:** Stock GW040-NS BL31 rejects both with `-2`; only `x1=0` (500 MHz) / `x1=1` (restore) / `x1=0, x2=0x100` (safe IDDQ read) exist. **No overclocking; keep CPUFreq off until silicon `pkgid` + boot-clock check.**
3. **NEVER reclaim GDMA ch0/ch1 or assert global `EN7523_GDMA_RST` while NPU is active:** Stock `npu_rv32.bin` (`0x84005c8c`) hardcodes GDMA ch0 (`0x1fb30000..08`).
4. **NEVER overwrite PCIe inbound SRAM windows `0x1fa90030..0x1fa9003c`:** Exclusively owned by `npu_init` for MT7916 RX DMA into `0x1e800000..0x1e80c020`.
5. **NEVER write `cpu_top` (`0x1efbc800..0x1efbc810`) or RBUS `TIMEOUT_CFG0..2` (`0x1fa000d8..e0`) / `Block_en` (`0xec`) / `Block_Mask` (`0xf0`) in telemetry tools:** Risk of DMA incoherency or bus hang. Read-only allowlist ONLY.
6. **TSO2 reset isolation:** Use `EN7523_TDMA_RST` only (never global FE reset) when bringing up TSO v2 (`DP7.1-TSO-LRO-REVERSE.md`).
7. **Thermal driver retention:** Keep GW040-NS patch `402-08` (calibration-safe thermal path) intact.
8. **GPON optical safety:** Never modify laser TX/BOSA calibration or enable untested GPON upstream paths without optical safety gates; keep OMCI isolated from HW LRO.
9. **Reserved NPU DRAM:** Do NOT reclaim the `12–14 MiB` gaps in `0x84000000..0x86e00000` without a poison-pattern silicon soak.

---

## 4. Prioritized Actionable Implementation Backlog for Claude

| Priority | Work Item | Basis | Expected Payoff |
|---|---|---|---|
| **P0** | **Read-only RBUS + `cpu_top` + NPU debugfs telemetry** (`0x1fa000d0/d4`, `0x1fa000f4..0x1fa0014c`, `0x1efbc80c`, NPU live PC/SP/RA `0x1ec08800`, optional stock `GET 2/3/5` counters) + Cortex-A53 PMU DT node | [DP7.3-RBUS-TELEMETRY.md](DP7.3-RBUS-TELEMETRY.md), [DP7.1-AVS-PMU.md](DP7.1-AVS-PMU.md) | Zero-risk visibility into bus contention, post-mortem MMIO timeout `errAddr`, and empirical `DMA_Port0..6` mapping |
| **P0** | **DP6 Crypto & SIMD (VFPv4/NEON + EIP-93v2)** | DP6 + DP7.1 | Directly accelerates VPN/WireGuard/TLS and non-offloaded CPU paths where NPU does not participate |
| **P1** | **HW TSO v2 (`EN7523_TDMA_RST` isolated) + LAN-first HW LRO** | [DP7.1-TSO-LRO-REVERSE.md](DP7.1-TSO-LRO-REVERSE.md) | Speeds up CPU-originated/VPN/mesh LAN & WAN TCP without touching PPE/WED/OMCI |
| **P1** | **EN7523 Hardware Watchdog (`0x1fbf0100`/`12c`/`138`)** | [DP7.2-SMC-INVENTORY.md](DP7.2-SMC-INVENTORY.md) (confirmed via BL31 `PSCI_SYSTEM_RESET`) | Independent hardware recovery on kernel/MMIO lockup |
| **P2** | **Experimental Open-Source RV32IM NPU Firmware (Opt-In, Stock-ABI Compatible, Split Harts 1 & 2)** | [DP7.3-OPEN-NPU-FEASIBILITY.md](DP7.3-OPEN-NPU-FEASIBILITY.md), [DP7.3-STOCK-VS-OPENNPU.md](DP7.3-STOCK-VS-OPENNPU.md) | Long-term blob independence, rich `NPU_MIB` telemetry, and 802.11s mesh RX optimization; keep stock `npu_rv32.bin` default until MT7916 silicon soak passes |
| **Skip** | PCM/ZSI/ISI, I2S, I2C Slave, `UNZIPMEM_SEL`, legacy MIPS regions, deep PSCI CPU power-down | §2 above & [DP7.2-UNKNOWN-MMIO.md](DP7.2-UNKNOWN-MMIO.md) | Confirmed dead/unused or harmful to latency on GW040-NS |

---

## 5. Complete DP7.3 Deliverables Index

1. [DP7.3-NPU-ISA.md](DP7.3-NPU-ISA.md) — MediaTek `MD32RV` ISA identification, complete classification of all `1,183` custom instruction occurrences (`917` unique encodings), function/call-graph reconstruction (`179` functions), and honest unresolved bitfield gaps.
2. [DP7.3-NPU-INTERNAL-FABRIC.md](DP7.3-NPU-INTERNAL-FABRIC.md) — Complete `0x1ec00000..0x1ec12290` internal fabric map, 256-entry hardware table (`0x1ec0a008`/`0x1ec0a800`/`0x1ec0b000`/`0x1ec0b400`) resolution, negative proof of no internal parser/classifier/crypto, and external engine touchpoints.
3. [DP7.3-NPU-DATAPATH.md](DP7.3-NPU-DATAPATH.md) — End-to-end Wi-Fi upload vs GPON->Wi-Fi download datapath, QDMA0 ring 6 / Host Adaptor / Wi-Fi RX descriptor formats, proof that NPU cannot improve WED/WDMA download, and unused stock mailbox command audit.
4. [DP7.3-STOCK-VS-OPENNPU.md](DP7.3-STOCK-VS-OPENNPU.md) — Side-by-side comparison of stock `npu_rv32.bin` vs `OpenNPU`, 4-factor root-cause analysis of 802.11s mesh RX performance drop, and reusable cross-firmware techniques.
5. [DP7.3-RBUS-TELEMETRY.md](DP7.3-RBUS-TELEMETRY.md) — 32-bit counter rollover & sampling spec, safe RO allowlist vs forbidden writes, empirical RO silicon `DMA_Port0..6` isolation plan, and 6-subsystem contention correlation design.
6. [DP7.3-OPEN-NPU-FEASIBILITY.md](DP7.3-OPEN-NPU-FEASIBILITY.md) — Clean-room open-source RV32IM NPU firmware feasibility proof, provenance analysis, 5 concrete engineering/silicon blockers, and phased validation roadmap.
7. [DP7.3-CLAUDE-HANDOFF.md](DP7.3-CLAUDE-HANDOFF.md) — This handoff document (including P2 partial block resolutions and preserved DP7–DP7.3 safety invariants).
