# EN7523 / GW040-NS — Claude Master Implementation Handoff (DP7.4 Final Addendum)

**Status: Broad hardware discovery is CLOSED (no DP7.5).**
This document supersedes the per-phase handoffs ([DP7](DP7-CLAUDE-HANDOFF.md), [DP7.1](DP7.1-CLAUDE-HANDOFF.md), [DP7.2](DP7.2-CLAUDE-HANDOFF.md), [DP7.3](DP7.3-CLAUDE-HANDOFF.md)) as the **single entry point for Claude's implementation, integration, and build phase**. Claude can proceed directly from this file without repeating any reverse engineering.

---

## 1. Authoritative Baseline & Frozen Architectural Decisions

### Reference Commits & Branches
| Repo / Branch | Full Commit Hash | Role |
|---|---|---|
| `gw040ns-openwrt` `feat/v1.4.0-dp6` | `5719107f8eb35afe922700894bf4b84694f049a152ab1f617f592df5834566ac` | Stable production-like baseline (DP5.6 + Layout H + DP6 tooling) |
| `gw040ns-openwrt` `feat/dp6-crypto` | `540ae0718ce88c83fef923f7bb8afa8a672c151bdb3fe6e050efa28f03aa5a63` | VFPv4/NEON + ARM32 crypto + disabled EIP-93/TRNG DT + `gw040ns-crypto-bench` (`MODEL-VERIFIED` in QEMU) |
| `gw040ns-openwrt` `docs/dp7-hardware-discovery` | *(this branch)* | Complete DP7–DP7.4 research archive |
| `airoha-linux` (Linux `6.18.64`, `Sirherobrine23/airoha_kernel`) | `264e0299709f3431d48834232251c53ff9148088` | Reference for HSDMA, GDMA, DRAMC, WDT, LRO, TSO v2, UART2, PCS |
| `alphawrt-contrib/kernel` (Linux `6.18.64`) | `19af0f33abefd0cd110b1dc9e3d34c8d9e69a22e` | Secondary cross-check (6 core drivers byte-identical to `airoha-linux`) |

### Frozen Architectural Rules
1. **NPU Core Identity Corrected (`STOCK-VERIFIED`, `SOURCE-VERIFIED`):** The 4× EN7523 NPU cores are **MediaTek `MD32RV`** RV32IMC cores (`1,183` vendor insn occurrences / `917` unique encodings; only the two `0x0005400f` `md.cache.op a0` boot cache words are mandatory on hardware), **NOT Andes V5**. All outdated Andes V5 references across `docs/` have been corrected.
2. **Stock NPU Firmware = Production Baseline (`SILICON-VERIFIED`):** Retain stock `npu_rv32.bin` (`60,552 B`, `V1.001`, Nov 10 2022) + `npu_data.bin` (`712 B`) as the default production NPU firmware (`wifi_up` + `downstream` verified on GW040-NS with 0 faults, 327/308 Mbps & 564/251 Mbps).
3. **GPON → Wi-Fi Download Does NOT Use NPU (`STOCK-VERIFIED`, `SILICON-VERIFIED`):** `npu_rv32.bin` has **0** references to WED (`0x1fa02000`/`0x1fa03000`), WDMA (`0x1fa06000`/`0x1fa06400`), or Wi-Fi TX rings. Download is already hardware-offloaded by **`GPON → QDMA1 → PPE → WED0/1 → WDMA0/1 → MT7916 TX`** (`564 Mbps` on silicon). Never insert NPU into the GPON→Wi-Fi download path.
4. **`OpenNPU` Strictly Experimental / Opt-In (`SOURCE-VERIFIED`, `EXTERNAL-BLOCKER`):** Keep `OpenNPU` (or any clean-room RV32IM NPU image) strictly disabled by default until all three gates pass on silicon: (a) **MT7916 compatibility** on EN7523, (b) **Mailbox ABI alignment** (GW040-NS stock compact IDs `SET 9/8/14` vs `OpenNPU` 34-cmd GPL IDs `SET 8/7/16`), and (c) **802.11s 4-address mesh RX performance** (splitting 5 GHz hart 1 / 2.4 GHz hart 2 + Host Adaptor batching).
5. **Host Build Disk Note:** Ensure `>= 25 GiB` free disk space before running clean 2-pass `build-private.sh` builds.

---

## 2. Four-Tier Evidence Model & Current Subsystem Status

Never conflate hardware presence with silicon performance. Every engine must advance strictly through four independent evidence levels:

- **L1 — Hardware Existence:** Proven physical MMIO/IRQ/clock/reset presence in stock binaries (`G040E5`/`42X6` kernel, `.ko`, `mtd0.bin` BL2/BL31/BL33, DTB).
- **L2 — Driver Compatibility:** Confirmed Linux `6.18` driver, DT binding, reset line, and ABI compatibility (with EN7523 quirks documented).
- **L3 — Successful Initialization:** Clean probe, IRQ registration, selftest/KAT, and zero faults/oops (`MODEL-VERIFIED` in QEMU or `SILICON-VERIFIED` on GW040-NS).
- **L4 — Measured Performance:** Repeatable A/B benchmark on physical GW040-NS (throughput, CPU%, IRQ%, latency, thermals, O5/OMCI health).

| Subsystem / Engine | L1: Hardware Existence | L2: Driver Compatibility | L3: Successful Init | L4: Measured Performance | Current Gate |
|---|---|---|---|---|---|
| **PPE + WED + WDMA + Stock NPU (`wifi_up` + `downstream`)** | `STOCK-VERIFIED` | `SILICON-VERIFIED` | `SILICON-VERIFIED` | `SILICON-VERIFIED` (327/308 & 564/251 Mbps, 0 faults) | Production baseline (`V0`) |
| **Thermal (`402-08` read-only)** | `STOCK-VERIFIED` | `SILICON-VERIFIED` | `SILICON-VERIFIED` | `SILICON-VERIFIED` | **Keep `402-08`** (reject `airoha-linux` `airoha_thermal.c`) |
| **ARM32 VFPv4 / NEON + SW Crypto (`feat/dp6-crypto`)** | `STOCK-VERIFIED` (BL2 unlocks CP10/11/NEON) | `SOURCE-VERIFIED` | `MODEL-VERIFIED` (QEMU A15); silicon pending | Pending (`SV-01`) | Ready for `V1` |
| **Cortex-A53 PMU (`GIC_PPI 7`)** | `SILICON-VERIFIED` (`MIDR 0x410fd034`) | `HYPOTHESIS` (`a53-pmu`/`armv8-pmuv3` vs `a15-pmu`) | Pending (`SV-02`) | Pending (`SV-02`) | Ready for `V1` (RO) |
| **DRAMC/DDRPHY AO Telemetry (`0x1fb24000`/`0x1fb28000`)** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (`airoha-dramc.c`) | Pending (`SV-03`) | N/A (read-only telemetry) | Ready for `V1` (RO) |
| **RBUS (`0x1fa00000`) & `cpu_top` (`0x1efbc800`) RO Telemetry** | `STOCK-VERIFIED` (`BL2` enables `Block_en=1`) | `SOURCE-VERIFIED` (new RO debugfs allowlist) | Pending (`SV-05`) | N/A (telemetry; `DMA_Port0..6` map `HYPOTHESIS`) | Ready for `V1` (RO) |
| **Hardware Watchdog (`0x1fbf0100`, `airoha_wdt.c`)** | `STOCK-VERIFIED` (confirmed by BL31 `SYSTEM_RESET`) | `SOURCE-VERIFIED` (`EN7523_CLK_BUS`, preserve W1C) | Pending (`SV-06`) | N/A (recovery) | Ready for `V2` (`nowayout=0`) |
| **TRNG (`0x1faa1000`, `GIC_SPI 35`, `airoha-trng.c`)** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (needs NP-SCU `0x1e4/1e8/1ec` + `1 s` timeout; `0x804 BIT(1)` `HYPOTHESIS`) | Pending (`SV-07`) | Pending (`SV-07` FIPS/entropy) | Staged disabled -> `V2` |
| **EIP-93v2 (`0x1fb70000`, `GIC_SPI 44`, `crypto-hw-eip93`)** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (`0x1cc` endian & `0x88` ring offset `HYPOTHESIS`) | Pending (`SV-08`) | Pending (`SV-08` IPsec/OpenVPN vs NEON) | Staged disabled -> `V2` |
| **HW LRO (`CDM1`/`CDM2`, QDMA RX rings `11–14`)** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (`NETIF_F_GRO_HW`, LAN-first) | Pending (`SV-09`) | Pending (`SV-09`) | Opt-in OFF -> `V3` |
| **HW TSO v2 (`0x1fb50800..a28`, `airoha_tso.c`)** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (**MUST use `EN7523_TDMA_RST`**, PPPoE `HYPOTHESIS`) | Pending (`SV-10`) | Pending (`SV-10`) | Opt-in OFF -> `V3` |
| **IFC (`0x1fb501f4` + `0x1fb50200..3c`, LUT0/LUT1)** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (dual-reg quirk `0x1f4` vs `0x200`) | Pending (`SV-11`) | Pending (`SV-11`) | Opt-in OFF -> `V3` |
| **GDMA (`0x1fb30000`, ch2–7) & HSDMA (`0x1fa01800`, ch0–1)** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (`airoha,npu-gdma` on ch0/1, no global reset) | Pending (`SV-12`) | Pending (`SV-12`, NEON beats small copies) | Opt-in -> `V4` |
| **Experimental `OpenNPU` (RV32IM)** | `STOCK-VERIFIED` (NPU silicon) | `EXTERNAL-BLOCKER` (ABI mismatch, MT7916 untested, single-hart RX) | Pending (`SV-14`) | Pending (`SV-14`) | Experimental OFF -> `V5` |
| **CPUFreq / BL31 AVS (`0x82000301`)** | `STOCK-VERIFIED` | **INCOMPATIBLE** with upstream `0xddddddd1`/`0xddddddd2` | Blocked | Blocked | **DEFERRED (disabled)** |
| **MT7530 ACL (5 tables `0x1fb58090..98`) / MAC limit** | `STOCK-VERIFIED` | `SOURCE-VERIFIED` (`macMT7530SetPortMacLimit`, MT7530 ACL) | Pending | Pending | Optional low-priority (`V3+`) |
| **PCM/ZSI/ISI, I2S, I2C Slave, `UNZIPMEM_SEL`, Legacy MIPS** | `EXTERNAL-BLOCKER` / unused / dead | None / N/A | N/A | N/A | **EXCLUDE** |

---

## 3. Complete Cross-Engine Resource & Conflict Matrix (All 12 Engines)

### A. Hardware Ownership Boundaries (12 Engines)
| Engine | MMIO Base(s) | IRQs | Clock / Reset / Gate | Exclusive / Protected Resources |
|---|---|---|---|---|
| **1. PPE** | `0x1fb50e00` (`PPE0/PPE1`) | FE shared | FE clock | FOE DRAM (`16,384` entries) + optional 512 SRAM (`en7523_sram` OFF default); host owns all PPE reg writes |
| **2. NPU** | `0x1e800000` (384K SRAM), `0x1e900000` (16K data), `0x1ec00000..12290` (fabric) | NPU PLIC (128 src), Host mailbox/adaptor IRQs | NPU boot ctrl `0x1ec08000` | **Owns:** `QDMA0 TX ring 6` (`0x1fb541c0`), `QDMA0 TX IRQ q1`, `GDMA ch0` (`0x1fb30000`), PCIe inbound SRAM windows **`0x1fa90030..3c`**, DRAM `0x84000000..0x86e00000` (`25 MiB` active) |
| **3. WED** | `0x1fa02000` (`WED0`), `0x1fa03000` (`WED1`) | WED IRQs | FE/WED | GPON→Wi-Fi download offload (`PPE -> WED -> WDMA -> MT7916 TX`); independent of NPU |
| **4. WDMA** | `0x1fa06000` (`WDMA0`), `0x1fa06400` (`WDMA1`) | WDMA IRQs | WED/WDMA | Paired exclusively with `WED0/1` and `mt7915e` TX DMA rings |
| **5. QDMA** | `0x1fb54000` (`QDMA0` LAN), `0x1fb56000` (`QDMA1` GPON WAN) | QDMA0/1 IRQ banks 0 & 1 | FE / `"pdma"` resets QDMA0! | `QDMA0 RX 0` (CPU), `QDMA0 TX 6` (NPU), `QDMA0 RX 11..14` (LRO), **`QDMA1 RX 15` (OMCI — CRITICAL)**, `QDMA1 TX` (GPON GEM/T-CONT) |
| **6. TDMA** | `0x1fb50800..0x1fb50a28` (PDMA TSO v2 rings 0–1) | `FE_INT_TSO_MASK` (`bits 15:12`) | **`EN7523_TDMA_RST` (`"tdma"`) ONLY** | Nonlinear/SG TCP GSO TX only; linear frames & OMCI/OAM stay on QDMA |
| **7. HSDMA** | `0x1fa01800` (`0x300`, 2 ch) | `GIC_SPI 63` | `EN7523_HSDMA_RST` | CPU-only (`ch0..ch1`); shares DRAM/RBUS bandwidth with FE/WED/NPU |
| **8. GDMA** | `0x1fb30000` (`0x1000`, 8 ch) | Polled (`100 µs` hrtimer) | **`EN7523_GDMA_RST` FORBIDDEN while NPU runs** | **`ch0` hardcoded by `npu_rv32.bin`, `ch1` conservatively reserved (`airoha,npu-gdma`)**; CPU may only use `ch2..ch7` |
| **9. IFC** | `0x1fb501f4` (`REG_FE_IFC_PORT_EN`) + `0x1fb50200..0x1fb5023c` | None (inline FE parser) | FE clock | 36 rules (`LUT0 0..3`, `LUT1 0..31`), 48 fields (`UDF0..15`), 16 actions, 16 counters; sits upstream of PPE & QDMA RX ring selection |
| **10. LRO** | `0x1fb50480..88` (`CDM1` LAN), `0x1fb51480..88` (`CDM2` WAN) | QDMA 2nd IRQ bank (`9f9af74f8`) | FE / CDM | Owns QDMA RX rings **`11–14`** (4 rings); coalesces CPU-bound TCP v4/v6 only |
| **11. EIP-93** | `0x1fb70000` (`0x1000`) | `GIC_SPI 44` | Always-on (0 SCU calls in `crypto_k.ko`) | AES/DES/3DES + MD5/SHA1/SHA256 + HMAC/`authenc`; shares RBUS/DRAM bandwidth |
| **12. TRNG** | `0x1faa1000` (`0xc04`) | `GIC_SPI 35` (no conflict with `xmac` SPI 42/34) | `EN7523_TRNG_RST` + **NP-SCU `0x1e4 BIT(3)`, `0x1e8 BIT(21)`, `0x1ec BIT(0)`** | Standalone entropy source; shares no datapath rings |

### B. Pairwise Cross-Engine Conflict & Coexistence Rules
| Interacting Engines | Conflict Level | Exact Hardware Mechanism & Mandatory Guardrail |
|---|---|---|
| **PPE + NPU + WED + WDMA** | **SAFE (Proven)** | Active together in DP5.6 (`SILICON-VERIFIED`). NPU handles Wi-Fi RX -> QDMA0 TX ring 6 -> PPE -> QDMA1 (upload); PPE -> WED -> WDMA handles GPON -> Wi-Fi TX (download). NPU never writes PPE/WED/WDMA registers. |
| **NPU ↔ QDMA0** | **CRITICAL** | NPU exclusively owns `QDMA0 TX ring 6` & `TX IRQ q1` when enabled. Host `airoha_eth` must never touch ring 6 descriptors/CPU idx while NPU runs. |
| **NPU ↔ GDMA** | **CRITICAL** | `npu_rv32.bin` (`0x84005c8c`) hardcodes `GDMA ch0` (`0x1fb30000..08`). Linux `airoha-gdma` **MUST** set `airoha,npu-gdma;` on `ch0` & `ch1` and **MUST NOT** assert global `EN7523_GDMA_RST`. |
| **NPU ↔ PCIe (`mt7915e`)** | **CRITICAL** | `npu_init` (`0x8400299e..0x84002aa2`) exclusively programs PCIe inbound SRAM windows `0x1fa90030..3c` -> `0x1e800000..0x1e80c020` (48 KiB DBDC). Linux PCIe driver must never overwrite `0x1fa90030..3c`. |
| **NPU ↔ 802.11s Mesh (4-addr)** | **HIGH (Perf)** | Hardware 802.3 translation misses 100% of 4-addr mesh frames -> forced through 2-hop Host Adaptor punt ring (`~2,300 fps` / `46%` UDP loss reported on AlphaWRT). Never assume NPU accelerates 4-addr mesh; verify mesh fallback/coexistence (`SV-13`). |
| **TDMA (TSO v2) ↔ QDMA0** | **CRITICAL** | Legacy `"pdma"` reset line on EN7523 **resets QDMA0/LAN**! TSO v2 **MUST** bind `resets = <&scu EN7523_TDMA_RST>; reset-names = "tdma";` and never assert `"pdma"`. |
| **TDMA (TSO v2) ↔ PPE / OMCI / VPN** | **SAFE w/ Guard** | Routed traffic bypasses via PPE; linear frames & OMCI/OAM stay on QDMA1; encapsulated VPN tunnels (`skb->encapsulation`) automatically fall back to SW in `airoha_tso_valid()`. PPPoE TX requires silicon validation (`SV-10`). |
| **LRO ↔ QDMA1 (OMCI ring 15)** | **HIGH** | Keep HW LRO **OFF on GPON WAN (`CDM2`)** until OMCI ring 15 (`GEM port 2`) isolation is proven. Enable **LAN (`CDM1`, `eth0`) first** via `NETIF_F_GRO_HW` (default OFF). |
| **LRO ↔ PPE / Bridge / SQM** | **MEDIUM** | PPE-bound flows bypass CPU/LRO. Linux disables LRO on bridged/forwarded ports; **HW LRO conflicts with SQM/CAKE** (burst inflation distorts sojourn targets -> turn `gro-hw off` whenever SQM is active). |
| **IFC ↔ PPE / QDMA / LRO / OMCI** | **HIGH** | High-priority bad `LUT0`/`LUT1` rule can blackhole **ARP, DHCP, PPPoE, IPv6 ND, or OMCI** (note `airoha_eth` routes ARP via IFC on EN7523 and sets `REG_FE_IFC_PORT_EN = 0x01f4`). Always allowlist control plane and never match OMCI/ring 15; use `forceToPPE` when coexisting with PPE. |
| **HSDMA / GDMA ↔ PPE / WED / NPU / QDMA** | **MEDIUM (Bus)** | No register/IRQ collision once GDMA ch0/ch1 are reserved, but heavy DMA `memcpy` competes on **RBUS & DRAM** (`Block_Cnt0..6`). CPU NEON beats HSDMA/GDMA on MTU (`<= 1500 B`) frames; restrict DMA offload to large bulk copies (`>= 4–16 KiB`) after `SV-12`. |
| **EIP-93 ↔ PPE / NPU / TDMA / LRO / NEON** | **SAFE w/ Threshold** | Independent MMIO (`0x1fb70000`) & IRQ (`GIC_SPI 44`). Zero hardware overlap with PPE/NPU/WED/QDMA/TDMA/LRO. Only shares RBUS/DRAM bandwidth; keep `GENERIC_SW_MAX_LEN=256`, `AES_128_SW_MAX_LEN=512` so NEON handles small packets and WireGuard (ChaCha20/Poly1305 — unsupported by EIP-93). |
| **TRNG ↔ All Datapath Engines** | **SAFE w/ Timeout** | Standalone (`0x1faa1000`, `GIC_SPI 35` — verified no conflict with `xmac` SPI 42/34). Must enable NP-SCU clock gates (`0x1e4/1e8/1ec`) and cap `BUSY_LOOP_TIMEOUT` to `<= 1 s` (stock upstream `100000` jiffies can stall boot!). |

---

## 4. Audit of Earlier DP6 & DP7 Recommendations Against Corrected BL31 SMC/AVS ABI

Static disassembly of GW040-NS stock `BL31` (`V7_3_267_700_verify_20240123_v099-dirty`, [DP7.2-SMC-INVENTORY.md](DP7.2-SMC-INVENTORY.md)) revealed two **critical safety and compatibility facts** that require updating earlier DP6/DP7 assumptions:

| Earlier Recommendation (Source) | Audit Verdict Against Corrected BL31 ABI | Mandatory Updated Rule for Claude |
|---|---|---|
| **Upstream `airoha-cpufreq.c` / `clk-en7523.c` SMC `0x82000301` ops `0xddddddd1` (`FREQ_DYN_ADJ`) & `0xddddddd2` (`GET_FREQ`)** (`DP7-DRIVER-PORTING-PLAN.md` Wave 5, `DP7.1-AVS-PMU.md` §1–2, `DP7-SILICON-TEST-PLAN.md` T13) | **INVALIDATED on GW040-NS stock BL31 (`STOCK-VERIFIED`).** Disassembly of `ecnt_avs_handler` (`0x800051ac`) proves `0xddddddd1` and `0xddddddd2` are **NOT implemented** — both print `Warning : ecnt_avs_handler r1 not support` and return **`-2`**. Stock `0x82000301` only accepts `x1=0` (drop to `500 MHz`), `x1=1` (restore saved `oriarmpll`), or `x1=0, x2=0x100` (safe read-only IDDQ byte `0xbb` query). Built-in BL31 ARMPLL table caps at **`500..950 MHz`**. | **Keep CPUFreq DISABLED.** Do NOT enable upstream SMC CPUFreq expecting dynamic scaling. Only after `SV-03` (`pkgid` + boot clock) and `SV-04` (optional RO IDDQ check) may a future decision evaluate whether any scaling is even needed. **Never overclock; never write `mcucfg`/`PLLRG_PROTECT` directly without dedicated offline + recovery validation.** |
| **`GET_PACKAGE_ID` vs BL31 SMC `0x82000001` `"PKID"` / `"SKEY"`** (`DP7` T04 & `DP7.1-AVS-PMU.md` eFuse notes) | **EXTREME HAZARD CONFIRMED (`STOCK-VERIFIED`).** Disassembly of `0x80004d3c` proves `0x82000001` with `x1="PKID"` (`0x44494b50`) **PERMANENTLY BURNS eFuse row 0** (`efuse_write_data` via `0x1fbf8208..1c` + VPP `0x1fbf0200`/`0x1fbf0214`) — it is **NOT** a read helper! `"SKEY"` burns the secure key eFuse. | **HARD BAN: NEVER call SMC `0x82000001` with any sub-command on silicon.** Read `pkgid` strictly via read-only SCU/kernel helper (`airoha_get_pkg_id()` / `chip_scu`), never via `0x82000001`. |
| **`DP6-CRYPTO`: VFPv4/NEON unlock (`feat/dp6-crypto`, `540ae071`)** (`docs/DP6-CRYPTO.md`) | **CONFIRMED VALID (`STOCK-VERIFIED`).** `BL2` explicitly enables CP10/CP11/D32/NEON on both cores; `BL31` contains **0** writes to `CPTR_EL3`. Unaffected by AVS ABI. | Proceed directly in **`V1`** (`SV-01`). |
| **`DP6-CRYPTO`: TRNG (`0x1faa1000`) & EIP-93v2 (`0x1fb70000`)** (`docs/DP6-CRYPTO.md`, `DP7.1-CLAUDE-HANDOFF.md`) | **VALID WITH MANDATORY ADDENDUM (`STOCK-VERIFIED`).** Independent of BL31 AVS. However, DP7.1 proved TRNG requires NP-SCU clock gates **`0x1e4 BIT(3)`, `0x1e8 BIT(21)`, `0x1ec BIT(0)`** + bounded `1 s` timeout before enabling; EIP-93v2 needs RO revision (`0x1fc == 0x5d`) + endian/ring-offset check. | Keep both `status = "disabled"` in `V1`; gate enablement in **`V2`** behind `SV-07` & `SV-08`. |
| **`DP7` Hardware Watchdog (`airoha_wdt.c`, `0x1fbf0100`)** (`DP7-DRIVER-PORTING-PLAN.md` Wave 2) | **STRENGTHENED (`STOCK-VERIFIED`).** BL31 `PSCI_SYSTEM_RESET` (`0x80005d70`) literally uses APB Timer 3 / WDT (`0x1fbf0100` bit 5 & 25, `0x1fbf012c`, `0x1fbf0138 = 1`) for cold reboot. | Proceed in **`V2`** (`nowayout=0`, `SV-06`), preserving `TIMER_CTRL` `GENMASK(21,16)` W1C bits. |
| **CPU Idle / PSCI Power Management** (`DP7.3-CLAUDE-HANDOFF.md` P2) | **CONFIRMED (`STOCK-VERIFIED`).** BL31 `plat_psci_ops` (`0x80009518`) supports standby WFI (`0x0`) and deep power-down (`0x00010000`/`0x01010000`/`0x02010000` toggling `0x1efbc01c`), but neither stock nor OpenWrt DTB declares `idle-states`. | Keep native low-latency **EL1 `wfi`**; do NOT add deep PSCI idle states (protects GPON OMCI & Wi-Fi IRQ latency). |
| **`cpu_top` (`0x1efbc800`)** (`DP7.1` mislabeled `avs_aux`) | **CORRECTED (`STOCK-VERIFIED`).** Actually `econet,ecnt-cpu_top` (`bufferable`/`rbus_pending`/`rdbypass`). | Expose ONLY `0x1efbc804/08/0c` read-only in **`V1`**; **FORBIDDEN to write `0x1efbc800..10`**. |
| **Thermal (`402-08`) & AArch64 Bootloader** (`DP6`, `DP7`) | **CONFIRMED.** `402-08` is calibration-safe (`airoha-linux` `airoha_thermal.c` has bit-update bugs). `BL33` is AArch32 U-Boot `2014.04-rc1` with no UART recovery. | Keep `402-08`; stay AArch32; **never touch `mtd0`**. |

---

## 5. Exact Integration Order, Patch Dependencies & Independently Testable Variants

Each firmware variant below is **independently buildable, flashable via `sysupgrade`, testable via dedicated `SV-*` tasks, and cleanly reversible** without touching `mtd0`, factory data, or stock Slot A:

| Variant | Base + Patch / Config Dependencies | Default State of New Features | Validation Gate | Rollback Boundary |
|---|---|---|---|---|
| **`V0` (Production Baseline)** | `feat/v1.4.0-dp6` (`5719107f`) — DP5.6 + Layout H + stock `npu_rv32.bin` + `402-08` thermal | PPE/WED/WDMA/NPU (`wifi_up` + `downstream`), Layout H `ext_data` opt-in | Already `SILICON-VERIFIED` | Stock Slot A (`tclinux`) |
| **`V1` (DP6-CRYPTO + Zero-Risk RO Telemetry)** | `V0` + merge `feat/dp6-crypto` (`540ae071`: VFPv4/NEON, ARM32 crypto, `crypto`/`rng` **disabled**) + DT `pmu` (`GIC_PPI 7`) + `dramc@1fb24000`/`ddrphy@1fb28000` (`9e38c0b1`) + RO debugfs for `RBUS` (`0x1fa000d0/d4`, `0x1fa000ec..14c`), `cpu_top` (`0x1efbc804..0c`), NPU live `PC/SP/RA` (`0x1ec08800`) + doc fix `LUCI-AIROHA-NPU-RESEARCH.md:25` ("Cortex-A7" -> Cortex-A53) | VFPv4/NEON active (ABI-compatible soft-float); all telemetry strictly **read-only (`0400`)**; EIP-93/TRNG **OFF** | `SV-01`, `SV-02`, `SV-03`, `SV-04` (opt), `SV-05` | Runtime: none needed for RO debugfs; Image: `sysupgrade` back to `V0` |
| **`V2` (Watchdog + Bounded TRNG & EIP-93v2 Crypto)** | `V1` + `airoha_wdt.c` (`bb0418b6`, `24a7d8db`; `watchdog@1fbf0100`, `EN7523_CLK_BUS`, `nowayout=0`) + NP-SCU TRNG clock gates (`0x1e4`/`1e8`/`1ec`) + `airoha-trng.c` `1 s` bounded timeout + staged `rng@1faa1000` & `crypto@1fb70000` (separate sub-tests!) | WDT `nowayout=0` (`24 s`); `rng` and `eip93` toggled one-at-a-time via DT/module (`crypto-hw-eip93.ko` loadable) | `SV-06`, `SV-07`, `SV-08` | WDT: close with `'V'` / stop service; EIP-93: `rmmod crypto-hw-eip93`; TRNG/DT: revert `status="disabled"` or `sysupgrade` to `V1` |
| **`V3` (Opt-In Network Engines: LRO, TSO v2, IFC, MAC Limit)** | `V2` + `HW LRO` (`d13713037`/`c6c14098d`/`6550e839b`/`9f9af74f8`, LAN `CDM1` only) + `HW TSO v2` (`49009fe5`/`0a021ec7` **with `resets = <&scu EN7523_TDMA_RST>; reset-names = "tdma";`**) + optional Switch MAC limit (`0x200c+p*0x100`) + optional minimal IFC VIP allowlist (`0x1fb501f4` + `0x1fb50200..3c`) | **ALL OFF by default** (`gro-hw off`, `CONFIG_NET_AIROHA_TSO=n` or runtime off, IFC custom rules off, MAC limit `0xfff`) | `SV-09`, `SV-10`, `SV-11` | Instant runtime toggle (`ethtool -K ... gro-hw off` / `tso off`, IFC disable, limit=`0xfff`) or `sysupgrade` to `V2` |
| **`V4` (Opt-In Auxiliary DMA: GDMA ch2–7 & HSDMA)** | `V2` (or `V3`) + `airoha-gdma.c` (`4f91235b`, **`airoha,npu-gdma;` on `ch0` & `ch1`**, skip global `EN7523_GDMA_RST`) + `airoha-hsdma.c` (`d38996a3`, `hsdma@1fa01800`, `GIC_SPI 63`, `EN7523_HSDMA_RST`) | Modules loaded on demand (`dmatest` / async consumers only); zero change to default network/crypto path | `SV-12` | `rmmod airoha-gdma airoha-hsdma` or `sysupgrade` to `V2`/`V3` |
| **`V5` (Experimental Open-Source RV32IM NPU — Opt-In Only)** | `V1`+ + stock-compact-ABI open RV32IM firmware (`5G -> hart 1`, `2.4G -> hart 2`, tuned Host Adaptor mesh punt queue, rich `NPU_MIB(0..30)`) behind explicit `gw040ns-accel` opt-in switch + deadman auto-fallback to stock `npu_rv32.bin` | **OFF by default** (stock `npu_rv32.bin` always boots unless explicitly requested for test) | `SV-13` (baseline), `SV-14` | Deadman timer / `gw040ns-accel` revert -> reloads stock `npu_rv32.bin` (or reboot to stock default) |

**Explicitly Excluded (Do Not Implement):** `airoha-cpufreq.c` (BL31 ABI mismatch), `airoha_thermal.c` (keep `402-08`), `airoha_bmt.c` / `mediatek,bmt-v2`, `PCM/ZSI/ISI`, `I2S/an7581-afe`, `I2C Slave`, `UNZIPMEM_SEL`, legacy MIPS regions (`0x1fb90000`, `0x1fa84700`, `0x1fc00000`), deep PSCI CPU power-down, `AArch64` bootloader replacement, and NPU reserved-memory reclaim (unless `SV-15` passes first).

---

## 6. Non-Negotiable Preservation Rules (Every Variant `V1`–`V5`)

Every build and test run **MUST** preserve:
1. **GPON & OMCI Operation:** `omcictl status` remains `state: 5`, `agent-operational: 1`, `bosa-alarms: 0`, `rx-dropped: 0`. Never touch I2C bus 0 (`0x1fbf8000`, EN7571 BoB `lddla@70`), GPON AES (`0x4060..0x4084`), or `QDMA1 RX ring 15`.
2. **Factory Data & Stock Rollback:** Never modify `mtd0` (`bootloader`), `mtd1` (`romfile`), `mtd2` (`tclinux` stock Slot A), `mtd7..9` (`config`/`userdata`/`safedata`), `mtd11..13` (`reservearea`/`bootflag`/`bmt_pool`). Keep On-Die ECC enabled; keep Layout H `ext_data` (`mtd10`) opt-in and non-root so failure never prevents boot.
3. **802.11s Mesh Compatibility:** Never degrade 4-address Wi-Fi mesh connectivity or block host-direct punt fallback. Any NPU/LRO/IFC change must verify mesh frames pass cleanly without silent drops.
4. **Hard Safety Bans:** Never call SMC `0x82000001`, never write `cpu_top` (`0x1efbc800..10`), never write RBUS `TIMEOUT_CFG`/`Block_en`/`Block_Mask`, never assert `"pdma"` reset for TSO v2, never assert global `EN7523_GDMA_RST` with NPU running, never overwrite `0x1fa90030..3c`, never overclock.
5. **Global Abort Rule:** Immediately roll back if `OMCI state != 5`, `bosa-alarms != 0`, `PPE fault != 0`, `npu dead != 0`, `bad_blocks > 0` / `ecc_failures > 0`, SoC temp `> 85°C` sustained, or any kernel `BUG:`/`WARNING:`/`Oops`.

---

## 7. Executable Silicon Validation Backlog (All Remaining Hypotheses)

Every remaining `HYPOTHESIS` and `EXTERNAL-BLOCKER` from DP6–DP7.3 is converted below into a concrete executable task:

| Task ID | Variant | Hypothesis / Gap Being Resolved | Executable Validation Procedure | PASS Criteria | FAIL / Abort & Rollback |
|---|---|---|---|---|---|
| **`SV-01`** | `V1` | Physical Cortex-A53 `VFPv4/NEON` active & `ID_ISAR5` lacks HW AES/SHA/PMULL | Run `gw040ns-crypto-bench --info-only && gw040ns-crypto-bench --seconds 3` | `vfp vfpv3 vfpv4 vfpd32 neon` in `/proc/cpuinfo`; `aes-neonbs`/`aes-arm`/`ghash-ce` `selftest=passed`; OpenSSL KATs `PASS`; throughput > DP5.6 baseline | Missing NEON, `SIGILL`/oops, KAT fail -> `sysupgrade` to `V0` |
| **`SV-02`** | `V1` | Correct PMU DT compatible (`arm,cortex-a53-pmu` / `arm,armv8-pmuv3` vs `arm,cortex-a15-pmu`) & `PPI 7` behavior | Boot `V1`; check `dmesg \| grep -i pmu`; run `perf stat -e cycles,instructions,cache-misses,bus-cycles sleep 5` (idle + speedtest) | Clean probe, realistic monotonic non-zero counts, 0 `PPI 7` IRQ storm | Probe fail, 0 counts, or IRQ storm -> switch compatible or remove `pmu` node |
| **`SV-03`** | `V1` | Exact GW040-NS silicon `pkgid` SKU, boot CPU/RBUS clocks, and DRAMC DDR rate | Read `/sys/kernel/debug/clk/clk_summary`, `airoha-dramc` sysfs/debugfs, and `airoha_get_pkg_id()` log | Matches physical RAM size & boot DDR rate; records exact `EN7523*` SKU and `cpu`/`bus` clocks | Hang/fault -> disable `dramc`/`ddrphy` nodes |
| **`SV-04`** | `V1` (opt) | Confirm stock BL31 IDDQ byte `0xbb` & `-2` return for `0xddddddd1`/`2` (RO probe only) | Optional kernel debug probe calling **ONLY** `smc(0x82000301, 0, 0x100, 0)` (NEVER `0x82000001`!) | Returns non-destructive IDDQ (`0..255`), CPU clock unchanged | Unexpected error -> leave CPUFreq permanently disabled |
| **`SV-05`** | `V1` | Map `RBUS` `DMA_Port0..6` / `Block_Cnt0..6` to masters, check wrap-vs-saturate & `TIMEOUT_STS0/1` | Run 1 Hz RO debugfs capture across 7 isolated workloads (idle, LAN `iperf3`, WAN `pppoe`, Wi-Fi `wifi_up`, Wi-Fi `downstream`, EIP-93 in `V2`, USB/DMA in `V4`) per [DP7.3-RBUS-TELEMETRY.md](DP7.3-RBUS-TELEMETRY.md) §3 | `TIMEOUT_STS0 & 1 == 0`; deterministic per-workload port attribution; rollover/saturation behavior recorded | Any MMIO fault -> remove RO debugfs module |
| **`SV-06`** | `V2` | `airoha_wdt` (`0x1fbf0100`, `nowayout=0`) reliable reset & W1C safety | 1) Pet 5 min via `procd`; 2) Clean magic-close `'V'`; 3) Isolated stop-pet test verifying cold reboot within `~28 s` & clean return to O5 + PPPoE | No spurious reboot when petted; resets cleanly when unpetted and restores O5 | Spurious reset or fails to reset after `35 s` -> disable `watchdog` node |
| **`SV-07`** | `V2` | TRNG (`0x1faa1000`) NP-SCU clock gates (`0x1e4/1e8/1ec`) + `0x804 BIT(1)` quirk + entropy quality | Enable `rng@1faa1000` with `1 s` bounded timeout; read 1 MiB from `/dev/hwrng`; run `rngtest` / byte-entropy check | `1faa1000.rng` in `rng_available`; 0 timeouts; FIPS 140-2 statistical checks PASS | Timeout, stuck `0x00`/`0xff`, or IRQ hang -> revert `rng` to `disabled` |
| **`SV-08`** | `V2` | EIP-93v2 (`0x1fb70000`) silicon rev `0x5d`, endian `0x1cc`, ring offset `0x88`, & throughput vs NEON | RO read `0x1f4/1f8/1fc/1cc`; then `insmod crypto-hw-eip93` + `tcrypt mode=200` + IPsec/OpenVPN CBC-SHA bench vs `V1` NEON | `0x1fc & 0xff == 0x5d`; all KATs PASS; 0 DMA errors; beats NEON on `> 512 B` CBC/HMAC | Rev mismatch, KAT fail, DMA error -> `rmmod crypto-hw-eip93`, keep `disabled` |
| **`SV-09`** | `V3` | HW LRO (`CDM1` LAN-first) CPU savings, OMCI isolation, & SQM interaction | `ethtool -K eth0 gro-hw on`; run LAN TCP v4/v6 `iperf3` + verify `omcictl status` (`state: 5`, `rx-dropped: 0`) + verify SQM off/on delta | Lower CPU/pkt on local LAN TCP; 0 corruption; OMCI untouched | Drops, O5 flap, or corruption -> `ethtool -K eth0 gro-hw off` |
| **`SV-10`** | `V3` | HW TSO v2 (`EN7523_TDMA_RST` `"tdma"`) link-bounce stability & PPPoE compatibility | Enable TSO v2; run LAN & `pppoe-wan` TX `iperf3`; bounce `eth0`/`eth1` link 5× | 0 LAN queue lockups; TX rings drain cleanly; PPPoE TX integrity verified (or cleanly SW-fallback) | LAN hang after link bounce or corrupt TCP -> disable `CONFIG_NET_AIROHA_TSO` |
| **`SV-11`** | `V3` | IFC register state (`0x1fb501f4` vs `0x1fb50200..3c`) & safe control-plane VIP coexistence | RO dump `0x1fb501f4` & `0x1fb50200..3c`; test minimal ARP/DHCP/PPPoE allowlist rule alongside PPE/NPU/OMCI | Hit counter increments cleanly; ARP/DHCP/PPPoE/OMCI/PPE unaffected | Any control-plane drop -> disable IFC custom rules |
| **`SV-12`** | `V4` | GDMA `ch2..ch7` + HSDMA `ch0..ch1` coexistence under active NPU `wifi_up` + RBUS correlation | Verify `ch0/ch1` skipped & global `EN7523_GDMA_RST` skipped; run `dmatest` on GDMA `ch2..7` & HSDMA `ch0..1` during active Wi-Fi speedtest + `SV-05` RBUS capture | `dmatest` 0 errors; `npu dead=0`, `mbox_timeout=0`; `< 5%` Wi-Fi throughput impact | NPU error, corruption, or RBUS stall -> `rmmod airoha-gdma airoha-hsdma` |
| **`SV-13`** | `V0`/`V5` | 802.11s 4-addr Mesh RX bottleneck & BA/WCID sync characterization | 2-node 802.11s mesh UDP/TCP test comparing NPU ON vs NPU OFF while capturing `airoha_npu/status` & `iw station dump` | Quantifies exact fps/loss delta & confirms whether `host_full`/`host_drop` or BA timeout causes cap | N/A (characterization baseline) |
| **`SV-14`** | `V5` | Experimental open RV32IM NPU firmware on MT7916 (ABI + dual-hart + mesh + coexistence) | Staged opt-in bring-up: (1) `force_to_cpu=1` boot & `NPU_MIB` heartbeat; (2) dual-band `wifi_up` + `downstream` + OMCI soak; (3) `SV-13` mesh A/B | 0 `fatal_pc`, 0 `host_drop`, 0 PPE `ty=2` L2B mismatch, upload `>= 308 Mbps`, mesh improved, O5 intact | Deadman auto-revert to stock `npu_rv32.bin` |
| **`SV-15`** | Optional | Verify zero NPU/DMA writes into `12–14 MiB` unreferenced gaps of `0x84000000..0x86e00000` | Fill unreferenced slices with known poison pattern before NPU boot; run heavy `wifi_up` + `downstream` soak; verify 100% poison intact | 0 corrupted bytes across full soak (mandatory prerequisite before ANY reclaim PR) | Any single modified byte -> permanently keep full `39 MiB` reserved |

---

## 8. Complete DP7–DP7.4 Reference Library

- **DP7 (Core Inventory & Ownership):** [DP7-HARDWARE-INVENTORY.md](DP7-HARDWARE-INVENTORY.md), [DP7-REGISTER-MAP.md](DP7-REGISTER-MAP.md), [DP7-RESOURCE-OWNERSHIP.md](DP7-RESOURCE-OWNERSHIP.md), [DP7-DRIVER-PORTING-PLAN.md](DP7-DRIVER-PORTING-PLAN.md), [DP7-SILICON-TEST-PLAN.md](DP7-SILICON-TEST-PLAN.md), [DP7-STOCK-COMPARISON.md](DP7-STOCK-COMPARISON.md), [dp7-hardware-inventory.json](dp7-hardware-inventory.json)
- **DP7.1 (Hidden Engines, IFC, TSO2, LRO, AVS/PMU):** [DP7.1-HIDDEN-ENGINES.md](DP7.1-HIDDEN-ENGINES.md), [DP7.1-IFC-REVERSE.md](DP7.1-IFC-REVERSE.md), [DP7.1-TSO-LRO-REVERSE.md](DP7.1-TSO-LRO-REVERSE.md), [DP7.1-RBUS-GDUMP.md](DP7.1-RBUS-GDUMP.md), [DP7.1-AVS-PMU.md](DP7.1-AVS-PMU.md), [DP7.1-MMIO-COVERAGE.json](DP7.1-MMIO-COVERAGE.json)
- **DP7.2 (Unknown MMIO, BL31 SMC, RBUS, NPU Memory):** [DP7.2-UNKNOWN-MMIO.md](DP7.2-UNKNOWN-MMIO.md), [DP7.2-SMC-INVENTORY.md](DP7.2-SMC-INVENTORY.md), [DP7.2-RBUS-REVERSE.md](DP7.2-RBUS-REVERSE.md), [DP7.2-NPU-MEMORY-MAP.md](DP7.2-NPU-MEMORY-MAP.md), [DP7.2-UNZIPMEM.md](DP7.2-UNZIPMEM.md), [DP7.2-MMIO-COVERAGE.json](DP7.2-MMIO-COVERAGE.json)
- **DP7.3 (NPU MD32RV ISA, Fabric, Datapath, OpenNPU, RBUS Telemetry):** [DP7.3-NPU-ISA.md](DP7.3-NPU-ISA.md), [DP7.3-NPU-INTERNAL-FABRIC.md](DP7.3-NPU-INTERNAL-FABRIC.md), [DP7.3-NPU-DATAPATH.md](DP7.3-NPU-DATAPATH.md), [DP7.3-STOCK-VS-OPENNPU.md](DP7.3-STOCK-VS-OPENNPU.md), [DP7.3-RBUS-TELEMETRY.md](DP7.3-RBUS-TELEMETRY.md), [DP7.3-OPEN-NPU-FEASIBILITY.md](DP7.3-OPEN-NPU-FEASIBILITY.md), [DP7.3-CLAUDE-HANDOFF.md](DP7.3-CLAUDE-HANDOFF.md)
