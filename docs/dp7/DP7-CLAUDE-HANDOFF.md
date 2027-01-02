# DP7 — Handoff to Claude (Implementation Phase)

This handoff packages everything discovered during DP7 so Claude can implement and build **without re-running reverse engineering**.

## 1. Starting Points & Reference Commits

| Repo / Branch | Full Commit Hash | Purpose |
|---|---|---|
| `gw040ns-openwrt` `feat/v1.4.0-dp6` | `5719107f8eb35afe922700894bf4b84694f049a152ab1f617f592df5834566ac` | Stable DP6 baseline |
| `gw040ns-openwrt` `feat/dp6-crypto` | `540ae0718ce88c83fef923f7bb8afa8a672c151bdb3fe6e050efa28f03aa5a63` | VFPv4/NEON + ARM32 crypto + disabled EIP-93/TRNG DT + `gw040ns-crypto-bench` (`MODEL-VERIFIED` in QEMU) |
| `gw040ns-openwrt` `docs/dp7-hardware-discovery` | *(this branch)* | All 8 DP7 deliverables |
| `airoha-linux` (Linux `6.18.64`, `Sirherobrine23/airoha_kernel` lineage) | `264e0299709f3431d48834232251c53ff9148088` | Primary source for HSDMA, GDMA, DRAMC, WDT, CPUFreq, LRO, TSO v2, PWM, UART2, PCS |
| `alphawrt-contrib/kernel` (Linux `6.18.64`) | `19af0f33abefd0cd110b1dc9e3d34c8d9e69a22e` | Secondary cross-check (`airoha_whnat` separate; all 6 core peripheral drivers byte-identical to `airoha-linux`) |

Driver-specific commits inside `airoha-linux`:
- HSDMA: `d38996a32bc3f074f488599c983d125375f3d217` (`drivers/dma/airoha-hsdma.c`)
- GDMA (with NPU ch0/ch1 fix): `4f91235bf4a0f8d005156a8d5212ccb2e5387be5` (`drivers/dma/airoha-gdma.c`)
- DRAMC telemetry: `9e38c0b15180c20197ad0a7273825481b4786e71` (`drivers/memory/airoha-dramc.c`)
- Watchdog: `bb0418b679421f74315937d5e1d2129ce6448bcb`, `24a7d8db2b1a74a480341f7b158c3547428b0308` (`drivers/watchdog/airoha_wdt.c`)
- CPUFreq / pkgid: `e31ef04ad5159b116998a576aeef1de847db5b4f`, `c6da3fb9a187c9bf24d23077908d207ce68879af` (`drivers/cpufreq/airoha-cpufreq.c`, `include/linux/soc/airoha/pkgids.h`)
- HW LRO (IPv4+IPv6 TCP): `d13713037`, `c6c14098d`, `6550e839b`, `9f9af74f8`
- TSO v2: `49009fe55ac339c8d308f5e10204e6c16392869c`, `0a021ec7258af1859174507ddc93438bec788854` (`drivers/net/ethernet/airoha/airoha_tso.c`)
- UART2: `a2258f798b74b1e43f5e07aed154e4c14ed50d90` (`drivers/tty/serial/8250/8250_en7523.c`)
- PCS EN7523: `da8fcdcf5fc466b5fc54b55189034c832d4f3ca5` (`drivers/net/pcs/airoha/pcs-en7523.c`)

## 2. Recommended First Implementation Batch for Claude (Safest, Highest Value)

1. Merge `feat/dp6-crypto` (`540ae071`) into the new DP7 integration branch.
2. Add clean DTS nodes (fixing upstream typos!) for:
   - `pmu` (`GIC_PPI 7`, test `arm,cortex-a53-pmu` / `arm,armv8-pmuv3` vs `arm,cortex-a15-pmu`)
   - `dramc@1fb24000` + `ddrphy@1fb28000` (read-only telemetry)
   - `watchdog@1fbf0100` (`airoha,en7581-wdt`, `EN7523_CLK_BUS`, `nowayout=0`, max ~28 s)
   - `gdma@1fb30000` (**with `airoha,npu-gdma;` on ch0 AND ch1!**)
   - `hsdma@1fa01800` (`GIC_SPI 63`, `EN7523_HSDMA_RST`)
   - Keep `crypto@1fb70000` and `rng@1faa1000` **`status = "disabled"`** until silicon tests **T06/T07**.
3. Fix the stale doc line `docs/LUCI-AIROHA-NPU-RESEARCH.md:25` ("Cortex-A7" → dual Cortex-A53 r0p4, `MIDR 0x410fd034`, AArch32).
4. Optional next batch (opt-in, default OFF): HW LRO (`NETIF_F_GRO_HW`, LAN-first), TSO v2 (**must use `EN7523_TDMA_RST` `"tdma"`, NEVER `"pdma"`**), switch MAC learning limit (`0x200c+p*0x100`).
5. Build clean images when disk space permits (`>= 25 GiB` free for 2-pass `build-private.sh`; host had `6.4 GiB` free during DP7 research).

## 3. Hard Safety Gates & Non-Negotiables

- **Keep existing `402-08-thermal-airoha-add-en7523-support.patch`!** Do NOT port `airoha-linux`'s `airoha_thermal.c` (contains no-op bit update bugs at lines 1152–1159 and unmasked `0xf20` read).
- **Never** touch `QDMA0 TX ring 6`, `TX IRQ queue 1`, `GDMA ch0/ch1`, or global `EN7523_GDMA_RST` while NPU runs.
- **Never** assert `"pdma"` reset for EN7523 TSO v2 (resets QDMA0/LAN!).
- **Never** enable `airoha_bmt.c`, `mediatek,bmt-v2`, GPON AES (`0x4060..0x4084`), or eFuse writes.
- **Never** overclock CPU or touch `mtd0` bootloader (no UART recovery on this modem).
- **Bound `airoha-trng.c` `BUSY_LOOP_TIMEOUT`** (`100000` jiffies → `msecs_to_jiffies(1000)`) before flipping `rng@1faa1000` to `"okay"`.
- **PASS/FAIL & Rollback:** execute tests `T01`–`T14` in [DP7-SILICON-TEST-PLAN.md](DP7-SILICON-TEST-PLAN.md); roll back immediately if `OMCI state != 5`, `bosa-alarms != 0`, `PPE fault != 0`, `npu dead != 0`, or any kernel `BUG:`/`WARNING:`/`Oops`.

## 4. Deliverables Index

- [DP7-HARDWARE-INVENTORY.md](DP7-HARDWARE-INVENTORY.md) — 35 blocks, compatibility, risks, discrepancies
- [DP7-REGISTER-MAP.md](DP7-REGISTER-MAP.md) — verified register offsets & bitfields
- [DP7-RESOURCE-OWNERSHIP.md](DP7-RESOURCE-OWNERSHIP.md) — CPU/NPU/PPE/DMA/SRAM/IRQ/SerDes ownership
- [DP7-STOCK-COMPARISON.md](DP7-STOCK-COMPARISON.md) — stock `G040E5` vs DP6 vs DP7
- [DP7-DRIVER-PORTING-PLAN.md](DP7-DRIVER-PORTING-PLAN.md) — Waves 1–5 integration order & forbidden items
- [DP7-SILICON-TEST-PLAN.md](DP7-SILICON-TEST-PLAN.md) — `T01`–`T14` PASS/FAIL & rollback matrix
- [dp7-hardware-inventory.json](dp7-hardware-inventory.json) — machine-readable inventory for automation
