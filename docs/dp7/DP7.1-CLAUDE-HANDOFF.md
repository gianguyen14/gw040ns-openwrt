# DP7.1 — Handoff to Claude (Hidden Engines & Exhaustive Audit)

Continues from [DP7-CLAUDE-HANDOFF.md](DP7-CLAUDE-HANDOFF.md). Pure static RE & audit complete — zero production edits, zero firmware builds, zero MMIO writes, zero overclock.

---

## 1. Key Actionable Findings (Ordered by Value & Safety)

| Priority | Item | Concrete Action for Claude | Key Gotcha / Gate |
|---|---|---|---|
| **P0** | **TRNG clock gating (`feat/dp6-crypto`)** | Enable/verify NP-SCU clock-gate registers from `airoha-linux` `clk-en7523.c:85-90, 2140-2142`: **`REG_TRNG_BUS_CLK_GAT = 0x1e4` (`BIT(3)`)**, **`REG_TRNG_PER_CLK_GAT_1 = 0x1e8` (`BIT(21)`)**, **`REG_TRNG_PER_CLK_GAT_2 = 0x1ec` (`BIT(0)`)** before flipping `rng@1faa1000` to `"okay"`. | Also bound `airoha-trng.c`'s `BUSY_LOOP_TIMEOUT` (`100000` jiffies → `msecs_to_jiffies(1000)`) and check `BIT(1)` at `0x804` on silicon. |
| **P0** | **HW TSO v2 (`tso2.ko` / `airoha_tso.c`)** | Port opt-in (default OFF) using `PDMA` rings (`0x1fb50800..0x1fb50a28`), MSS in `tcp_hdr(skb)->check`. Keep linear packets & OMCI/OAM on QDMA. | **CRITICAL:** reset MUST use **`EN7523_TDMA_RST` (`"tdma"`)**, **NEVER** `"pdma"` (resets QDMA0/LAN). |
| **P0** | **HW LRO (`lro.c` / `930-45`)** | Reuse existing `EN7523_LRO_EN_MASK` (`24..27`) & `EN7523_LRO_RXQ_MASK` (`0..15`) in `930-45`; CDM1 `0x1fb50480/84/88`, CDM2 `0x1fb51480/84/88`, RX rings 11–14. Gate behind `NETIF_F_GRO_HW`, **LAN-first**. | Do **NOT** enable on GPON WAN until OMCI isolation is verified. Document SQM/CAKE conflict when enabled. |
| **P1** | **IFC (`ifc.ko`)** | Prototype control-plane / ARP VIP steering first (references `airoha-linux` `airoha_eth.c`). Verify BOTH `0x1fb50200..0x1fb5023c` (`ifc.ko`) AND `REG_FE_IFC_PORT_EN = 0x01f4` (`airoha_regs.h:139`). | 36 rules (`LUT0 0..3`, `LUT1 0..31`), 48 fields (`UDF0..15`), 16 actions, 16 hit counters. Keep default OFF until coexistence with PPE/NPU/WED is tested. |
| **P1** | **GDUMP/GDMP (`0x1fbf9000`)** | Already owned by `airoha_eth` (`0x74 = 3`, `PSE_FQ_CFG = 0x500` in `airoha_eth.c:5220-5223` & `930-45`). Optionally add **read-only** debugfs dump of `0x1fbf9000..0x1fbf9084`. | Do **NOT** bind a separate driver or toggle `0x74` at runtime. |
| **P1** | **Cortex-A53 PMU (`PPI 7`)** | Add DT `pmu` node and test `arm,cortex-a53-pmu` / `arm,armv8-pmuv3` vs `arm,cortex-a15-pmu` on **real silicon** (`MIDR 0x410fd034`). | QEMU emulates Cortex-A15 (`0xc0f`), NOT Cortex-A53 (`0xd03`). |
| **P2** | **CPUFreq / BL31 AVS (`0x82000301`)** | Keep **disabled or clamped at `AIROHA_CPU_HW_C` (`1.0 GHz`)** until `airoha_get_pkg_id()` readback confirms SKU (`EN7523DT/DTM/DU/GU/SU`). | **NO overclock.** **NO direct `mcucfg` / `PLLRG_PROTECT` writes** or BL31 `efuse_write_*`. |
| **P2** | **HSDMA / GDMA** | Reserve `GDMA ch0/ch1` (`airoha,npu-gdma`) and skip `EN7523_GDMA_RST` while NPU runs. Use only for large bulk transfers (`>= 4–16 KiB`). | With NEON unlocked (`feat/dp6-crypto`), CPU NEON wins on MTU/crypto-sized copies. |

---

## 2. Hard Do-Not-Touch List & Negative Results (Do Not Waste Time)

1. **RBUS (`0x1fa00000`):** Exact offsets for `BUS_UTIL_CNT`, `TIMEOUT_STS0/1`, and `rdbypass` are still undecoded (`HYPOTHESIS`). **NEVER** write RBUS clock/timeout/bypass registers (immediate APB/PBUS hard hang risk).
2. **Undecoded / alias MMIO pages:** Do NOT touch `0x1e820000..0x1e860000` (BL2 NPU sub-windows), `0x1fb22000`/`0x1fb26000` (DRAMC NAO), `0x1fb90000..0x1fb93fff` (legacy misc), `0x1fc00000..0x1fc077c0` (boot/XIP alias), or `0x1f000000` (noise).
3. **No IEEE 1588 hardware timestamping:** Stock `ptp_*` symbols are PVT/AVS thermal-voltage helpers.
4. **No standalone HW LZMA/GZIP/CRC32/SHA engine:** `UNZIPMEM_SEL` is an SRAM mux (`HYPOTHESIS`); hashing is in EIP-93v2; CRC32 is Cortex-A53 ISA (`HWCAP2_CRC32`).
5. **No verified EN7523 NPU tunnel offload firmware:** `TCSUPPORT_NPU_TUNNEL_OFFLOAD_VAL` is a compile flag only; `npu.ko` exposes Wi-Fi mailboxes only.
6. **Keep `402-08-thermal-airoha-add-en7523-support.patch`**, `On-Die ECC`, `QDMA0 TX ring 6` ownership, and **do NOT** touch `mtd0`, GPON AES (`0x4060..0x4084`), or eFuse writes.
7. **Disk space reminder:** Host had `6.4 GiB` free during DP7.1 audit — ensure `>= 25 GiB` free before running a clean 2-pass `build-private.sh`.

---

## 3. PASS/FAIL Gates & Rollback

Before declaring any DP7.1 feature silicon-verified on GW040-NS:
- `OMCI state == 5`, `bosa-alarms == 0`, `PPE fault == 0`, `npu dead == 0`, zero kernel `BUG:`/`WARNING:`/`Oops`.
- For network engines (`TSO v2`, `HW LRO`, `IFC`): compare throughput + CPU% + retransmits + packet integrity + `wifi_up` + `downstream` + `WED/NPU` coexistence, with opt-in default OFF and immediate software fallback toggle.
- Rollback immediately on any fault, OMCI drop, or regression.

---

## 4. DP7.1 Deliverables Index

- [DP7.1-HIDDEN-ENGINES.md](DP7.1-HIDDEN-ENGINES.md) — P2 exhaustive checklist, negative results, newly discovered 4 KiB MMIO pages
- [DP7.1-IFC-REVERSE.md](DP7.1-IFC-REVERSE.md) — `ifc.ko` FE register map (`0x1fb50200..0x1fb5023c`), LUT0/LUT1, UDF0..15, actions, hit counters
- [DP7.1-TSO-LRO-REVERSE.md](DP7.1-TSO-LRO-REVERSE.md) — `tso2.ko` (`EN7523_TDMA_RST`), `lro_lan/wan.ko` (CDM1/2, rings 11–14), full pipeline matrix
- [DP7.1-RBUS-GDUMP.md](DP7.1-RBUS-GDUMP.md) — `RBUS` (`0x1fa00000`), `GDUMP/GDMP` (`0x1fbf9000`), SRAM & 39 MiB NPU reserved DRAM audit
- [DP7.1-AVS-PMU.md](DP7.1-AVS-PMU.md) — `CpuPower.ko`, BL31 AVS SMC ABI (`0x82000301`), PLL/SKU limits, HSDMA/GDMA vs NEON, Cortex-A53 PMU
- [DP7.1-MMIO-COVERAGE.json](DP7.1-MMIO-COVERAGE.json) — machine-readable MMIO coverage matrix (38 scanned 4 KiB pages + stock DTS + reserved DRAM)
- [DP7.1-CLAUDE-HANDOFF.md](DP7.1-CLAUDE-HANDOFF.md) — this handoff document
