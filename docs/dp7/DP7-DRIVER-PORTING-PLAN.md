# DP7 — Driver Porting Plan for Claude

Reference trees (all commit hashes verified locally):
- `airoha-linux` (Linux `6.18.64`, `Sirherobrine23/airoha_kernel` downstream): `264e0299709f3431d48834232251c53ff9148088`
- `alphawrt-contrib/kernel` (Linux `6.18.64`): `19af0f33abefd0cd110b1dc9e3d34c8d9e69a22e`
- `gw040ns-openwrt` `feat/dp6-crypto`: `540ae0718ce88c83fef923f7bb8afa8a672c151bdb3fe6e050efa28f03aa5a63`

> **Do NOT blindly copy `en7523.dtsi` or `airoha_thermal.c` from `airoha-linux`.** Fix the documented unit-address/address typos and keep GW040-NS's existing read-only `402-08` thermal patch.

---

## Integration Order (Lowest Risk → Highest Risk)

### Wave 1 — Zero-Risk Read-Only Telemetry & Profiling
1. **Merge/rebase `feat/dp6-crypto` (`540ae071`)**
   - Unlocks `CONFIG_VFP`, `CONFIG_VFPv3`, `CONFIG_NEON`, `CONFIG_KERNEL_MODE_NEON`, `CONFIG_CRYPTO_AES_ARM`, `CONFIG_CRYPTO_AES_ARM_BS`, `CONFIG_CRYPTO_GHASH_ARM_CE`, `kmod-crypto-hw-eip93=m`, disabled `crypto@1fb70000` & `rng@1faa1000`, and `gw040ns-crypto-bench`.
   - Prerequisite: none. Already `MODEL-VERIFIED` in QEMU.
2. **PMU DT node (`perf` profiling)**
   - Add `pmu` node (`GIC_PPI 7 IRQ_TYPE_LEVEL_HIGH`). Test `"arm,cortex-a53-pmu"` / `"arm,armv8-pmuv3"` first, fall back to stock `"arm,cortex-a15-pmu"` only if needed.
   - Prerequisite: verify `perf stat` / `dmesg` on silicon (read-only).
3. **DRAMC/DDRPHY Telemetry (`drivers/memory/airoha-dramc.c`)**
   - Source commit: `9e38c0b15180c20197ad0a7273825481b4786e71`.
   - Add `dramc@1fb24000` (`0x1000`) and `ddrphy@1fb28000` (`0x1000`) read-only with `compatible = "airoha,en7523-dramc"`; depends on `chip_scu` syscon (`0x1fa20000`).
   - Note: strictly read-only, no MR4 on EN7523.

### Wave 2 — Reliability & Recovery
4. **Hardware Watchdog (`drivers/watchdog/airoha_wdt.c`)**
   - Source commits: `bb0418b679421f74315937d5e1d2129ce6448bcb`, `24a7d8db2b1a74a480341f7b158c3547428b0308`.
   - Add `watchdog@1fbf0100` (`0x40`, `GIC_SPI 20,21,22,25`, `clocks = <&scu EN7523_CLK_BUS>`, `compatible = "airoha,en7581-wdt"`).
   - **Dependencies:** keep `TIMER_CTRL` `GENMASK(21,16)` W1C preservation; start with `nowayout=0`, `heartbeat=24` (max ~28 s). Do NOT claim protection against hard APB/PBUS stalls until tested.
   - Note: disable `procd` automatic pet during deliberate hang test only.

### Wave 3 — Hardware Crypto & Entropy (after Wave 1 silicon probe)
5. **TRNG (`drivers/char/hw_random/airoha-trng.c`, already `=y`)**
   - Fix/bound `BUSY_LOOP_TIMEOUT` (`100000` jiffies → sane `msecs_to_jiffies(1000)`) and test whether EN7523 requires `BIT(1)` at `0x804` or polling fallback.
   - Flip `rng@1faa1000` from `status = "disabled"` to `"okay"` **only** after silicon test passes `rngtest` / `dieharder` / entropy check.
6. **EIP-93v2 (`drivers/crypto/inside-secure/eip93/`)**
   - Read-only silicon probe `0x1f4`, `0x1f8`, `0x1fc` (`== 0x5d`), `0x1cc`.
   - Verify endian config (`0x1cc` = `0x00020222` in vendor code) and ring offset (`0x88`) compatibility before flipping `crypto@1fb70000` to `"okay"`.
   - Test `tcrypt` KATs + IPsec/OpenVPN CBC/SHA throughput vs NEON fallback.

### Wave 4 — Network Offload Enhancements (opt-in, default OFF)
7. **HW LRO (`NETIF_F_GRO_HW`, IPv4+IPv6 TCP, QDMA RX rings 11–14)**
   - Source commits in `airoha-linux`: `d13713037`, `c6c14098d`, `6550e839b`, `9f9af74f8`.
   - Keep **OFF by default**, LAN-first; never enable on GPON (`eth1`) until OMCI isolation verified.
8. **HW TSO v2 (`airoha_tso.c`, `tso.rst`)**
   - Source commits: `49009fe55ac339c8d308f5e10204e6c16392869c`, `0a021ec7258af1859174507ddc93438bec788854`.
   - **Hard requirement:** add reset `"tdma"` = `<&scu EN7523_TDMA_RST>` in DTS and verify driver NEVER asserts `"pdma"` reset (which resets QDMA0/LAN!). Keep `CONFIG_NET_AIROHA_TSO=n` by default.
9. **Switch MAC Learning Limit (`0x200c + p*0x100`)**
   - Disassembled from stock `eth.ko::macMT7530SetPortMacLimit` (`GENMASK(19,8)`, `0xfff`=unlimited). Wire cleanly under `mt7530` lock; expose per-port option default off.
10. **IFC minimal ARP/control-plane VIP**
    - Reference: `airoha-linux` `airoha_eth.c:4768,5561,6128,6187` + stock `ifc.ko` symbols. Keep disabled by default until LUT0/LUT1 rule encoding is fully verified in Digital Twin.

### Wave 5 — Low-Priority / Optional Peripherals
11. **GDMA (`drivers/dma/airoha-gdma.c`)**
    - Source commit: `4f91235bf4a0f8d005156a8d5212ccb2e5387be5`.
    - Must declare `airoha,npu-gdma;` on `gdma_channel0` **and** `gdma_channel1` so the driver skips them and **skips global `EN7523_GDMA_RST`**.
12. **HSDMA (`drivers/dma/airoha-hsdma.c`)**
    - Source commit: `d38996a32bc3f074f488599c983d125375f3d217`.
    - Add `hsdma@1fa01800` (`0x300`, `GIC_SPI 63`, `EN7523_HSDMA_RST`).
13. **CPUFreq (`drivers/cpufreq/airoha-cpufreq.c`)**
    - Source commits: `e31ef04ad5159b116998a576aeef1de847db5b4f`, `c6da3fb9a187c9bf24d23077908d207ce68879af`.
    - **Gate:** read real GW040-NS package ID (`GET_PACKAGE_ID` / SCU) **first**! Never exceed pkgid-rated frequency (no overclock). Fix `opp-7000000000` node-name typos in DTS. Do NOT port `airoha-cpu-pmdomain.c` (AN7581/AN7583 only).
14. **PWM (`pwm-airoha.c`), UART2 (`8250_en7523.c`), USB3 (`xhci-mtk.c` + `phy-airoha-usb.c`)**
    - Only enable if physically routed/populated on GW040-NS PCB. Verify no pinctrl or SerDes conflict with LEDs/BoB/PCIe/GPON.
15. **Out of Scope (No Driver / No Hardware on GW040-NS)**
    - `pcm0/1`, `zsi0/isi0`, `i2s/afe` (`an7581-afe` is AN7581-only), `i2c_slave`, `sram@1fa40000` (no ARM driver), `rbus` (offsets undecoded), ACL tables (format undecoded), `efuse` writes (unsafe).

---

## Explicitly Forbidden Changes
- Do **NOT** replace `402-08-thermal-airoha-add-en7523-support.patch` with `airoha-linux`'s `airoha_thermal.c`.
- Do **NOT** assert `"pdma"` reset in EN7523 TSO v2.
- Do **NOT** touch `GDMA ch0/ch1`, global `EN7523_GDMA_RST`, `QDMA0 TX ring 6`, or `TX IRQ queue 1` while NPU runs.
- Do **NOT** enable `airoha_bmt.c` or `mediatek,bmt-v2`.
- Do **NOT** touch GPON AES (`0x4060..0x4084`) or EN7571 BoB calibration / I2C bus 0.
- Do **NOT** overclock CPU or modify `mtd0` bootloader.
