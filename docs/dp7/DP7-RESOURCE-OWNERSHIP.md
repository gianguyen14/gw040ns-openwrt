# DP7 — EN7523 Resource Ownership & Conflict Matrix

This document defines **who owns what** across CPU, NPU (4× RV32), PPE0/PPE1, QDMA0/QDMA1, WED0/WED1, GDMA, HSDMA, Switch, and BL31/BL2 so Claude never introduces a live-hardware collision.

---

## 1. DMA & Offload Engine Ownership

| Resource | Primary Owner | Secondary / Shared Users | Conflict Risk & Hard Rule | Evidence |
|---|---|---|---|---|
| **QDMA0 TX ring 6** (`0x1fb541c0`, 1024 desc) + **TX IRQ queue 1** | **NPU FW** (`npu_rv32.bin`, when NPU enabled) | `airoha_eth` (only when NPU OFF) | **CRITICAL.** Host MUST NOT touch ring 6 descriptors, CPU index, or TX queue 1 while NPU is active. | STOCK-VERIFIED, SILICON-VERIFIED |
| **QDMA0 RX ring 0** | `airoha_eth` (CPU data) | — | Active LAN/WAN host RX. | SILICON-VERIFIED |
| **QDMA0 RX rings 11–14** | **HW LRO** (optional) | `airoha_eth` (second IRQ bank, `9f9af74f8`) | Keep off GPON port while OMCI shares QDMA until isolated. | SOURCE-VERIFIED |
| **QDMA0 RX ring 15** | **OMCI** (`airoha-xpon` / `omci`) | `airoha_eth` | **CRITICAL.** Never starve or reset during O5. | SILICON-VERIFIED |
| **Ethernet reset `"pdma"` vs `"tdma"`** | `EN7523_TDMA_RST` (`"tdma"`) owns TSO v2 PDMA TX rings | `"pdma"` **resets QDMA0/LAN on EN7523!** | **CRITICAL.** Never assert `"pdma"` to flush TSO v2. | SOURCE-VERIFIED (`tso.rst`) |
| **GDMA ch0** (`0x1fb30000`) | **NPU FW** (`npu_rv32.bin`) | None | **CRITICAL.** Marked `airoha,npu-gdma`; host must skip ch0. | STOCK-VERIFIED, SOURCE-VERIFIED |
| **GDMA ch1** (`0x1fb30000`) | Reserved by `airoha-linux` DTS (`airoha,npu-gdma`) | — | **Conservative rule:** leave ch1 reserved too unless stock FW proven idle on ch1. | SOURCE-VERIFIED |
| **GDMA ch2–ch7** (`0x1fb30000`) | **CPU (`airoha-gdma.c`)** | — | **Never assert global `EN7523_GDMA_RST`** when ch0/ch1 are reserved for NPU. | SOURCE-VERIFIED |
| **HSDMA ch0–ch1** (`0x1fa01800`) | **CPU (`airoha-hsdma.c`)** | — | No NPU usage found. Safe to reset per-channel after stopping `HSDMA_GLO`. Watch DRAM bandwidth contention. | STOCK-VERIFIED, SOURCE-VERIFIED |
| **PPE0 / PPE1 + FOE SRAM (512 entries)** | `airoha_ppe` | NPU reads/hands FOE index (`piNode->foe`), never writes PPE regs | `en7523_sram` OFF by default; never access SRAM port with `EN=0` or `BUSY=1`. | STOCK-VERIFIED, SILICON-VERIFIED |
| **WED0/WED1 + WDMA0/WDMA1** | `airoha_wed` + `mt7915e` | NPU | Active on DP5/DP6; keep untouched when bringing up unrelated engines. | SILICON-VERIFIED |
| **IFC (LUT0/LUT1/VIP/UDF)** | `airoha_eth` (currently off in GW040-NS) | Future HW LRO / ARP / QoS | **HIGH.** Bad rule can hijack ARP, DHCP, PPPoE, IPv6 ND, or OMCI. Always allowlist control plane first. | STOCK-VERIFIED, SOURCE-VERIFIED |

---

## 2. Memory / SRAM / Reserved-Memory Ownership

| Address Range | Size | Owner | Notes | Evidence |
|---|---|---|---|---|
| `0x80000000` | `0x40000` (256 KiB, stock) | **BL31 TF-A / PSCI** | `no-map` in stock DTS. Never allocate or DMA into it. | STOCK-VERIFIED |
| `0x84000000` | `0xa00000` (10 MiB OpenWrt; `0x100000` stock) | **NPU binary** | `no-map`. | SILICON-VERIFIED |
| `0x84b00000` | `0x100000` (1 MiB) | **NPU flag** | `no-map` (OpenWrt `en7523.dtsi`). | SOURCE-VERIFIED |
| `0x85000000` | `0x1a00000` (26 MiB) | **NPU packet pool** | `no-map`. | SOURCE-VERIFIED |
| `0x86b00000` | `0x100000` (1 MiB) | **NPU phyaddr** | `no-map`. | SOURCE-VERIFIED |
| `0x86d00000` | `0x100000` (1 MiB) | **NPU rxdesc** | `no-map`. | SOURCE-VERIFIED |
| `0x1fa40000` | `0x8000` (32 KiB) | Internal SRAM (unassigned on ARM) | Do NOT expose as `mmio-sram` until confirmed unused by FE/NPU/BL31. | STOCK-VERIFIED, HYPOTHESIS |
| `0x08000000` | `0x40000` (256 KiB) | Internal SRAM window 1 | Owner unknown (possible boot/secure/L2). | HYPOTHESIS |
| `0x1efc0000` | `0x40000` (256 KiB) | Internal SRAM window 2 | Owner unknown (near MCUCFG/thermal). | HYPOTHESIS |
| `0x1e880000` | `0x40000` (256 KiB) | **Likely NPU internal SRAM** | Adjacent to `npu@1e800000` (`0x1e800000..0x1e85ffff`). Never allocate to CPU! | HYPOTHESIS |
| `0x1fbe3000` | `0x200` (512 B) | **Likely I2C-slave SRAM** | Adjacent to `i2c_slave@1fbe3300`. | HYPOTHESIS |

---

## 3. Shared Pinmux, SerDes, IRQ, and Power/Thermal Ownership

| Resource | Owner | Potential Conflict | Evidence |
|---|---|---|---|
| **GIC_SPI 35 (`0x23`)** | `rng@1faa1000` (TRNG) | **None.** (`xmac` uses `GIC_SPI 42`/`34`; Linux virtual IRQ numbering happens to print `35`/`36`.) | STOCK-VERIFIED, MODEL-VERIFIED |
| **GIC_SPI 44 (`0x2c`)** | `crypto@1fb70000` (EIP-93v2) | **None.** | STOCK-VERIFIED |
| **GIC_SPI 20,21,22,25** | `apb_timer1` / `airoha_wdt` | WDT shares `TIMER_CTRL (0x00)` with sibling timers — preserve `GENMASK(21,16)` W1C bits! | SOURCE-VERIFIED |
| **GIC_SPI 23 (`0x17`)** | `thermal_phy@1efbd000` | Current `402-08` is polled read-only; no IRQ conflict. | SILICON-VERIFIED |
| **GIC_SPI 27 (`0x1b`)** | `pcm0@1fbd0000` | Shares pins/reset `EN7523_PCM1_ZSI_ISI_RST` with `zsi0`/`isi0`. Unused on GW040-NS. | SOURCE-VERIFIED |
| **GIC_SPI 32 (`0x20`)** | `uart2@1fbf0300` | Requires `&uart2_pins` pinctrl; verify no collision with LEDs/GPIOs before enabling. | SOURCE-VERIFIED |
| **GIC_SPI 33 (`0x21`)** | `usb0@1fab0000` | Shares `AIROHA_SCU_SERDES_USB1` (`0x1fa81000`) SerDes lane. Do not touch `pcie0`/`pcie1` or `pon` SerDes! | SOURCE-VERIFIED |
| **I2C Master (`0x1fbf8000`)** | **EN7571 BoB laser** (`lddla@70`) | **CRITICAL.** Never re-mux or add conflicting devices on bus 0. | SILICON-VERIFIED |
| **GPIO/PWM (`0x1fbf0200`)** | LEDs, buttons, resets | Never assign PWM generator to GPON/BoB/PCIe reset GPIOs. | SOURCE-VERIFIED |
| **SCU (`0x1fa20000`/`0x1fb00000`)** | `clk-en7523.c` | Thermal `402-08`, CPUFreq, DRAMC, USB PHY, and SNFI all touch `chip_scu`/`np_scu`. Access strictly through `regmap`/CCF/reset controllers. | SOURCE-VERIFIED |
| **SPI-NAND (`0x1fa10000`)** | `spi-airoha-snfi.c` | On-Die ECC only; never enable `airoha_bmt.c` or `bmt-v2`. | SILICON-VERIFIED |
| **BL31 `0x82000301`** | EL3 TF-A AVS/eFuse | `CpuPower.ko` & `airoha-cpufreq` share SMC; never attempt arbitrary SMC fuzzing or eFuse writes. | STOCK-VERIFIED |
| **GDUMP (`0x1fbf9000`)** | `airoha_eth` (`"gdmp"`) | Do not bind a second standalone driver to `0x1fbf9000`. | SOURCE-VERIFIED |
