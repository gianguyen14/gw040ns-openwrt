# DP7.2 — Complete BL31 (TF-A v2.1) SMC Service Inventory

Static AArch64 disassembly of `bl31_or_bl32.bin` (`32,896 B`, TF-A `v2.1(release):V7_3_267_700_verify_20240123_v099-dirty`, linked at **`VA = 0x80003000 + file_off`** inside `atf-reserved-memory@80000000` `0x40000`).
Zero SMC calls were invoked on production hardware.

---

## 1. Complete `rt_svc_descs` Runtime Service Table (`STOCK-VERIFIED`)

Located at **`0x80009820..0x8000987f`** (`file 0x6820..0x687f`). **Only 3 runtime services exist** (no OP-TEE/TOS, no OEM service, no Trusted App service):

| Entry VA | OEN Range | Call Type | Service Name | `init()` | `handle()` |
|---|---|---|---|---|---|
| `0x80009820` | `2..2` | `1` (Fast) | `ecnt_sip_svc` | `0x0` | `0x80004a64` |
| `0x80009840` | `0..0` | `1` (Fast) | `arm_arch_svc` | `0x0` | `0x800061a0` |
| `0x80009860` | `4..4` | `1` (Fast) | `std_svc` (PSCI) | `0x80006254` | `0x80006278` |

---

## 2. `ecnt_sip_svc` (`0x80004a64`) & `ecnt_plat_sip_handler` (`0x800049a4`) (`STOCK-VERIFIED`)

### Standard SiP Meta-Calls (`0x80004a64..0x80004ae0`)
| Function ID | Behavior | Return Value |
|---|---|---|
| `0x8200ff00` | `SIP_SVC_CALL_COUNT` | `0xa` (`10`) |
| `0x8200ff01` | `SIP_SVC_UID` | `0xcfa3def6`, `0x52403319`, `0x189377a1`, `0x205920c3` |
| `0x8200ff03` | `SIP_SVC_VERSION` | `(major=0, minor=1)` |

### Vendor SiP Calls (`ecnt_plat_sip_handler` @ `0x800049a4..0x80004a60`)
Privilege gate: `tbz w21, #0, unhandled` (`0x800049e0`) enforces **`is_caller_non_secure(flags)`**; for SMC32 calls (`bit 30 == 0`), `0x800050b8` zero-extends `w1..w4` to 64 bits. **ONLY 3 Function IDs are dispatched**; all others print `ecnt_plat_sip_handler: unhandled SMC (0x%x)` and return `-1` (`SMC_UNK`):

| Function ID | Handler VA | Arguments (`x1`, `x2`, `x3`) | Exact Disassembled Behavior | Danger / Safety |
|---|---|---|---|---|
| **`0x82000001`** | `0x800050e8` | `x1 = 4-byte ASCII sub-cmd` | Dispatches **3 sub-commands** (any other returns `-2`):<br>1. **`x1 = 0x54534554` (`"TEST"`)** -> `0x80004f78`: returns `0` (no-op).<br>2. **`x1 = 0x59454b53` (`"SKEY"`)** -> maps `x2` (phys addr, `x3` len rounded up to 4 KiB) via `mmap_add_dynamic_region` (`0x80003320`), calls `efuse_write_secure_key` (`0x80004d90`), unmaps (`0x80003354`).<br>3. **`x1 = 0x44494b50` (`"PKID"`)** -> `0x80004d3c`: packs `(x2 & 0xff, x3 & 0xff)` into 32-bit word (`x3==0 ? (x2&0x1f)<<4 : ((x2&0x1f)<<9)\|(x3<<3)`) and calls **`efuse_write_data(row=0, buf)` (`0x80004c00`)**! | **EXTREME DANGER!** `"SKEY"` and `"PKID"` **PERMANENTLY PROGRAM HARDWARE eFUSES** (via `0x1fbf8208..0x1fbf821c` + VPP rail `0x1fbf0200`/`0x1fbf0214`). **NEVER CALL `0x82000001` ON SILICON!** |
| **`0x82000002`** | `0x80005254` | *(ignored)* | Literally `mov x0, #-1; ret`. Unimplemented stub. | Safe no-op (`SMC_UNK`) |
| **`0x82000301`** (`AIROHA_SIP_AVS_HANDLE`) | `0x800051ac` (`ecnt_avs_handler`) | `x1 = op (0 or 1)`, `x2 = iddq_threshold` | 1. Reads cached eFuse byte **`0xbb`** (`0x80004f80(0xbb)` from BL31 RAM cache `0x8000ca78`, populated at boot by `0x80004fa0` reading eFuse rows `0x00..0xbf`). This byte is the silicon **IDDQ** value (`0..255`).<br>2. If `w2 != 0xffffffff` and `(u32)w2 >= iddq`, returns `iddq` immediately **without touching any PLL** (this is how stock `CpuPower.ko` `cpu_get_iddq` safely reads IDDQ by passing `x1=0, x2=0x100`!).<br>3. Otherwise:<br>   - **`x1 == 0`**: reads current ARMPLL freq via `0x80005664`, saves it to `0x8000c390`, calls `0x80005718(idx=0)` to drop ARMPLL to **500 MHz**, returns `iddq \| status`.<br>   - **`x1 == 1`**: loads saved `oriarmpll` from `0x8000c390` (prints `Warning : Can not get the correct oriarmpll !!` if `0`), converts to index via `cpu_freq_enum_get` (`0x80005564`), calls `0x80005718(idx)` to restore original frequency.<br>   - **Any other `x1` (including upstream Linux `0xddddddd1` / `0xddddddd2`!)**: prints `Warning : ecnt_avs_handler r1 not support` and returns **`-2`**! | **CRITICAL FINDING FOR CLAUDE:** GW040-NS stock BL31 does **NOT** implement `AIROHA_AVS_OP_FREQ_DYN_ADJ` (`0xddddddd1`) or `AIROHA_AVS_OP_GET_FREQ` (`0xddddddd2`)! Upstream `clk-en7523.c` SMC CPUFreq calls will fail with `-2` on this BL31! |

### BL31 Built-in ARMPLL Frequency Table (`0x80009404` / `0x80009450` / `0x8000945a`, `STOCK-VERIFIED`)
Used by `0x80005564` (`cpu_freq_enum_get`), `0x80005664` (`get_armpll`), and `0x80005718` (`set_armpll`):

| Index | Frequency | `PCW_20M` (`0x1fa202ac[30:24]`) | `PCW_25M` (`0x1fa202a8[30:24]`) |
|---:|---:|---:|---:|
| `0` | `500 MHz` | `0x32` (`50`) | `0x28` (`40`) |
| `1` | `550 MHz` | `0x37` (`55`) | `0x2c` (`44`) |
| `2` | `600 MHz` | `0x3c` (`60`) | `0x30` (`48`) |
| `3` | `650 MHz` | `0x41` (`65`) | `0x34` (`52`) |
| `4` | `700 MHz` | `0x46` (`70`) | `0x38` (`56`) |
| `5` | `750 MHz` | `0x4b` (`75`) | `0x3c` (`60`) |
| `6` | `800 MHz` | `0x50` (`80`) | `0x40` (`64`) |
| `7` | `850 MHz` | `0x55` (`85`) | `0x44` (`68`) |
| `8` | `900 MHz` | `0x5a` (`90`) | `0x48` (`72`) |
| `9` | `950 MHz` | `0x5f` (`95`) | `0x4c` (`76`) |

Notice the ceiling in this BL31 build is **`950 MHz`** (`armpll(500~950MHz)`), matching `0x1fa20254` bit 19 (`isXtal25M`), `0x1fa20264` (`PLLRG_PROTECT` key `0x80`), `0x1efbe640` (`0x12` unlock), and `0x1efbe7c0[10:9]` (`1=ARMPLL`, `3=PLL2`).

---

## 3. `arm_arch_svc` (`0x800061a0`) & `std_svc` / PSCI (`0x80006278`, `0x8000758c`) (`STOCK-VERIFIED`)

### `arm_arch_svc` (`0x800061a0..0x80006250`)
- `0x80000000` (`SMCCC_VERSION`): returns `0x10001` (**SMCCC v1.1**).
- `0x80000001` (`SMCCC_ARCH_FEATURES`): supports `0x80000000`, `0x80000001`, and `0x80008000` (`ARCH_WORKAROUND_1`, checked via `0x80008360`); returns `-2` for `0x80007fff`, `-1` otherwise.
- `0x80008000` (`SMCCC_ARCH_WORKAROUND_1`): handled inline (returns immediately via `0x800061f0`).

### `std_svc` (`0x80006278`) & `psci_smc_handler` (`0x8000758c`, jump tables `0x800096f8` & `0x80009710`)
- Meta-calls: `0x8400ff00` (count = `0x12`), `0x8400ff01` (UID `108d905b-47e8-f863-fbc0-2daee2f64156`), `0x8400ff03` (version `0.1`).
- **PSCI 32-bit (`0x84000000..0x84000014`) supported calls:** `0x00` (`PSCI_VERSION` -> `0x10001`, PSCI 1.1), `0x01` (`CPU_SUSPEND`), `0x02` (`CPU_OFF`), `0x03` (`CPU_ON`), `0x04` (`AFFINITY_INFO`), `0x05` (`MIGRATE`), `0x06` (`MIGRATE_INFO_TYPE`), `0x07` (`MIGRATE_INFO_UP_CPU`), `0x08` (`SYSTEM_OFF` -> prints `MTK System Off: operation not handled.`), `0x09` (`SYSTEM_RESET` -> **triggers APB WDT `0x1fbf0100`/`0x1fbf012c`/`0x1fbf0138` at `0x80005d70`**), `0x0a` (`PSCI_FEATURES`), `0x0d` (`CPU_FREEZE` / `CPU_DEFAULT_SUSPEND`), `0x0e` (`NODE_HW_STATE`), `0x12` (`SYSTEM_RESET2` / `STAT_RESIDENCY`), `0x13` (`MEM_PROTECT`), `0x14` (`MEM_PROTECT_CHECK_RANGE`). Unsupported (`-1`): `0x0b`, `0x0c`, `0x0f`, `0x10`, `0x11`.
- **PSCI 64-bit (`0xc4000001..0xc4000014`) supported calls:** `0x01`, `0x03`, `0x04`, `0x05`, `0x07`, `0x0d`, `0x0e`, `0x12`, `0x14` (others return `-1`).

---

## 4. BL31 MMIO Footprint & Static `mmap_region` Table (`STOCK-VERIFIED`)

Static `mmap_region` table @ `0x800091f8` (`file 0x61f8`) maps 3 regions:
1. `0x80002000`, size `0x20000` (attr `0x0a` — BL31 DRAM RW/exec)
2. `0x10000000`, size `0x10000000` (attr `0x08` — full SoC device MMIO `0x10000000..0x1fffffff`)
3. `0x09000000`, size `0x01000000` (attr `0x08` — GICv3 `0x09000000..0x09ffffff`)

Every single MMIO register touched by BL31 code (extracted via full `mov`/`movk` scan of `0x80003000..0x80008eff`):
- **CPU cluster power/PSCI:** `0x1efbc01c`, `0x1efbe03c` (`|= 0x3000`), `0x1efbe640`, `0x1efbe7c0`
- **Chip-SCU PLL/XTAL:** `0x1fa201e0`, `0x1fa20254`, `0x1fa20264`, `0x1fa202a8`, `0x1fa202ac`, `0x1fa202b0`
- **NP-SCU loglevel magic:** `0x1fb000b4`, `0x1fb00244` (`"ECNT"` = `0x544e4345`)
- **Misc early init:** `0x1fbe2e04` (`|= 0x1000` at `0x80005458`)
- **UART1 console:** `0x1fbf0000`
- **APB Timer 3 / Watchdog (`SYSTEM_RESET`):** `0x1fbf0100`, `0x1fbf012c`, `0x1fbf0138`
- **eFuse Controller & VPP GPIO/PWM:** `0x1fbf8208`, `0x1fbf8210..0x1fbf821c`, `0x1fbf8230..0x1fbf823c`, `0x1fbf0200`, `0x1fbf0214`
