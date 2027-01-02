# DP7.1 — Hidden Engines & Exhaustive P2 Silicon Audit (EN7523 / GW040-NS)

Continues from [DP7-HARDWARE-INVENTORY.md](DP7-HARDWARE-INVENTORY.md). Pure static RE & source audit (zero production edits, zero MMIO writes, zero builds).

Sources scanned:
- Decompressed `G040E5` `kernel_fit.bin` (`7.3 MiB`, Linux `4.4.115`)
- All `G040E5` `/lib/modules/*.ko` (excluding 9 MiB `mt7916_ap.ko` Wi-Fi driver)
- `mtd0.bin` (`BL2`), decompressed `BL31` (`32,896 B` TF-A v2.1), decompressed `BL33` (`262,488 B` U-Boot `2014.04-rc1`)
- `airoha-linux` `6.18.64` (`264e0299709f3431d48834232251c53ff9148088`) & `dp7-research` (`5719107f8eb35afe922700894bf4b84694f049a152ab1f617f592df5834566ac`)

---

## P2 Exhaustive Checklist (No Assumption of Existence)

| Category | Finding on EN7523 / GW040-NS | Evidence | Action for Claude |
|---|---|---|---|
| **Hardware Checksum** | Exists inside **FE / QDMA TX/RX** (`uco`, `tco`, `chksumOffload`, `chksumFault` in `tso2.ko` & `ifc.ko`) and already active in OpenWrt `airoha_eth`. No standalone checksum DMA engine found. | STOCK-VERIFIED, SILICON-VERIFIED | Already active |
| **Packet Parser / Classifier** | **Real HW engine: IFC (`ifc.ko`)** inside FE (`0x1fb50200..0x1fb5023c`). 48 fields incl. `UDF0..15`, LUT0/LUT1, 16 actions, 16 hit counters. See [DP7.1-IFC-REVERSE.md](DP7.1-IFC-REVERSE.md). | STOCK-VERIFIED, SOURCE-VERIFIED | Prototype ARP/control-plane VIP first |
| **Traffic Policing & Scheduling** | Three layers: (1) **QDMA** 32-ch SP/WRR (`qdma_lan/wan/qos`, `ratelimit`, `meter_mapping_state`, `acnt0/1`); (2) **PPE meters** (`ppeMeterBindInfoHandler`); (3) **Switch MT7530** egress shaper `0x1040+p*0x100`, ingress limiter `0x1800+p*0x100`, storm meter `0x201c+p*0x100` (ineffective in DP4.5.1 loop test), MAC limit `0x200c+p*0x100`. | STOCK-VERIFIED, SILICON-VERIFIED (storm meter ineffective) | Expose MAC limit & verify QDMA/switch interaction |
| **Multicast Replication** | Stock `hw_nat.ko` (`MulticastHandler`, `ecnt_multicast_hwnat_list_upate`), `xpon_igmp.ko`, `ecnt_br_multicast_ppe_ex_hook`, `tc3162/igmp_hwnat`. Switch MDB snooping already works in `mt7530`. | STOCK-VERIFIED | Audit PPE MC vs bridge snooping later |
| **VLAN Acceleration** | Stock `ponvlan.ko`, `vlantag_ct.ko`, `ponmacfilter.ko`. Hardware VLAN push/pop/QinQ exists in FE/PPE/Switch and `mt7530` + `airoha_ppe`. | STOCK-VERIFIED, SILICON-VERIFIED | Already active for PPPoE VLAN 226 |
| **Packet Timestamping / IEEE 1588 PTP** | **NOT PRESENT.** Stock symbols `ptp_init`, `get_ptp_dummy_iddq`, `get_ptp_pdid`, `set_ptp_high/low/dis`, `ptp_therm` refer exclusively to MediaTek **Performance/Thermal/Power (PVT/AVS)** — **zero** `1588`/`HWTS`/`hw_ts` hits anywhere! | STOCK-VERIFIED (negative) | Do not search for IEEE 1588 |
| **Memory Compression / Decompression** | `GET_SHARE_UNZIPMEM_SEL` / `SET_SHARE_UNZIPMEM_SEL` exist in stock ksymtab (adjacent to `SCU_RST_ACC_CHK_BMA`, `l2c` size). **No standalone HW LZMA/zlib/gzip engine** found (`BL2` uses software LZMA). `UNZIPMEM_SEL` appears to be a shared SRAM bank mux (`HYPOTHESIS`). | STOCK-VERIFIED, HYPOTHESIS | Do not treat as HW compressor |
| **Hardware Hashing** | Inside **EIP-93v2** (`0x1fb70000`: MD5, SHA-1, SHA-224, SHA-256, HMAC). Zero separate SHA/CRC32 DMA engine found. Cortex-A53 exposes ARM32 `CRC32` instruction (`HWCAP2_CRC32`). | STOCK-VERIFIED, SILICON-VERIFIED (`crc32`) | Use EIP-93 (staged in `feat/dp6-crypto`) + NEON |
| **Secure Storage / OTP / eFuse** | **Real eFuse controller** accessed only via **BL31** (`efuse_read_data`, `efuse_write_data`, `efuse_read_secure_key`, `efuse_write_secure_key`). Thermal cal exposed read-only at `0x1efbdf20..0x1efbdf28`. `ROTPK` **not deployed** in BL2. No EN7523 NVMEM driver. | STOCK-VERIFIED | Read-only only; never write eFuse |
| **Bus Monitors & Debug Engines** | **RBUS** (`0x1fa00000`: `ENABLE_BUS_UTIL`, `GET_BUS_UTIL_CNT`, `IS_BUS_UTIL_DONE`, `TIMEOUT_STS0/1`, `ecnt_enable_rdbypass`). **GDUMP** (`0x1fbf9000`: dual role — GDMP SRAM PSE extension `0x74=3` + mode select). **PMU** (`PPI 7`). **No separate CoreSight ETM/TMC DT node**. | STOCK-VERIFIED, SOURCE-VERIFIED | See [DP7.1-RBUS-GDUMP.md](DP7.1-RBUS-GDUMP.md) |
| **Power Management & Thermal Protection** | `thermal_phy@1efbd000` + `Chip-SCU 0x2f0` + **BL31 AVS SMC** (`0x82000301`, `AVSMON_ADC`, `Vcore_ADC`, DAC tracking). Stock has **no** thermal throttling; OpenWrt `402-08` is read-only (`95°C` hot trip). `CLK_PER_ICG_ENABLE/1` clock gating exists in SCU. | STOCK-VERIFIED, SILICON-VERIFIED (`402-08`) | Keep `402-08`; gate CPUFreq on pkgid |
| **Unknown Coprocessors / Internal FW** | **Only 2 internal programmable domains** found: (1) **NPU** (4× RV32 cores, `npu_rv32.bin`, `0x1e800000`/`0x1e900000`); (2) **MT7916 Wi-Fi MCU** (external PCIe). Stock kernel mentions **`TCSUPPORT_NPU_TUNNEL_OFFLOAD_VAL`** (compile flag only — no tunnel opcode seen in `npu.ko`). No DSP, no voice CPU, no second ARM core cluster. | STOCK-VERIFIED | Keep vendor NPU FW / track OpenNPU |

---

## Previously Unmapped 4 KiB MMIO Pages Found by Exhaustive Scan

Scan of `g040e5_kernel.bin`, `mtd0.bin`, `BL31`, `BL33`, and 39 stock `.ko` files surfaced **38 unique 4 KiB pages**. Notable pages **outside** the original 35-block inventory:

| Page | Hit Source | Likely Identity | Evidence |
|---|---|---|---|
| `0x1e820000`, `0x1e821000`, `0x1e824000`, `0x1e825000`, `0x1e828000`, `0x1e82a000`, `0x1e834000`, `0x1e860000` | `mtd0_bl2` | Inside NPU/L2/boot region (`0x1e800000..0x1e85ffff` + `0x1e860000` boundary) | STOCK-VERIFIED, HYPOTHESIS |
| `0x1fa27000`, `0x1fa2d000`, `0x1fa2f000` | `g040e5_kernel` | Inside Chip-SCU / SerDes / strap window (`0x1fa20000..0x1fa2ffff`; `0x1fa2ff24` & `0x1fa2ff30` already in stock DTS) | STOCK-VERIFIED, HYPOTHESIS |
| `0x1fa84000` | `g040e5_kernel` | Inside `usb_pcs`/XSI SerDes range (`0x1fa80000..0x1fa8ffff`) | STOCK-VERIFIED, HYPOTHESIS |
| `0x1fb22000`, `0x1fb26000` | `mtd0_bl2` | Adjacent to `dramc` (`0x1fb24000`) & `ddrphy` (`0x1fb28000`) — EMI/DRAMC NAO sub-blocks initialized by `EN7523DRAMC V0.6` | STOCK-VERIFIED, HYPOTHESIS |
| `0x1fb90000` (range `0x1fb90000..0x1fb93fff`, 16 KiB) | `g040e5_kernel` | Static kernel resource table entry (`0x1fb90000..0x1fb93fff`); **undecoded** (possible legacy ATM/PTM/xDSL/misc) | STOCK-VERIFIED, HYPOTHESIS |
| `0x1fc00000` (range `0x1fc00000..0x1fc077c0`) | `g040e5_kernel` | Boot/XIP flash or peripheral alias table (`0x1fc00000..0x1fc077c0`); **do not write** | STOCK-VERIFIED, HYPOTHESIS |

Complete machine-readable coverage: [DP7.1-MMIO-COVERAGE.json](DP7.1-MMIO-COVERAGE.json).

---

## Key Negative Results (Saves Claude Time)

1. **No IEEE 1588 hardware timestamping** (`ptp` = PVT/AVS).
2. **No standalone HW LZMA/GZIP/CRC32/SHA engine** (`UNZIPMEM` is a memory mux; hashing is in EIP-93v2; CRC32 is CPU ISA).
3. **No EN7523 NPU tunnel offload firmware support verified** (`NPU_TUNNEL_OFFLOAD` symbol only; `npu.ko` exposes Wi-Fi mailboxes only).
4. **No hidden DSP/audio coprocessor** beyond unused `pcm`/`i2s`.
