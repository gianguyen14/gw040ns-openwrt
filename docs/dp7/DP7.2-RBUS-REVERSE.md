# DP7.2 — RBUS (`0x1fa00000`) & `cpu_top` (`0x1efbc800`) Reverse Engineering

Pure static disassembly of:
- `g040e5_kernel.bin` (`VA = file_off + 0xc0088000`):
  - `ecnt-rbus` driver (`0xc00a65e4..0xc00a68f0`, global `0xc0792c50`, DT node `rbus@1fa00000`, `size 0x1000`)
  - `ecnt-cpu_top` driver (`0xc00a91b0..0xc00a95d4`, global `0xc0792e74`, DT node `cpu_top@1efb0000`, `reg = <0x1efbc800 0x10>`)
  - `ecnt-scu` RBUS clock helpers (`get_rbus_clk` @ `0xc00a2a84`, `set_rbus_clk` @ `0xc00a2aa0`)
  - `enable_npu_rbus_decoder` (`0xc00a7d58`, global `0xc0792c54`)
- `mtd0.bin` (`BL2`, `VA = 0x08000000 + file_off - 0xc00`):
  - RBUS timeout check & print (`0x08002d84..0x08002db0`, file `0x3984..0x39b0`)
  - RBUS block-DMA init (`0x08003028..0x08003040`, file `0x3c28..0x3c40`)

---

## 1. Complete Decoded `RBUS` Register Map (`0x1fa00000`, `STOCK-VERIFIED`)

33 registers decoded with exact offsets and vendor names extracted from `show_block_dbg_regs` (`0xc00a6788`, string pointer table at `0xc059303c`):

### A. Bus Utilization Performance Counters (`+0x0a0..+0x0b0`)

| Offset | Physical | Register | Exact Disassembled Access (`g040e5_kernel.bin`) |
|---|---|---|---|
| `+0x0a0` | `0x1fa000a0` | `BUS_UTIL_CTRL` | `ENABLE_BUS_UTIL` (`0xc00a665c`) writes **`1`**; `DISABLE_BUS_UTIL` (`0xc00a6684`) writes **`2`** |
| `+0x0a4` | `0x1fa000a4` | `BUS_UTIL_DONE` | `IS_BUS_UTIL_DONE` (`0xc00a65e4`) reads `reg & 1` (`BIT(0)`) |
| `+0x0a8` | `0x1fa000a8` | `BUS_UTIL_CNT0` | `GET_BUS_UTIL_CNT(u32 *c0, u32 *c1)` (`0xc00a6604`) stores `*(base + 0xa8)` to `*c0` |
| `+0x0b0` | `0x1fa000b0` | `BUS_UTIL_CNT1` | `GET_BUS_UTIL_CNT(u32 *c0, u32 *c1)` (`0xc00a6604`) stores `*(base + 0xb0)` to `*c1` |

*Gap noted honestly:* `g040e5_kernel.bin` has **0 callers** of `ENABLE_BUS_UTIL`/`GET_BUS_UTIL_CNT` and does not specify the exact clock domain or numerator/denominator ratio between `CNT0` (`+0xa8`) and `CNT1` (`+0xb0`) (e.g., busy cycles vs total cycles or read vs write beats). Classifying counter units as `HYPOTHESIS` until a read-only silicon comparison (idle vs heavy traffic) verifies whether `CNT0/CNT1` tracks bus busy/total cycles!

### B. Hardware RBUS Timeout Monitor (`+0x0d0..+0x0e0`)

| Offset | Physical | Register | Exact Disassembled Access (`BL2` + `g040e5_kernel.bin`) |
|---|---|---|---|
| `+0x0d0` | `0x1fa000d0` | **`TIMEOUT_STS0`** | **BL2 (`file 0x3986..0x39aa`):** checks **`BIT(0)`** (`lsls r3, r3, #31; bpl`), prints `status(TIMEOUT_STS0) = %x ; errAddr(TIMEOUT_STS1) = %x`, then clears by writing `0`. **Kernel probe (`0xc00a68b8..0xc00a68c0`):** writes **`0x80000000`** (`BIT(31)` = timeout monitor enable!). |
| `+0x0d4` | `0x1fa000d4` | **`TIMEOUT_STS1`** | **BL2 (`file 0x398e..0x39aa`):** holds faulting bus address (`errAddr`) latched when an RBUS slave stalls/times out! Cleared by writing `0`. |
| `+0x0d8` | `0x1fa000d8` | `TIMEOUT_CFG0` (command/read timer) | **Kernel probe (`0xc00a6874..0xc00a6880`):** writes **`0x0214cccc`** |
| `+0x0dc` | `0x1fa000dc` | `TIMEOUT_CFG1` (write timer) | **Kernel probe (`0xc00a688c..0xc00a6894`):** writes **`0x0214cccc`** |
| `+0x0e0` | `0x1fa000e0` | `TIMEOUT_CFG2` (response timer) | **Kernel probe (`0xc00a68a0..0xc00a68a8`):** writes **`0x0214cccc`** |

> **Major Diagnostic Insight:** `TIMEOUT_STS0` (`0x1fa000d0`) and `TIMEOUT_STS1` (`0x1fa000d4`) **survive warm reboot** (BL2 checks them on next boot and prints `ERROR !!! Rbus timeout happended before !!!`)! Even better: **reading `0x1fa000d0` and `0x1fa000d4` in Linux is 100% read-only** and can diagnose post-mortem MMIO bus stalls on EN7523!

### C. DMA Write-Buffer / Block-DMA Coherency & Port Diagnostics (`+0x0ec..+0x14c`)

All 25 names verified directly from `show_block_dbg_regs` (`0xc00a6788`, string array `0xc059303c`):

| Offset | Physical | Vendor Name | Exact Disassembled Access |
|---|---|---|---|
| `+0x0ec` | `0x1fa000ec` | `Block_en` | `enable_block_dma_mechanism(en)` (`0xc00a66ac`): sets/clears `BIT(0)`. BL2 (`file 0x3c28..0x3c36`) disables (`0`), programs `Block_Mask`, then enables (`1`). |
| `+0x0f0` | `0x1fa000f0` | `Block_Mask` | `get_block_dma_mask` (`0xc00a6638`) reads; `set_block_dma_mask(m)` (`0xc00a66ec`) writes **`~m`**! BL2 writes **`~0x7f`** (`0xffffff80`, enabling block-DMA tracking on all **7** DMA ports `0..6`!). |
| `+0x0f4..+0x10c` | `0x1fa000f4..0x1fa0010c` | `Block_Cnt0` .. `Block_Cnt6` | **7 per-DMA-port stall/block counters!** `get_block_dma_counter(0..5)` (`0xc00a673c`) reads `*(base + 0xf4 + cnt_no*4)`. |
| `+0x110..+0x12c` | `0x1fa00110..0x1fa0012c` | `WtBuff0` .. `WtBuff7` | 8 write-buffer diagnostic entries (dumped read-only by `show_block_dbg_regs`). |
| `+0x130` | `0x1fa00130` | `WB_ValidBits` | Write-buffer valid bitmask. |
| `+0x134..+0x14c` | `0x1fa00134..0x1fa0014c` | `DMA_Port0` .. `DMA_Port6` | **7 DMA master port debug registers** (corresponding to the 7 bits `0x7f` in `Block_Mask` and `Block_Cnt0..6`). |

---

## 2. `cpu_top` (`0x1efbc800`, `econet,ecnt-cpu_top`) — Read-Bypass & RBUS-Pending (`STOCK-VERIFIED`)

Previously misidentified in DP7.1 as `avs_aux`. Stock DTB (`fdt@1.bin`) declares `cpu_top@1efb0000 { compatible = "econet,ecnt-cpu_top"; reg = <0x1efbc800 0x10>; };`, and `g040e5_kernel.bin` (`0xc00a91b0..0xc00a95d4`, global `0xc0792e74`) maps:

| Offset | Physical | Function(s) | Bitfield Semantics |
|---|---|---|---|
| `+0x00` | `0x1efbc800` | `enable_bufferable` (`0xc00a924c`), `enable_rbus_pending` (`0xc00a928c`), `is_rbus_pending_enabled` (`0xc00a9204`), `set_rbus_pending_addr` (`0xc00a9304`) | **`BIT(0)`** = bufferable write enable; **`BIT(1)`** = RBUS pending enable; **`BITS[9:2]`** = pending address `[31:24]` |
| `+0x04` | `0x1efbc804` | `ecnt_get_rdbypass_cfg` (`0xc00a91b0`), `ecnt_enable/disable_rdbypass` (`0xc00a95a0/ac`), `ecnt_set_cmd_fifo` (`0xc00a95c8`), `ecnt_set_rcmd_fifo` (`0xc00a95b8`), `ecnt_enable_rd_bypass_wt` (`0xc00a9530`) | **`BIT(0)`** = read-bypass enable; **`BITS[4:1]`** = `cmd_fifo` (`0..15`); **`BITS[7:5]`** = `rcmd_fifo` (`0..7`) |
| `+0x08` | `0x1efbc808` | `ecnt_get/set_rdbypass_mask` (`0xc00a91cc`/`0xc00a9224`) | 32-bit read-bypass address mask |
| `+0x0c` | `0x1efbc80c` | `ecnt_get_rdbypass_cnt` (`0xc00a91e8`) | **Read-bypass hit counter (read-only telemetry!)** |
| `+0x10` | `0x1efbc810` | `set_rbus_pending_cnt` (`0xc00a92cc`) | Pending transaction threshold *(note: stock DTB `reg` size is `0x10`, so `+0x10` sits immediately at the end of the 16 B window!)* |

Also verified:
- **`get_rbus_clk` / `set_rbus_clk`** (`0xc00a2a84`/`0xc00a2aa0`) read/write **`scu_dev->reg[2] + 0x08` = `0x1fa2ff38`** (`0x1fa2ff30 + 0x08`).
- **`enable_npu_rbus_decoder(en)`** (`0xc00a7d58`): gated on `get_l2c_sram_size() == 0x20000`, toggles **`BIT(0)` at `npu_reg[1] + 0x30f200` (`0x1e900000 + 0x30f200 = 0x1ec0f200`)**!

---

## 3. Contention Measurement Capability & Safety Assessment

| Metric | Can EN7523 Measure It? | Register(s) | Safety / Caveats |
|---|---|---|---|
| **Aggregate RBUS utilization** | **Yes (coarse)** | `0x1fa000a0` (`1`=start, `2`=stop), `0x1fa000a4` (done), `0x1fa000a8` / `0x1fa000b0` (`CNT0`/`CNT1`) | Requires writing `+0xa0` (`1`/`2`); exact counter units (`CNT0` vs `CNT1`) need silicon calibration (`HYPOTHESIS`). |
| **Per-DMA-port contention / stalls (7 DMA masters)** | **Yes — 100% READ-ONLY!** | `0x1fa000f4..0x1fa0010c` (`Block_Cnt0..6`) and `0x1fa00134..0x1fa0014c` (`DMA_Port0..6`) | BL2 already enables `Block_en = 1` & `Block_Mask = ~0x7f` at boot! **Exact mapping of which peripheral (QDMA0, QDMA1, NPU, WED, GDMA, HSDMA, EIP-93) owns port `0..6` is NOT in stock strings** (`HYPOTHESIS` — can be empirically identified on silicon by running 1 engine at a time while reading `Block_Cnt0..6`!). |
| **Post-mortem / live RBUS timeout fault address** | **Yes — 100% READ-ONLY!** | `0x1fa000d0` (`TIMEOUT_STS0`), `0x1fa000d4` (`TIMEOUT_STS1`) | Zero risk to read; do NOT blindly clear or change `0xd8..0xe0` (`0x0214cccc`) unless implementing a dedicated timeout driver. |
| **CPU read-bypass hit telemetry** | **Yes — 100% READ-ONLY!** | `0x1efbc80c` (`rdbypass_cnt`), `0x1efbc804` (`rdbypass_cfg`) | **NEVER write** `0x1efbc800`/`0x1efbc804`/`0x1efbc808` (`enable_bufferable`/`rdbypass`/`rbus_pending`) without full coherency validation — misconfiguring CPU-to-RBUS ordering can corrupt DMA or hang the bus! |
