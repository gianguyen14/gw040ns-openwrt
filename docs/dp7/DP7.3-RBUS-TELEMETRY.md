# DP7.3 — RBUS (`0x1fa00000`) & `cpu_top` (`0x1efbc800`) Performance Telemetry Specification

Continues from [DP7.2-RBUS-REVERSE.md](DP7.2-RBUS-REVERSE.md) and [DP7.1-RBUS-GDUMP.md](DP7.1-RBUS-GDUMP.md).
This document defines the exact counter widths, rollover arithmetic, read-only vs side-effectful register boundaries, empirical silicon master-mapping plan, and multi-subsystem contention correlation protocol for Claude's future read-only telemetry implementation.

**Scope constraint:** Static analysis and protocol design only. No MMIO registers were written or probed on silicon during DP7.3.

---

## 1. Register Safety Classification (`STOCK-VERIFIED`)

All 33 `RBUS` registers (`0x1fa00000..0x1fa0014c`) and 5 `cpu_top` registers (`0x1efbc800..0x1efbc810`) were verified from `g040e5_kernel.bin` (`0xc00a65e4..0xc00a68f0`, `0xc00a91b0..0xc00a95d4`) and `mtd0.bin` (`BL2` `0x3984..0x3c40`).

### A. 100% Safe Read-Only Telemetry Allowlist (Zero Side Effects Observed)

Reading these registers in `show_block_dbg_regs` (`0xc00a6788`), `get_block_dma_counter` (`0xc00a673c`), `ecnt_get_rdbypass_cnt` (`0xc00a91e8`), and `BL2` (`0x3984`) does **not** clear latches, alter bus arbitration, or mutate state machines:

| Physical Address | Register | Width | Active at Boot? | Reset / Clear Semantics | Evidence |
|---|---|---|---|---|---|
| `0x1fa000d0` | `TIMEOUT_STS0` | 32-bit | Yes (`BIT(31)` enabled by stock probe; latched `BIT(0)` survives warm reboot) | **Write-0-to-clear (`W0C`) only** — reading is non-destructive (`BL2` reads, prints, then explicitly writes `0`) | `STOCK-VERIFIED` |
| `0x1fa000d4` | `TIMEOUT_STS1` | 32-bit | Yes (holds faulting `errAddr`) | **Write-0-to-clear (`W0C`) only** — reading is non-destructive | `STOCK-VERIFIED` |
| `0x1fa000ec` | `Block_en` | 32-bit (`BIT(0)`) | **Yes** (`BL2` sets `1` at `file 0x3c36`) | Read-only status check (`1` = enabled) | `STOCK-VERIFIED` |
| `0x1fa000f0` | `Block_Mask` | 32-bit | **Yes** (`BL2` writes `~0x7f = 0xffffff80`, unmasking all 7 DMA ports `0..6`) | Read-only status check (`0` bit = port unmasked/tracked) | `STOCK-VERIFIED` |
| `0x1fa000f4..0x1fa0010c` | `Block_Cnt0..6` | 7 × 32-bit unsigned | **Yes** (counting continuously once `Block_en=1`) | Free-running 32-bit saturating or wrap-around counters (see §2) | `STOCK-VERIFIED` |
| `0x1fa00110..0x1fa0012c` | `WtBuff0..7` | 8 × 32-bit | Yes | Live write-buffer snapshot entries | `STOCK-VERIFIED` |
| `0x1fa00130` | `WB_ValidBits` | 32-bit | Yes | Live write-buffer occupancy bitmask | `STOCK-VERIFIED` |
| `0x1fa00134..0x1fa0014c` | `DMA_Port0..6` | 7 × 32-bit | Yes | Live per-DMA-port status/debug word | `STOCK-VERIFIED` |
| `0x1efbc804` | `rdbypass_cfg` | 32-bit | Yes (boot default) | Read-only config inspection (`BIT(0)` en, `[4:1]` cmd_fifo, `[7:5]` rcmd_fifo) | `STOCK-VERIFIED` |
| `0x1efbc808` | `rdbypass_mask` | 32-bit | Yes (boot default) | Read-only 32-bit address mask inspection | `STOCK-VERIFIED` |
| `0x1efbc80c` | `rdbypass_cnt` | 32-bit unsigned | Yes (if `rdbypass_cfg.BIT(0)=1`) | Free-running read-bypass hit counter (`ecnt_get_rdbypass_cnt`) | `STOCK-VERIFIED` |
| `0x1fa2ff38` | `SCU_RBUS_CLK` | 32-bit | Yes | Read-only RBUS clock divider (`get_rbus_clk` @ `0xc00a2a84`) | `STOCK-VERIFIED` |

### B. Side-Effectful / State-Mutating Registers (EXCLUDED from Read-Only Telemetry)

| Physical Address | Register | Why Excluded / Hazard | Policy |
|---|---|---|---|
| `0x1fa000a0` | `BUS_UTIL_CTRL` | Writing `1` starts and `2` stops a hardware measurement FSM (`ENABLE_BUS_UTIL` / `DISABLE_BUS_UTIL`); mutates hardware state | **NOT in default RO allowlist.** Opt-in lab test only after confirming `0x1fa000a4`/`a8`/`b0` idle behavior. |
| `0x1fa000a4..0x1fa000b0` | `BUS_UTIL_DONE`, `BUS_UTIL_CNT0`, `BUS_UTIL_CNT1` | Safe to read, but values are static/meaningless unless `0x1fa000a0` FSM is triggered; exact units (`CNT0` vs `CNT1`) are `HYPOTHESIS` | Read passively first; do not write `0x1fa000a0` automatically. |
| `0x1fa000d8..0x1fa000e0` | `TIMEOUT_CFG0..2` | Controls hardware RBUS timeout thresholds (stock writes `0x0214cccc`); misprogramming can cause false bus aborts or disable timeout recovery | **DO NOT WRITE** unless implementing a validated timeout-recovery driver. |
| `0x1fa000ec`, `0x1fa000f0` (writes) | `Block_en`, `Block_Mask` | Modifies DMA write-buffer/block coherency tracking (`BL2` already configures `1` and `~0x7f`) | **DO NOT WRITE** in telemetry tools. |
| `0x1efbc800` | `cpu_top_ctrl` (`bufferable` / `rbus_pending`) | Controls CPU-to-RBUS write buffering and pending transaction barriers — **high risk of DMA incoherency or bus hang** | **FORBIDDEN TO WRITE.** |
| `0x1efbc804`, `0x1efbc808`, `0x1efbc810` (writes) | `rdbypass_cfg`, `rdbypass_mask`, `rbus_pending_cnt` | Mutates CPU read-bypass FIFO depth and address window (also `+0x10` sits outside stock DTB `reg` length `0x10`) | **FORBIDDEN TO WRITE.** |

---

## 2. Counter Widths, Rollover Handling & Sampling Requirements

1. **Counter Widths (`STOCK-VERIFIED`):**
   - `Block_Cnt0..6` (`0x1fa000f4..0x1fa0010c`), `rdbypass_cnt` (`0x1efbc80c`), `BUS_UTIL_CNT0` (`0x1fa000a8`), and `BUS_UTIL_CNT1` (`0x1fa000b0`) are all accessed via single 32-bit `ldr`/`readl` instructions (`u32`). No upper-32-bit extension registers exist in the `ecnt-rbus` or `ecnt-cpu_top` drivers.
2. **Rollover & Saturation Handling (`SOURCE-VERIFIED` requirement, `HYPOTHESIS` wrap vs saturate):**
   - Stock `g040e5_kernel.bin` never documents whether `Block_Cnt0..6` and `rdbypass_cnt` wrap modulo $2^{32}$ or saturate at `0xffffffff` (`HYPOTHESIS` — verifiable in a 10-second silicon observation under load).
   - **Required telemetry delta calculation:**
     - If `after == 0xffffffff && before == 0xffffffff`: flag `SATURATED` (do not report `delta = 0` as idle!).
     - Otherwise compute unsigned 32-bit modulo delta: `u32 delta = (u32)(after - before);`.
3. **Sampling Interval & Clock Domain:**
   - **Maximum safe sampling period:** At an RBUS clock of ~`200–250 MHz` (`HYPOTHESIS`, readable from `0x1fa2ff38` + SCU clock table), a worst-case 1-increment-per-cycle 32-bit counter wraps in `~17.1 seconds` (`2^32 / 250e6 = 17.18 s`).
   - **Recommended polling cadence:** **`1.0 s` (`1000 ms`)** fixed interval via monotonic timer (`CLOCK_MONOTONIC`) for `Block_Cnt0..6` and `rdbypass_cnt`, guaranteeing at most ~6% of 32-bit range per tick (zero double-wrap ambiguity).
   - **Snapshot atomicity:** Read all 7 `Block_Cnt0..6` registers plus `WB_ValidBits` and `rdbypass_cnt` in a tight kernel loop (`< 2 us`) inside a single `debugfs` `seq_file` read (`readl_relaxed` + `rmb()`), reporting raw 32-bit values and a `ktime_get_ns()` timestamp so userspace computes exact `delta / dt_ns`.
4. **Unresolved `BUS_UTIL_CNT0/1` Semantics (`HYPOTHESIS`):**
   - Stock `g040e5_kernel.bin` exports `ENABLE_BUS_UTIL` (`+0xa0 = 1`), `DISABLE_BUS_UTIL` (`+0xa0 = 2`), `IS_BUS_UTIL_DONE` (`+0xa4 & 1`), and `GET_BUS_UTIL_CNT(&c0, &c1)` (`+0xa8`, `+0xb0`), with **0 callers**.
   - **Open questions (cannot be resolved statically):**
     1. Does `BUS_UTIL_CNT0` count busy cycles and `BUS_UTIL_CNT1` count total cycles (or read vs write beats)?
     2. Does `IS_BUS_UTIL_DONE` assert automatically after a fixed hardware window, or only after `DISABLE_BUS_UTIL` writes `2`?
   - **Safe calibration method (opt-in lab test, NOT default):** Measure `1 s` idle vs `1 s` heavy LAN iperf; if `CNT1` scales linearly with wall-clock time (`~f_rbus * dt`) while `CNT0` scales with traffic, `utilization = CNT0 / CNT1`.

---

## 3. Empirical `DMA_Port0..6` / `Block_Cnt0..6` Master Identification Plan (100% Read-Only on Silicon)

Because stock binary strings do **not** map port indices `0..6` to specific DMA masters (`HYPOTHESIS`), Claude/tester can resolve all 7 ports cleanly on GW040-NS silicon using **100% read-only** reads of `0x1fa000f4..0x1fa0010c` and `0x1fa00134..0x1fa0014c`:

| Step | Isolated Workload (1 Engine Active at a Time) | Expected Active Master(s) | Verification Criterion |
|---|---|---|---|
| **0. Baseline** | Idle modem (Wi-Fi quiet, no LAN/WAN traffic, `hw_offload` off) | Background OMCI / timer noise only | Record 10 s baseline `delta/s` for `Block_Cnt0..6` & `DMA_Port0..6` |
| **1. LAN QDMA0** | Wired LAN PC <-> Modem local `iperf3` (`eth0`, HW offload off) | **QDMA0** (FE LAN) | Dominant rising port(s) identify QDMA0 |
| **2. WAN QDMA1** | Modem <-> Internet `iperf3`/curl over `pppoe-wan` (`eth1`, LAN/Wi-Fi idle) | **QDMA1** (GPON WAN) | New rising port vs Step 1 identifies QDMA1 |
| **3. Wi-Fi Upload (NPU)** | 5 GHz Wi-Fi client -> Modem local `iperf3` (with `npu on`, `wifi_up off` then `on`) | **MT7916 PCIe + NPU + GDMA0** | Compare delta with/without `wifi_up` to separate PCIe/NPU/QDMA0 |
| **4. Wi-Fi Download (WED)** | WAN -> 5 GHz Wi-Fi download with `downstream on` (`wed` + `wdma`) | **WED0/1 + WDMA0/1 + PCIe** | New rising port vs Steps 1–3 identifies WED/WDMA |
| **5. Crypto (EIP-93)** | Local `tcrypt` / `cryptodev` AES-CBC/GCM bench (network idle) | **EIP-93v2** (`0x1fb70000`) | Isolated single-port spike identifies EIP-93 |
| **6. HSDMA / GDMA** | Local `dmatest` on reserved non-NPU GDMA ch2 or HSDMA ch0 (future DP7.1 driver) | **GDMA** / **HSDMA** | Isolated spike identifies GDMA / HSDMA |
| **7. USB (if connected)** | Local `dd` read/write on USB storage (network idle) | **xHCI USB** | Isolated spike identifies USB DMA |

*Note:* If multiple peripherals share one RBUS bridge port (e.g., FE `QDMA0 + QDMA1 + PPE` behind a single FE AXI/RBUS master), Steps 1–2 will immediately reveal the shared port instead of guessing!

---

## 4. Multi-Subsystem Contention Correlation Architecture

To correlate CPU stalls, bus contention, DRAM saturation, and accelerator throughput during DP5/DP6/DP7.1 silicon benchmarks, a read-only `debugfs` file (e.g. `/sys/kernel/debug/airoha_rbus/telemetry`, read-only `0400`) paired with a 1 Hz userspace logger should capture a synchronized snapshot across all 6 subsystems:

| Subsystem | Source | Key Metrics Captured per 1 s Tick | Correlation Signal |
|---|---|---|---|
| **1. Cortex-A53 PMU** | `perf stat -I 1000` (once DT `arm,cortex-a53-pmu` PPIs are enabled; see [DP7.1-AVS-PMU.md](DP7.1-AVS-PMU.md)) | `cycles`, `instructions` (IPC), `bus-cycles`, `bus-access`, `cache-misses`, `L2D_cache_refill` | Detects CPU memory-stall vs compute-bound execution |
| **2. RBUS Telemetry** | Read-only `/sys/kernel/debug/airoha_rbus/telemetry` (`0x1fa000d0..0x1fa0014c`) | `Block_Cnt0..6` delta/s, `WB_ValidBits`, `DMA_Port0..6`, `TIMEOUT_STS0/1` | Identifies which DMA port stalls RBUS & flags any latched timeout `errAddr` |
| **3. `cpu_top` Telemetry** | Same RO debugfs (`0x1efbc804..0x1efbc80c`) | `rdbypass_cnt` delta/s, `rdbypass_cfg` | Measures CPU read-bypass effectiveness under load |
| **4. DRAMC / DDRPHY** | Read-only `0x1fb24000` / `0x1fb28000` (`airoha-dramc`) | Static DDR frequency/timing verification (1-time at start of run) | Confirms theoretical DRAM bandwidth ceiling |
| **5. PPE & NPU** | `/sys/kernel/debug/ppe/en7523_accel`, `/sys/kernel/debug/airoha_npu/status` | `bound`, `bound_wifi_upstream`, `bound_gpon_downstream`, `table_switches`, `busy_wait_max_ms`, `band1_rx_packets`, `band1_foe_valid` | Verifies hardware fast-path ratio vs CPU fallback |
| **6. QDMA / GPON** | `ethtool -S eth1`, `/proc/net/dev` | `hw_tx_ok_pkts`, `xpon_tx_qdma_enq`, `xpon_tx_bql_stop`, `xpon_tx_ring_high_watermark` | Detects QDMA1 TX ring pressure vs RBUS stalls |

### Diagnostic Signatures Expected in Correlated Traces

- **RBUS DMA Contention:** High `Block_Cnt[i]` delta/s + rising `bus-cycles` + dropping CPU IPC while CPU utilization < 100%.
- **PPE Busy / Quiesce Stall:** Rising `busy_wait_max_ms` or `table_switches` coinciding with `TIMEOUT_STS0` check (`0x0` expected) and `xpon_tx_bql_stop` burst.
- **CPU-Bound Soft Path (e.g., WireGuard/Mesh):** High CPU `cycles`, normal IPC, low `Block_Cnt` deltas, high `xpon_tx_qdma_enq` relative to `hw_tx_ok_pkts`.
- **Post-Mortem MMIO Hang:** `TIMEOUT_STS0 & 1 == 1` with `TIMEOUT_STS1` pointing directly to the stalled peripheral MMIO address (survives warm reboot!).

---

## 5. Honest Evidence Summary & Open Gaps

| Claim | Classification | Notes |
|---|---|---|
| 33 `RBUS` + 5 `cpu_top` register addresses, widths (32-bit), and `BL2` init (`Block_en=1`, `Block_Mask=~0x7f`) | `STOCK-VERIFIED` | Directly disassembled from `g040e5_kernel.bin` & `mtd0.bin` |
| Reading `0x1fa000d0..0x1fa0014c` & `0x1efbc804..0x1efbc80c` has no clear-on-read side effects | `STOCK-VERIFIED` | Proven by `show_block_dbg_regs` and `BL2` explicit `W0C` clear |
| Exact `DMA_Port0..6` -> peripheral master assignment | `HYPOTHESIS` | Not in stock strings; resolved by §3 RO silicon isolation plan |
| Exact `BUS_UTIL_CNT0/1` units & wrap-vs-saturate behavior of `Block_Cnt0..6` | `HYPOTHESIS` | 0 callers in stock kernel; requires silicon observation |
| Runtime silicon telemetry read on GW040-NS | `EXTERNAL-BLOCKER` | Deferred to Claude's RO debugfs implementation + tester silicon capture |
