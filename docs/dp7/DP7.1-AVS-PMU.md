# DP7.1 — AVS, BL31 SMC ABI, CPUFreq, DMA Offload Feasibility, and Cortex-A53 PMU

Pure static RE & source cross-check (zero production edits, zero MMIO writes, zero overclock).

Sources:
- `extracted/g040e5/rootfs/lib/modules/CpuPower.ko` (disassembled earlier in DP7.1)
- Decompressed `BL31` (`32,896 B` AArch64 EL3 TF-A v2.1, `V7_3_267_700_verify_20240123_v099-dirty`)
- Decompressed `BL33` (`262,488 B` AArch32 U-Boot `2014.04-rc1`)
- Decompressed `g040e5_kernel.bin` (`7,376,896 B`, Linux `4.4.115`)
- `airoha-linux` `6.18.64` (`264e0299709f3431d48834232251c53ff9148088`): `drivers/clk/clk-en7523.c`, `drivers/cpufreq/airoha-cpufreq.c` (`c6da3fb9a187c9bf24d23077908d207ce68879af`), `include/linux/soc/airoha/pkgids.h`, `arch/arm/boot/dts/airoha/en7523.dtsi`

---

## 1. BL31 AVS / SiP SMC ABI (`STOCK-VERIFIED` + `SOURCE-VERIFIED`)

| Constant / Symbol | Value / Detail | Source |
|---|---|---|
| `AIROHA_SIP_AVS_HANDLE` | `0x82000301` | `clk-en7523.c:36` & `CpuPower.ko` |
| `AIROHA_AVS_OP_BASE` | `0xddddddd0` | `clk-en7523.c:37` |
| `AIROHA_AVS_OP_FREQ_DYN_ADJ` | `0xddddddd1` | `clk-en7523.c:39-40` |
| `AIROHA_AVS_OP_GET_FREQ` | `0xddddddd2` | `clk-en7523.c:41-42` |
| `CpuPower.ko` IDDQ query | `ecnt_arm_smc(0x82000301, 0, 0x100, 0, ...)` → reads returned byte into IDDQ cache (`cpu_get_iddq` @ `0x1f8..0x260`) | `CpuPower.ko` |
| BL31 handler symbols | `ecnt_sip_svc`, `ecnt_plat_sip_handler`, `ecnt_avs_handler` (`Warning : ecnt_avs_handler r1 not support`) | `BL31` strings |
| BL31 PLL & selection strings | `armpll(500~950MHz)`, `pll1(540MHz)`, `pll2(500MHz)`, `freq select by efuse`, `freq select by hwtrap` | `BL31` strings |
| BL31 eFuse helpers | `efuse_read_data`, `efuse_write_data`, `efuse_read_secure_key`, `efuse_write_secure_key` (**NEVER call write ops!**) | `BL31` strings |
| Stock kernel AVS strings | `AVSMON_ADC`, `Vcore_ADC`, `AVS_Set`, `AVS_Set_Affinity`, `TAVS_Set`, `AVS FAIL: DAC track to AVSMON fail`, `AVS FAIL: DAC track to target Vcore fail` | `g040e5_kernel.bin` |

### `CpuPower.ko` Runtime Control (`/proc/cpupower`) (`STOCK-VERIFIED`)
- `cpupower_write_proc` (`0x00..0x174`) accepts mode values `0~3` and dispatches through `ecnt_cpu_power_hook`.
- Associated hooks also interact with `/proc/tc3162/rps_enable`, `/proc/irq/%u/smp_affinity`, `AVS_Get_Affinity`, `AVS_Set_Affinity`, and `cpu_subsys.offline/online`.
- Note: On `G040E5`, `ptp_*` symbols (`ptp_init`, `get_ptp_dummy_iddq`, `get_ptp_pdid`, `set_ptp_high/low/dis`, `ptp_therm`) belong to **PVT/AVS voltage-thermal tracking**, NOT IEEE 1588 timestamping (see [DP7.1-HIDDEN-ENGINES.md](DP7.1-HIDDEN-ENGINES.md)).

---

## 2. Direct PLL Registers & Package Frequency Limits (`SOURCE-VERIFIED`, **NO OVERCLOCK**)

### PLL Control Registers (`clk-en7523.c:44-64`)
- Range constants: `EN7523_CPU_MIN_RATE = 500 MHz`, `EN7523_CPU_MAX_RATE = 1400 MHz`, `EN7523_CPU_RATE_STEP = 50 MHz`.
- **`chip_scu` (`0x1fa20000`):**
  - `0x1e0` — `EN7523_CPUPLL_CLK_MUX`
  - `0x254` — `EN7523_SCU_XTAL_SELECT`
  - `0x264` — `EN7523_PLLRG_PROTECT` (unlock key `0x80`, mask `GENMASK(7, 0)`)
  - `0x2a8` — `EN7523_SYSPLL_PCW_25M`
  - `0x2ac` — `EN7523_SYSPLL_PCW_20M`
  - `0x2b0` — `EN7523_SYSPLL_DISABLE` (`AIROHA_CPU_PLL_PCW_MASK = GENMASK(30, 24)`, `AIROHA_CPU_PLL_CHANGE_BIT = BIT(3)`)
- **`mcucfg` (`0x1efbe000`):**
  - `0x640` — `EN7523_MCUCFG_CK_SWITCH_UNLOCK` (key `0x12`)
  - `0x7c0` — `EN7523_MCUCFG_CK_SOURCE_SEL` (`GENMASK(10, 9)`: `1` = ARMPLL, `3` = PLL2)

### Package SKU Table (`airoha-cpufreq.c:16-23, 224-248`, `BL33` strings)

| SKU Strings in `BL33` / `pkgids.h` | `EN7523_PKG = 0x0c` Class | Max Rated Clock | GW040-NS Status |
|---|---|---|---|
| `EN7529CT/CTM/CU`, `EN7562CT/CTM/CU` (and fallback) | `AIROHA_CPU_HW_C` | `1.0 GHz` | Safe fallback in `airoha-cpufreq.c:99` |
| `EN7523DT`, `EN7523DTM`, `EN7523DU` (plus `EN7529/EN7562 D*`) | `AIROHA_CPU_HW_D` | `1.2 GHz` | `EXTERNAL-BLOCKER` (needs silicon `pkgid` readback) |
| `EN7523GU` (plus `EN7529/EN7562 GTH/GTS`) | `AIROHA_CPU_HW_G` | `1.3 GHz` | `EXTERNAL-BLOCKER` (needs silicon `pkgid` readback) |
| `EN7529IT`, `EN7529ITM` | `AIROHA_CPU_HW_I` | `2.0 GHz` | Not in `EN7523` `BL33` string table |
| `EN7523SU` | `AIROHA_CPU_HW_S` | `2.0 GHz` | `EXTERNAL-BLOCKER` (needs silicon `pkgid` readback) |

**Hard policy:**
1. **Do NOT overclock** or force an OPP higher than what `airoha_get_pkg_id()` resolves on real silicon.
2. **Do NOT write `mcucfg` or `PLLRG_PROTECT` directly** unless BL31 `AIROHA_AVS_OP_FREQ_DYN_ADJ` is explicitly unavailable and validated offline first.
3. Because `BL33` (`U-Boot 2014.04-rc1`) runs no UART recovery on this GW040-NS unit, keep CPUFreq **disabled or clamped at `AIROHA_CPU_HW_C` (`1.0 GHz`)** until `pkgid` + `AVS` voltage scaling + thermal headroom are verified on silicon.

---

## 3. HSDMA / GDMA Realistic Offload Assessment (`SOURCE-VERIFIED`, `HYPOTHESIS`)

| Engine | Channels / Completion | Ownership Constraint | Realistic Offload vs Dual Cortex-A53 + NEON |
|---|---|---|---|
| **HSDMA (`0x1fa01800`)** | 2 ch, `GIC_SPI 63` IRQ | `EN7523_HSDMA_RST`; free for CPU | Useful only for **large bulk `memcpy` (`>= 4–16 KiB`)**; small packets/crypto buffers pay non-coherent `dma_map_single` + cache flush + IRQ latency overhead |
| **GDMA (`0x1fb30000`)** | 8 ch, `100 µs` hrtimer poll (no IRQ) | **MUST reserve `ch0`/`ch1` (`airoha,npu-gdma`)** and skip global `EN7523_GDMA_RST` while NPU runs | Even higher latency penalty for small copies (`100 µs` poll); keep strictly for large async copies after silicon benchmarking |

**Bottom line:** Once VFPv4/NEON (`feat/dp6-crypto`, `540ae071`) is active on dual Cortex-A53, CPU NEON `memcpy`/crypto wins on typical MTU (`<= 1500 B`) packets and VPN/TLS frames. EIP-93v2 (`0x1fb70000`) is the right offload for bulk crypto (AES/SHA/HMAC), **not** HSDMA/GDMA buffer copies. Benchmark only after `dramc`/`pmu` telemetry is available.

---

## 4. Cortex-A53 PMU (`STOCK-VERIFIED`, `SOURCE-VERIFIED`, `HYPOTHESIS`)

- **Physical silicon:** Dual Cortex-A53 r0p4 (`MIDR 0x410fd034`), running Linux `6.18.54` in AArch32 (`SILICON-VERIFIED`).
- **DT declaration mismatch:** Both stock `G040E5` DTS and upstream `airoha-linux` `en7523.dtsi:226-229` declare:
  ```dts
  pmu {
      compatible = "arm,cortex-a15-pmu";
      interrupts = <GIC_PPI 7 IRQ_TYPE_LEVEL_HIGH>;
  };
  ```
- **QEMU caveat:** QEMU `en7523-gw040ns` emulates Cortex-A15 (`0xc0f`), **NOT** Cortex-A53 (`0xd03`). Therefore PMU compatible selection (`arm,cortex-a53-pmu` / `arm,armv8-pmuv3` vs `arm,cortex-a15-pmu`) **cannot** be finalized in QEMU alone — it must be tested on silicon!
- **Recommended silicon validation sequence (read-only counters, zero datapath risk):**
  1. Boot test DT with `compatible = "arm,cortex-a53-pmu"` (fallback check: `"arm,armv8-pmuv3"`, then `"arm,cortex-a15-pmu"`).
  2. Check `dmesg | grep -i pmu` for successful probe and `PPI 7` registration without spurious IRQ storms.
  3. Run `perf stat -e cycles,instructions,cache-references,cache-misses,bus-cycles,L1-dcache-load-misses,L1-icache-load-misses -- sleep 5` (and during a Wi-Fi/GPON throughput run).
  4. Verify counter monotonicity, non-zero deltas, and zero impact on `OMCI state = 5`, `PPE fault = 0`, and `NPU dead = 0`.
