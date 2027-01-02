# DP7.1 — RBUS, GDUMP (GDMP), SRAM, and Reserved Memory Audit

Pure static RE & source cross-check (zero production edits, zero MMIO writes).

---

## 1. RBUS (`0x1fa00000`, size `0x1000`, `econet,ecnt-rbus`)

Confirmed stock evidence (`STOCK-VERIFIED`):
- **DT node (`G040E5` & `42X6`):** `rbus@1fa00000 { compatible = "econet,ecnt-rbus"; reg = <0x1fa00000 0x1000>; };`
- **Bootloader (`mtd0.bin`, `BL2` @ `0x1b055`):**
  `status(TIMEOUT_STS0) = %x ; errAddr(TIMEOUT_STS1) = %x` — confirms hardware **bus-timeout status & faulting address latch registers** exist on EN7523!
- **Stock kernel exported symbols (`g040e5_kernel.bin`):**
  - Bus utilization monitor: `ENABLE_BUS_UTIL`, `DISABLE_BUS_UTIL`, `IS_BUS_UTIL_DONE`, `GET_BUS_UTIL_CNT`
  - Read-bypass / write-through optimization: `ecnt_enable_rdbypass`, `ecnt_disable_rdbypass`, `ecnt_enable_rd_bypass_wt`, `ecnt_get_rdbypass_cfg`, `ecnt_get_rdbypass_cnt`, `ecnt_get_rdbypass_mask`, `ecnt_set_rdbypass_mask`
  - Clock control: `get_rbus_clk`, `set_rbus_clk`
  - NPU decoder: `enable_npu_rbus_decoder`
- **Status in `airoha-linux` (`264e0299`):** **No RBUS driver exists.** `0x1fa00000` is referenced only indirectly via WED/WDMA offset base.
- **Gap / Exact offsets:** `TIMEOUT_STS0/1`, `BUS_UTIL_CNT`, and `rdbypass` offsets inside `0x1fa00000..0x1fa00fff` are **not** present as literal constants in `g040e5_kernel.bin` (loaded via DT `rbus` base + offset helpers). Classified **`HYPOTHESIS`** pending full ARM32 disassembly of `GET_BUS_UTIL_CNT` & `ecnt_enable_rdbypass` (or read-only silicon dump).
- **Caution:** **NEVER** write `rbus` clock, timeout, or `rdbypass` registers on production hardware without exact spec — a bad RBUS write can cause an immediate APB/PBUS hard hang (requiring power-cycle!).

---

## 2. GDUMP / GDMP (`0x1fbf9000`, size `0x84` stock / `0x1000` OpenWrt)

**Mystery resolved (`SOURCE-VERIFIED` + `STOCK-VERIFIED`):**
- Stock DTS declares `gdump@1fbf9000 { compatible = "econet,ecnt-gdump"; reg = <0x1fbf9000 0x84>; };` with kernel exports `gdump_cfg_dump`, `gdump_mode_sel`, `gdump_get_mode_sel`.
- **In `airoha-linux` and GW040-NS `930-45` (`airoha_eth.c:5220-5223`):**
  ```c
  /* Only EN7523 and AN7552 extend the PSE pool with GDMP SRAM. */
  if (airoha_is(eth, 7523, 7552)) {
      airoha_wr(eth->gdmp_regs, 0x74, 3);
      airoha_fe_wr(eth, PSE_FQ_CFG(eth), 0x500);
  }
  ```
- **Ownership:** **`airoha_eth` exclusively owns `0x1fbf9000` (`"gdmp"` reg + `EN7523_GDMP_RST`).**
- **Practical use:**
  1. Already actively extending the FE PSE free-queue pool (`0x74 = 3`, `PSE_FQ_CFG = 0x500`) on EN7523!
  2. Read-only debugfs dump of `0x1fbf9000..0x1fbf9084` can assist datapath diagnostics without touching `0x74`. Do **NOT** bind a separate driver or toggle `0x74` at runtime.

---

## 3. Complete SRAM & Reserved Memory Inventory

| Range | Size | Type | Owner / Status | Evidence |
|---|---|---|---|---|
| `0x1fa40000` | `0x8000` (32 KiB) | On-chip SRAM | Stock `econet,ecnt-sram[0]`; unassigned in ARM OpenWrt (`HYPOTHESIS`: legacy GDMP/packet/boot SRAM) | STOCK-VERIFIED, HYPOTHESIS |
| `0x08000000` | `0x40000` (256 KiB) | On-chip SRAM | Stock `econet,ecnt-sram[1]`; owner unknown (possible L2/boot/secure) | STOCK-VERIFIED, HYPOTHESIS |
| `0x1efc0000` | `0x40000` (256 KiB) | On-chip SRAM | Stock `econet,ecnt-sram[2]`; appears in `g040e5_kernel` literal pool (`0x68d356`) | STOCK-VERIFIED, HYPOTHESIS |
| `0x1e880000` | `0x40000` (256 KiB) | On-chip SRAM | Stock `econet,ecnt-sram[3]`; adjacent to `npu@1e800000` — **do NOT allocate to CPU** | STOCK-VERIFIED, HYPOTHESIS |
| `0x1fbe3000` | `0x200` (512 B) | On-chip SRAM | Stock `econet,ecnt-sram[4]`; adjacent to `i2c_slave@1fbe3300` | STOCK-VERIFIED, HYPOTHESIS |
| `0x80000000` | `0x40000` (256 KiB) | DRAM `no-map` | **BL31 TF-A / PSCI** (stock DTS `atf-reserved-memory`) | STOCK-VERIFIED |
| `0x84000000` | `0xa00000` (10 MiB; stock `0x100000`) | DRAM `no-map` | **NPU binary** (`npu_rv32.bin`) | SILICON-VERIFIED |
| `0x84b00000` | `0x100000` (1 MiB) | DRAM `no-map` | **NPU flag** (OpenWrt `en7523.dtsi`) | SOURCE-VERIFIED |
| `0x85000000` | `0x1a00000` (26 MiB) | DRAM `no-map` | **NPU packet pool** | SOURCE-VERIFIED |
| `0x86b00000` | `0x100000` (1 MiB) | DRAM `no-map` | **NPU phyaddr** | SOURCE-VERIFIED |
| `0x86d00000` | `0x100000` (1 MiB) | DRAM `no-map` | **NPU rxdesc** | SOURCE-VERIFIED |

**Critical observation:** OpenWrt currently reserves **39 MiB** of DRAM (`0x84000000..0x86e00000`, with small gaps `0x84a00000..0x84afffff`, `0x84c00000..0x84ffffff`, `0x86a00000..0x86afffff`, `0x86c00000..0x86cfffff`) for NPU even when NPU is off — trimming is **not** recommended while `wifi_up`/NPU is in active use, because `npu_rv32.bin` expects those fixed physical addresses.
