# DP7.2 — Unknown Silicon Blocks & MMIO Archaeology (EN7523 / GW040-NS)

Continues from [DP7.1-HIDDEN-ENGINES.md](DP7.1-HIDDEN-ENGINES.md) and [DP7.1-MMIO-COVERAGE.json](DP7.1-MMIO-COVERAGE.json) (commit `49e8b571bef1528a74b74a38d9ea30dc6f15ab1698b7e667988c06bfab491344`).
Pure static RE & binary archaeology (zero production edits, zero firmware builds, zero MMIO writes).

## Reproducible Binary Base Mappings Established in DP7.2

| Binary | Size | Link / VA Mapping | Exact Anchor Proof |
|---|---|---|---|
| `g040e5_kernel.bin` (Linux `4.4.115`, ARM32) | `7,376,896 B` | `VA = file_off + 0xc0088000` (both `.text` & `.rodata`) | `__ksymtab` @ `0x644884` (`ENABLE_BUS_UTIL` fn `0xc00a665c` -> file `0x1e65c`, str `0xc06ddf68` -> file `0x655f68`) |
| `mtd0.bin` (`BL2`, ARM32 + Thumb-2) | `524,288 B` | Pre-BL2 stub `0x0000..0x0bff`; **BL2 starts @ `0x0c00`, `VA = 0x08000000 + (file_off - 0xc00)`** | `0x1e823990` (file `0x3990`) loads `0x0801a3fb` -> file `0x1affb` (`\r\nERROR !!! Rbus timeout happended before !!!`) |
| `bl31_or_bl32.bin` (TF-A v2.1, AArch64 EL3) | `32,896 B` | **`VA = 0x80003000 + file_off`** | Pointer @ `0x6438` = `0x800093c4` -> file `0x63c4` (`"armpll(500~950MHz)"`) |
| `npu_rv32.bin` (MediaTek `MD32RV` RV32IMC) | `60,552 B` | **`VA = 0x84000000 + file_off`** | Byte-identical across `G040E5` & `42X6` (`sha256: 672713bed56b29fe...`); `.data` (`npu_data.bin`, `712 B`, `546d7e0bcf97b7d7...`) at `0x1e900000` |
| Stock DTB (`G040E5` `fdt@1.bin` vs `42X6` `dtb_0xfc.dtb`) | `7,961 B` | Identical (`0` diff lines) | Confirmed via `dtc -I dtb -O dts` + `difflib.unified_diff` |

---

## 1. Resolution of All 14 Undecoded Regions from DP7.1

| DP7.1 Undecoded Range | DP7.2 Resolution | Concrete Evidence (Offsets & Disassembly) | Confidence | Usefulness |
|---|---|---|---|---|
| **`0x1fb90000..0x1fb93fff`** | **Dead legacy MIPS USB 3.0 xHCI (`'u3h'`)** | `g040e5_kernel.bin` @ `0x6fb52c` static `struct resource` (`start=0x1fb90000, end=0x1fb93fff, name=0xc06acb60 -> "u3h"`). Matches `en751221/1627/28/80.dtsi` `usb@1fb90000`. On EN7523, xHCI moved to `0x1fab0000`. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` | **Dead legacy code on EN7523 — ignore** |
| **`0x1fa84000` (`0x1fa84700..0x1fa847ff`)** | **Dead legacy MIPS xHCI `'ippc'` in stock kernel; `multi_sgmii` on AN7552/AN7581** | `g040e5_kernel.bin` @ `0x6fb548` paired with `'u3h'` (`start=0x1fa84700, end=0x1fa847ff, name=0xc06acb64 -> "ippc"`). On EN7523, xHCI IPPC moved to `0x1fab3e00`. Meanwhile `an7552.dtsi:738`, `an7581.dtsi:465`, `an7583.dtsi:801` place `multi_sgmii` at `0x1fa84000`. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` | **Not used by EN7523 DTS — do not map** |
| **`0x1e820000`, `0x1e821000`, `0x1e824000`, `0x1e825000`, `0x1e828000`, `0x1e82a000`, `0x1e834000`, `0x1e860000`** (8 pages) | **NOT MMIO peripherals — BL2 runtime `.data`/`.bss`/stack inside 384 KiB NPU Packet SRAM (`0x1e800000..0x1e85ffff`)** | `mtd0.bin` BL2 ARM32 entry @ `0x080000ac..0x080000e8` (file `0x0cac..0x0ce8`): zeroes `0x1e820000..0x1e833fff` (`0x14000` B), zeroes `.bss` `0x1e8255c0` (`len=0xe1e0`), copies `.data` from `0x0801c000` (`len=0x15aa`) to `0x1e820000`; stack top at `0x1e860000`. After Linux boots, `npu_rv32.bin` owns `0x1e800000..0x1e85ffff`. | `STOCK-VERIFIED` | **Owned by BL2 at boot, NPU at runtime — never allocate to CPU** |
| **`0x1fb22000`** | **`DRAMC_NAO` (Non-Always-On DRAMC calibration/status bank, 8 KiB)** | `mtd0.bin` `EN7523DRAMC V0.6` remapper @ `0x0800a39c..0x0800a3b4` (file `0xaf9c..0xafb4`) indexes literal table @ `0x080194fc` (file `0x1a0fc`): `[0x1fb22000, 0x1fb24000, 0x1fb28000, 0x1fb26000]` for logical banks `0x20000`, `0x30000`, `0x40000`, `0x50000` (`offset = addr & 0x1fff`). Cross-checked against `airoha-dramc.c:71-92`. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` | **Boot-only calibration/status; `airoha-dramc.c` telemetry needs only AO `0x1fb24000`/`0x1fb28000`** |
| **`0x1fb26000`** | **`DDRPHY_NAO` (Non-Always-On DDRPHY calibration/status bank, 8 KiB)** | Index `3` (`0x50000..0x51fff`) in `mtd0.bin` `u4DramcRegAddr` table @ `0x080194fc` (file `0x1a108`). | `STOCK-VERIFIED`, `SOURCE-VERIFIED` | **Boot-only calibration/status — do not write at runtime** |
| **`0x1fa27000`** | **False positive (non-MMIO data/table noise)** | Only 2 raw hits across all binaries: `g040e5_kernel.bin` @ `0x520a08` (`0x1fa2771e`, odd address inside binary table) and `bl33_uboot.bin` @ `0x23584` (`0x1fa27cf8` inside high-entropy table `8530efd4 051d8804 ...`). Zero code or DT references. | `STOCK-VERIFIED` (negative) | **Not a hardware block** |
| **`0x1fa2d000`** | **False positive (non-MMIO scan noise)** | Zero 4-byte aligned code or DT references in `g040e5_kernel.bin`, `mtd0.bin`, `BL31`, `BL33`, or stock DTB. | `STOCK-VERIFIED` (negative) | **Not a hardware block** |

**Result:** **14 / 14** undecoded DP7.1 regions are now resolved (10 decoded to exact hardware/software identity, 2 reclassified as dead legacy MIPS artifacts, 2 eliminated as false-positive scan noise).

---

## 2. Resolution of Partially Decoded & Newly Discovered Blocks

### A. Previously Partially Decoded Regions Resolved in DP7.2

| Range | DP7.1 Status | DP7.2 Resolution & Proof | Confidence |
|---|---|---|---|
| **`0x1efbc800` (`0x10`/`0x14`)** | `partial` (misguessed as `avs_aux`) | **`econet,ecnt-cpu_top`** (`cpu_top@1efb0000` in stock DTB!). Controls `enable_bufferable` (`+0x00` bit 0), `rbus_pending` (`+0x00` bit 1, bits `[9:2]` = addr `[31:24]`, `+0x10` = cnt), and `rdbypass` (`+0x04` cfg/cmd_fifo/rcmd_fifo, `+0x08` mask, `+0x0c` cnt). See [DP7.2-RBUS-REVERSE.md](DP7.2-RBUS-REVERSE.md). | `STOCK-VERIFIED` |
| **`0x1fa00000` (`0x1000`)** | `partial` (offsets unknown) | **`econet,ecnt-rbus`**: 33 registers decoded (`BUS_UTIL` `+0xa0..0xb0`, `TIMEOUT` `+0xd0..0xe0`, `Block_en`/`Block_Mask`/`Block_Cnt0..6`/`WtBuff0..7`/`WB_ValidBits`/`DMA_Port0..6` `+0xec..0x14c`). See [DP7.2-RBUS-REVERSE.md](DP7.2-RBUS-REVERSE.md). | `STOCK-VERIFIED` |
| **`0x1fa40000` (`32 KiB`)** | `partial` (`sram0`) | **`GDUMP SRAM` (`gdmpSram`)** — `ecnt-sram` `reg[0]` (`get_gdmpSram_base` @ `0xc00a4664`, `get_gdmpSram_data` @ `0xc00a4cc0`). Backing 32 KiB SRAM used by `0x1fbf9000` (`0x74=3`) to extend FE PSE pool! | `STOCK-VERIFIED` |
| **`0x08000000` (`256 KiB`)** | `partial` (`sram1`) | **BL2 execution SRAM (`0x08000000..0x0803ffff`) & `L2C SRAM` slice 0** (`ecnt-sram` `reg[1]`, `l2c_sram_test` @ `0xc00a497c`). | `STOCK-VERIFIED` |
| **`0x1efc0000` (`256 KiB`)** | `partial` (`sram2`) | **Primary `L2C SRAM` window** (`ecnt-sram` `reg[2]`, `l2c_sram_read_test` @ `0xc00a4a0c`, `l2c_sram_write_test` @ `0xc00a4abc`, bounded by `get_l2c_sram_size()`). | `STOCK-VERIFIED` |
| **`0x1e880000` (`256 KiB`)** | `reserved` (`sram3`) | **`L2C SRAM` slice 2** (`ecnt-sram` `reg[3]`, adjacent to NPU). Keep reserved/unallocated to CPU. | `STOCK-VERIFIED` |
| **`0x1fbe3000` (`512 B`)** | `partial` (`sram4`) | **`I2C Slave SRAM`** (`ecnt-sram` `reg[4]`, `get_i2c_slave_sram_byte` @ `0xc00a4690`, `i2c_slave_sram_test` @ `0xc00a4960`). Backing buffer for `i2c_slave@1fbe3300`. | `STOCK-VERIFIED` |
| **`0x1fa2f000`** | `partial` | **Chip-SCU strap / PON-SCU window**: stock DTB explicitly maps `0x1fa2ff24` (`pon_phy`, 4 B) and `0x1fa2ff30` (`scu`, 16 B). | `STOCK-VERIFIED` |
| **`0x1fc00000` (`0x400000`)** | `noise_alias` | **Dead legacy MIPS `'tc3162'` NOR flash `map_info`** (`g040e5_kernel.bin` @ `0x6f6b78`: `name=0xc067d058 -> "tc3162"`, `size=0x400000`, `phys=0x1fc00000`). Unused on EN7523 SPI-NAND. | `STOCK-VERIFIED` |

### B. Brand-New Silicon Blocks Discovered in DP7.2 (Not in DP7/DP7.1 35-Block Inventory!)

| Address | Block Name | Discovery Source | Semantics & Safety | Confidence |
|---|---|---|---|---|
| **`0x1fbf8200`** (`0x1fbf8208..0x1fbf823c`) | **Hardware eFuse Controller** | `BL31` (`0x80004ae4..0x80004cc8`) | `0x1fbf8208` ctrl/status (`BIT(30)` busy, `[24:16]` addr, `BIT(30)\|BIT(6)` read trigger); `0x1fbf8210..0x1fbf821c` 128-bit write data; `0x1fbf8230..0x1fbf823c` 128-bit read data. Writes toggle `0x1fbf0200`/`0x1fbf0214` (VPP rail). **EL3-only; NEVER write!** | `STOCK-VERIFIED` |
| **`0x1efbc01c`** | **CPU Cluster Power / Reset / WFI Control** | `BL31` (`0x80005454`, `0x80005af4`, `0x80005b80`, `0x80005c30`) | Used by BL31 PSCI `cpu_on`/`cpu_off` for secondary core power-clamp release and WFI polling (`1 << (24 - 2*cpu)`). **EL3-only; do NOT touch from Linux.** | `STOCK-VERIFIED` |
| **`0x1ec00000..0x1ec12290`** | **NPU-Internal Fabric & Sub-Engines** (Cluster `0x1ec08000`, Debug CSR `0x1ec08800`, PLIC `0x1ec09000`, 64× HW Mutex `0x1ec09800`, 256-entry HW Table Engine `0x1ec00000..0x1ec0b400`, Mailbox/Bridge/MIB `0x1ec0c000`, Host Adaptor `0x1ec0d100`, Boot UART `0x1ec10000`, Timer0 `0x1ec10100`, Bridge Debug `0x1ec12290`) | `npu_rv32.bin` LUI disassembly + `OpenNPU` `includes/soc/en7523/global.h` & `regs.h` | Accessible from NPU RV32 cores (and host alias via `0x1e900000 + 0x308000..0x313000`, confirmed in `get_npu_dbg_csr` @ `0xc00a68f4` and `get_npu_hostadpt_reg` @ `0xc00a6920`). | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1fa90000`** (`0x1fa90030..0x1fa9003c`) | **PCIe0/1 Inbound SRAM Window Block** | Stock DTB `pcie@0x1fa91000` (`reg[2]`) + `OpenNPU` `global.h`/`regs.h` + `npu_rv32.bin` | `0x1fa90030/34` (`PCIE1_WIN_BASE/END`) and `0x1fa90038/3c` (`PCIE0_WIN_BASE/END`) expose NPU Packet SRAM to MT7916 Wi-Fi PCIe DMA. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |

---

## 3. Remaining Unresolved / Partially Resolved Regions (Honest Gap Log)

We do **not** claim artificial 100% decoding where binary evidence stops:

1. **`mt7530_switch` ACL table format (`0x1fb58000..0x1fb5ffff`)** — `partial`: MAC limit (`0x200c+p*0x100`) and basic MT7530 switching are decoded; vendor ACL table bit layout was not present in stock `G040E5` modules (ACL handled via `eth.ko` / switch register helpers not disassembled in full). *External evidence needed:* EN7523 switch datasheet or full `eth.ko` ACL ioctl disassembly.
2. **`pcm_zsi_isi` (`0x1fbd0000..0x1fbd4fff`) & `i2s_afe` (`0x1fbe2200`, `0x1fbe2e00`)** — `partial` / `EXTERNAL-BLOCKER`: No VoIP/audio `.ko` driver ships in `G040E5` or `42X6` (`BL31` sets `0x1fbe2e04 |= BIT(12)` at `0x80005458` during init, exact meaning of bit 12 undocumented). *External evidence needed:* EcoNet VoIP/PCM SDK source or datasheet.
3. **`i2c_slave` (`0x1fbe3300`, SPI 28)** — `partial`: Backing 512 B SRAM (`0x1fbe3000`) is decoded, and `ecnt_i2c_slave.ko` (`4,408 B`) exists in stock, but there is no use case on GW040-NS.
4. **NPU internal `0x1ec00000..0x1ec06fff` + `0x1ec0a000..0x1ec0b400` exact bitfields** — `partial`: Disassembly of `npu_rv32.bin` (`0x84004b90..0x84004c58`) proves a 256-entry 64-bit hardware table (`0x1ec0a800 + idx*8`, trigger/cfg `0x1ec0b400`, status `0x1ec0a008`, shadow banks `0x1ec00000/1c00/2c00`), likely NPU Packet/Buffer/BA acceleration lookup hardware. *External evidence needed:* Airoha EN7523 NPU internal databook or full decompilation of `0x84004b90..0x84005100`.
5. **Cross-firmware comparison (`G040E5` vs `42X6`):** Both stock firmwares have byte-identical DTBs (`0` diff lines), byte-identical `npu_rv32.bin` and `npu_data.bin`; `42X6` only adds software/ISP modules (`speedtest.ko`, `vt_btn.ko`, `vtkproxy.ko`, `vt_session_limit.ko`, `xt_tls.ko`), revealing no additional EN7523 hardware blocks.
