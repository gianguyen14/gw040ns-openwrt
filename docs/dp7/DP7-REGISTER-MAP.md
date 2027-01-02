# DP7 — EN7523 Register Map Specification

Every offset below is sourced from **`STOCK-VERIFIED`** disassembly (`G040E5` `kernel_fit.bin`, `.ko`, `mtd0.bin`, `BL31`) or **`SOURCE-VERIFIED`** `airoha-linux` (`264e0299709f3431d48834232251c53ff9148088`). Do not perform speculative writes on physical hardware.

---

## 1. HSDMA (`0x1fa01800`, size `0x300`, `GIC_SPI 63`)

Source: `drivers/dma/airoha-hsdma.c` (`d38996a32bc3f074f488599c983d125375f3d217`) cross-checked with stock `g040e5_kernel.bin::ecnt_hsdma_reg_dump`.

| Offset | Name | Width | Fields / Notes | Evidence |
|---|---|---|---|---|
| `0x000 + id*0x10` | `HSDMA_TX_BASE(id)` | 32 | TX descriptor ring DMA base (32-byte aligned, 256 entries, `id` ∈ `{0,1}`) | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x004 + id*0x10` | `HSDMA_TX_COUNT(id)` | 32 | TX ring size (`HSDMA_RING_SIZE`) | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x008 + id*0x10` | `HSDMA_TX_CPU(id)` | 32 | TX producer index (CPU) | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x00c + id*0x10` | `HSDMA_TX_DMA(id)` | 32 | TX consumer index (DMA, RO) | STOCK-VERIFIED |
| `0x100 + id*0x10` | `HSDMA_RX_BASE(id)` | 32 | RX descriptor ring DMA base | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x104 + id*0x10` | `HSDMA_RX_COUNT(id)` | 32 | RX ring size | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x108 + id*0x10` | `HSDMA_RX_CPU(id)` | 32 | RX producer index (CPU) | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x10c + id*0x10` | `HSDMA_RX_DMA(id)` | 32 | RX consumer index (DMA, RO) | STOCK-VERIFIED |
| `0x200` | `ECNT_HSDMA_INFO` | 32 | IP info (in stock dump) | STOCK-VERIFIED |
| `0x204` | `HSDMA_GLO` | 32 | `BIT(11)` READBACK, `BIT(6)` TX_WRITEBACK, `GENMASK(5,4)` BURST_128, `BIT(3)\|\|BIT(1)` BUSY, `BIT(2)\|\|BIT(0)` DMA_EN | SOURCE-VERIFIED |
| `0x208` | `HSDMA_RESET` | 32 | `(BIT(0) \| BIT(16)) << id` per-channel reset | SOURCE-VERIFIED |
| `0x20c` | `HSDMA_DELAY_IRQ` | 32 | Delay interrupt coalescing | SOURCE-VERIFIED |
| `0x210` | `HSDMA_FREE_THRESHOLD` | 32 | Free descriptor threshold | SOURCE-VERIFIED |
| `0x220` | `HSDMA_IRQ_STATUS` | 32 | `BIT(16 + id)` RX done (W1C) | SOURCE-VERIFIED |
| `0x228` | `HSDMA_IRQ_ENABLE` | 32 | `BIT(16 + id)` RX interrupt enable | SOURCE-VERIFIED |
| `0x22c..0x238` | `ECNT_HSDMA_DBG0..DBG3` | 32 | Debug registers (stock dump) | STOCK-VERIFIED |

Descriptor (`32 B`, `__aligned(32)`): `[0]` reserved0, `[1]` control (`BIT(31)` DONE, `BIT(29)` NLS, `GENMASK(15,0)` LEN max `0xffff`), `[2]` DMA address, `[3..7]` reserved1. Coherency: non-coherent ARM32 (`dma_alloc_coherent` for rings, `dma_map_single` / cache sync for payloads).

---

## 2. GDMA (`0x1fb30000`, size `0x1000`, stock `0x2b0`, polled)

Source: `drivers/dma/airoha-gdma.c` (`4f91235bf4a0f8d005156a8d5212ccb2e5387be5`) + stock `GET_GDMA_*` / `SET_GDMA_*` exports.

| Offset | Name | Width | Fields / Notes | Evidence |
|---|---|---|---|---|
| `0x000 + id*0x10` | `GDMA_SRC(id)` | 32 | Source physical address (`id` ∈ `{0..7}`) | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x004 + id*0x10` | `GDMA_DST(id)` | 32 | Destination physical address | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x008 + id*0x10` | `GDMA_CTRL0(id)` | 32 | `GENMASK(31,16)` LEN (max `0xffff`), `GENMASK(5,3)` BURST, `BIT(2)` DONE_IRQ, `BIT(1)` ENABLE, `BIT(0)` SW_MODE | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x00c + id*0x10` | `GDMA_CTRL1(id)` | 32 | `BIT(2)` COHERENT, `BIT(0)` MASK | SOURCE-VERIFIED, STOCK-VERIFIED |
| `0x204` | `GDMA_DONE` | 32 | `BIT(id)` completion status (W1C). Driver uses 100 µs `hrtimer` poll. | SOURCE-VERIFIED |

**Critical:** `ch0` (and `ch1` in `airoha-linux` DTS) carry `airoha,npu-gdma`; host MUST NOT touch `GDMA_DONE` bits or assert `EN7523_GDMA_RST` while NPU runs.

---

## 3. Watchdog / APB Timer (`0x1fbf0100`, size `0x40`, `GIC_SPI 20,21,22,25`)

Source: `drivers/watchdog/airoha_wdt.c` (`24a7d8db2b1a74a480341f7b158c3547428b0308`).

| Offset | Name | Width | Fields / Notes | Evidence |
|---|---|---|---|---|
| `0x00` | `TIMER_CTRL` | 32 | `BIT(25)` WDT_ENABLE, `BIT(21)` WDT_TIMER_INTERRUPT_STATUS (W1C, preserve sibling `GENMASK(21,16)`), `BIT(13)` WDT_TIMER_MODE, `BIT(5)` WDT_TIMER_ENABLE | SOURCE-VERIFIED |
| `0x2c` | `WDT_TIMER_LOAD_VALUE` | 32 | Countdown reload value (`timeout * (bus_clk / 2)`) | SOURCE-VERIFIED |
| `0x30` | `WDT_TIMER_CUR_VALUE` | 32 | Current countdown value (RO) | SOURCE-VERIFIED |
| `0x38` | `WDT_RELOAD` | 32 | `BIT(0)` WDT_RLD (pet/reload trigger) | SOURCE-VERIFIED |

Clock rate: `EN7523_CLK_BUS / 2` (~150 MHz → `2^32 / 150e6 ≈ 28.6 s` max timeout). Whether the counter keeps ticking during an APB/PBUS hard stall is **`HYPOTHESIS`** (requires silicon fault test).

---

## 4. DRAMC (`0x1fb24000`) & DDRPHY (`0x1fb28000`) — Telemetry Only

Source: `drivers/memory/airoha-dramc.c` (`9e38c0b15180c20197ad0a7273825481b4786e71`).

| Block | Offset | Name | Fields / Notes | Evidence |
|---|---|---|---|---|
| `chip_scu` (`0x1fa20000`) | `0x254` | `EN7523_SCU_XTAL_STATUS` | `BIT(19)` XTAL 25 MHz (else 20 MHz) | SOURCE-VERIFIED |
| `dramc` (`0x1fb24000`) | `0x034` | `EN7523_DRAMC_RKCFG` | `GENMASK(18,16)` RKSIZE, `GENMASK(7,4)` RKMODE, `BIT(8)` THREE_RANKS | SOURCE-VERIFIED |
| `ddrphy` (`0x1fb28000`) | `0xd84` | `EN7523_DDRPHY_SHU1_PLL1` | `BIT(0)` PLL_SEL | SOURCE-VERIFIED |
| `ddrphy` (`0x1fb28000`) | `0xd94` / `0xd9c` | `PHYPLL_PCW` / `CLRPLL_PCW` | `GENMASK(30,0)` fractional PCW (24 frac bits) | SOURCE-VERIFIED |
| `ddrphy` (`0x1fb28000`) | `0xda0` / `0xda8` | `PHYPLL_DIV` / `CLRPLL_DIV` | `BIT(31)` FBDIV2, `GENMASK(19,18)` PREDIV | SOURCE-VERIFIED |

Note: MR4 temperature/refresh register (`0x090` offset in NAO) is **AN75xx-only**, NOT valid on EN7523. BL2 `EN7523DRAMC V0.6` supports DDR1600, DDR1866, DDR2133, and PCDDR3 timing.

---

## 5. CPU Clock / MCUCFG / AVS SMC

Source: `drivers/clk/clk-en7523.c`, `drivers/cpufreq/airoha-cpufreq.c`, `CpuPower.ko`, `BL31`.

| Block / Interface | Offset / ID | Name | Notes | Evidence |
|---|---|---|---|---|
| `chip_scu` (`0x1fa20000`) | `0x1e0` | `EN7523_CPUPLL_CLK_MUX` | CPU PLL mux select | SOURCE-VERIFIED |
| `mcucfg` (`0x1efbe000`) | `0x640` | `EN7523_MCUCFG_CK_SWITCH_UNLOCK` | Write `0x12` to unlock clock mux | SOURCE-VERIFIED |
| `mcucfg` (`0x1efbe000`) | `0x7c0` | `EN7523_MCUCFG_CK_SOURCE_SEL` | CPU clock source selector | SOURCE-VERIFIED |
| `BL31` SiP SMC | `0x82000301` | `AIROHA_SIP_AVS_HANDLE` | Op base `0xddddddd0`; `CpuPower.ko` also queries IDDQ via `0x82000301` (`arg2=0x100`) | STOCK-VERIFIED, SOURCE-VERIFIED |
| `cpu_top` (`0x1efbc800`) | `0x00..0x0f` | `econet,ecnt-cpu_top` | Present in stock DTS (`0x1efbc800`, size `0x10`); absent in `airoha-linux` | STOCK-VERIFIED, HYPOTHESIS |

---

## 6. Thermal / eFuse (`0x1efbd000`, `Chip-SCU 0x2f0`)

| Block | Offset | Name | Notes | Evidence |
|---|---|---|---|---|
| `thermal_phy` (`0x1efbd000`) | `0x824` | High temp threshold | Logged in stock `thermal.ko` | STOCK-VERIFIED |
| `thermal_phy` (`0x1efbd000`) | `0x82c` | Low temp threshold | Logged in stock `thermal.ko` | STOCK-VERIFIED |
| `thermal_phy` (`0x1efbd000`) | `0xf20..0xf28` | `PTPSPARE0/2` (eFuse cal) | Read-only in OpenWrt `402-08` patch (BL2 pre-loaded) | SILICON-VERIFIED |
| `chip_scu` (`0x1fa20000`) | `0x2f0` | `DOUT_TADC` | Trimmed mean 4/6 samples in `402-08` | SILICON-VERIFIED |

---

## 7. EIP-93v2 (`0x1fb70000`, `GIC_SPI 44`) & TRNG (`0x1faa1000`, `GIC_SPI 35`)

Cross-referenced with DP6-CRYPTO (`feat/dp6-crypto` `540ae071`, `docs/DP6-CRYPTO.md`):
- **EIP-93v2:** `0x80` `CDR_BASE`, `0x84` `RDR_BASE`, `0x88` `RING_CONFIG` (vendor sets `offset << 16`; upstream omits), `0x8c` `RING_THRESH`, `0x100` `PE_CONFIG`, `0x10c` `BUF_THRESH`, `0x1cc` `ENDIAN_CONFIG` (vendor writes `0x00020222`), `0x1e8` `CLOCK_CTRL`, `0x1f4` `PE_OPTION_1`, `0x1f8` `PE_OPTION_0`, `0x1fc` `PE_REVISION` (low byte `0x5d` = 93), `0x204` `INT_MASK_STAT`/`CLR`, `0x20c` `INT_CFG`, `0x304..0x33c` PRNG init.
- **TRNG:** `0x800` `IP_RDY` (`BIT(0)` `SAMPLE_RDY`), `0x804` `NS_SEK_AND_DAT_EN` (`BIT(31)` `RNG_EN`, `BIT(16)` `RAW_DATA_EN`; stock also sets `BIT(1)`), `0x808` `SW_RST` (stock init `0x00010001`), `0x818` `INTR_EN` (`BIT(16)` mask, `BIT(0)` startup), `0x824` `HEALTH_TEST_STATUS` (`BIT(7)` `RAW_DATA_VALID`), `0x828` `RAW_DATA_OUT`.

---

## 8. MT7530 Internal Switch (`0x1fb58000`) — Newly Disassembled

| Offset | Name | Fields / Notes | Evidence |
|---|---|---|---|
| `0x1040 + p*0x100` | Egress shaper | `rate/32 kbit/s` in `31:16` + `12`, `15` enable, `11:8` exp, `7` bucket, `6:0` burst/512 B (`macMT7530SetPortRatelimiting`) | STOCK-VERIFIED |
| `0x1800 + p*0x100` | Ingress limiter | Same layout as egress shaper | STOCK-VERIFIED, MODEL-VERIFIED |
| `0x2004` | Port control | `BIT(10)` ACL enable per port (`macMT7530SetAclPortEnable`) | STOCK-VERIFIED |
| `0x200c + p*0x100` | MAC learning limit | `GENMASK(19,8)` limit (`0xfff` = unlimited), flags `0x24`/`0xf20` (`macMT7530SetPortMacLimit`) | STOCK-VERIFIED |
| `0x201c + p*0x100` | Storm meter | `31` mode, `30/29/28` bc/mc/uc (bit-order conflict vs vendor CLI), `26` period, `25:24` unit, `23:0` 1000/100/10M thresholds. **Failed to stop real loop on silicon.** | SILICON-VERIFIED (ineffective) |
| `VTCR` | ACL tables | 64 rules, 32 rate entries (vendor strings only; **format undecoded**) | HYPOTHESIS |

---

## 9. PWM (`0x1fbf0200`, `pwm-airoha.c`) & Other Peripherals

- **PWM (shared GPIO/SIPO flash controller):** `0x24` `SGPIO_LED_DATA`, `0x28` `SGPIO_CLK_DIVR`, `0x2c` `SGPIO_CLK_DLY`, `0x30` `SIPO_FLASH_MODE_CFG`, `0x3c + 4*n` `GPIO_FLASH_PRD_SET`, `0x4c + 4*n` `GPIO_FLASH_MAP`, `0x54 + 4*n` `SIPO_FLASH_MAP`, `0x98 + 4*n` `CYCLE_CFG_VALUE`. 8 shared generators, 4 ms–1 s period, normal polarity only (`SOURCE-VERIFIED`, not present in stock G040E5 as `ecnt-pwm`).
- **UART2:** `0x1fbf0300`, size `0x30`, `GIC_SPI 32`, `reg-shift = <2>`, `reg-io-width = <4>`, `20 MHz` fixed clock (`8250_en7523.c`, `STOCK-VERIFIED`, `SOURCE-VERIFIED`).
- **USB xHCI / PHY:** MAC `0x1fab0000`/`0x3e00`, IPPC `0x1fab3e00`/`0x100`, `GIC_SPI 33`; PHY `0x1fad0000`/`0x1fff` (`airoha,an7581-usb-phy`, `STOCK-VERIFIED`, `SOURCE-VERIFIED`).
- **PCM / ZSI / ISI:** `pcm0` `0x1fbd0000`/`0x1000` (`GIC_SPI 27`, stock `pcm-interface-control = 0xf5071306`), `pcm1` `0x1fbd2000`/`0x1000` (no IRQ), `zsi0`/`isi0` `0x1fbd1000`/`0x1000` (`STOCK-VERIFIED` base; no Linux drivers).
- **I2S / AFE:** `0x1fbe2200`/`0xfc`, `0x1fbe2e00`/`0x114`, `GIC_SPI 48` (`STOCK-VERIFIED` base; no EN7523 driver).
- **I2C Slave:** `0x1fbe3300`/`0x10`, `dev0=0x60`, `dev1=0x62`, `GIC_SPI 28` (`STOCK-VERIFIED`; no Linux driver).
- **RBUS (`0x1fa00000`/`0x1000`):** `TIMEOUT_STS0`, `TIMEOUT_STS1`, `BUS_UTIL_CNT`, `rdbypass` exist in stock symbols/BL2 strings; **exact register offsets undecoded** (`HYPOTHESIS`).
- **Internal SRAM (`0x1fa40000`, `0x08000000`, `0x1efc0000`, `0x1e880000`, `0x1fbe3000`):** listed in stock `econet,ecnt-sram`; exact sub-block partitioning **undecoded** (`HYPOTHESIS`).
