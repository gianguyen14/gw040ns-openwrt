# DP7.2 — NPU Architecture, Internal Fabric & 39 MiB Reserved DRAM Audit

Sources analyzed:
- Stock `npu_rv32.bin` (`60,552 B`, SHA-256 `672713bed56b29fe...`) & `npu_data.bin` (`712 B`, SHA-256 `546d7e0bcf97b7d7...`) — **byte-identical** between `G040E5` and `42X6` (`STOCK-VERIFIED`).
- Stock DTB (`G040E5` `fdt@1.bin` and `42X6` `dtb_0xfc.dtb`, `0` diff lines).
- OpenWrt `overlay/target/linux/airoha/dts/en7523.dtsi`, `en7523-vnpt-gw040ns.dts`, and `airoha_npu_en7523.c`.
- `ext-kiwironic/OpenNPU` (`includes/soc/en7523/global.h`, `includes/soc/regs.h`, `src/linker/v1/linker.ld`, `docs/port.md`, `docs/mailbox.md`).

---

## 1. NPU Instruction Architecture & Firmware Capabilities (`STOCK-VERIFIED`)

Static scan via `riscv64-linux-gnu-objdump -D -b binary -m riscv:rv32 -M no-aliases` cross-referenced with `OpenNPU` (superseding the earlier heuristic `rv32_andes_study.py` label; full breakdown in [DP7.3-NPU-ISA.md](DP7.3-NPU-ISA.md)):
- **ISA:** **MediaTek `MD32RV` RV32IMC + vendor extensions** (**`1,183` non-RV32IMC instruction occurrences / `917` unique 32-bit encodings** across `18,316` `.text` instructions: `607` `op=0x67` branch-imm, `536` `op=0x33` bitmanip/scaled-add/clz, `38` `op=0x0b` post-inc load/store, and `2` `op=0x0f, f3=4` `0x0005400f` `md.cache.op a0`). Earlier DP7.2 heuristic scanning mislabeled these cores "Andes V5" (`669` hits) due to overlapping custom CSR numbers (`0x7c0`, `0x9c0`, `0x9e0..0x9f6`).
- **Toolchain signature:** `npu_data.bin` @ `0x1c4` carries `Dinkumware V6.40:0009` (MediaTek/vendor `MD32RV` RV32 SDK). Build date in `.rodata` (`0x8400dca7`): **`Nov 10 2022`**, version string (`0x8400e11d`): **`V1.001`**.
- **Boot PMA / Cache Table (`0x84000020..0x840000f8`, `MD32RV` custom CSRs `0x7c0`, `0x9c0`, `0x9dd/0x9df`, `0x9e0..0x9e6`, `0x9f0..0x9f6`):**
  - `0x00000000..0x00000400` (`0x360`)
  - `0x1c000000..0x1e800000` (Device/NC `0x0e0`)
  - **`0x1e800000..0x1e860000`** (**384 KiB NPU Packet SRAM — Cacheable `0x3e0`**)
  - `0x1e860000..0x20000000` (SoC MMIO — Device `0x0e0`)
  - `0x20000000..0x30000000` (PCIe BAR — Device `0x0e0`)
  - `0x30000000..0x30004000` (`0x0c0`)
  - **`0x80000000..0xc0000000`** (**Host DRAM — Cacheable `0x3e0`**)
- **Supported Wi-Fi chips in stock firmware strings:** `MT7915A`, `MT7915D`, `MT7916`.
- **Capabilities beyond Wi-Fi mailbox API (`STOCK-VERIFIED` negative result):**
  - String & disassembly audit of all `60,552 B` found **ZERO** `tunnel`, `ipsec`, `crypto`, `tr471`, `dba`, `l4s`, `vxlan`, `gre`, or `wireguard` strings/handlers!
  - Stock `V1.001` firmware is **strictly a Wi-Fi RX / BA-reorder / QDMA0-ring-6 / PPE offload image**. (Non-Wi-Fi services like `tr471`, `dba`, `l4s`, `tunnel` in `OpenNPU` target AN7581/AN7583 or custom open firmware — NOT stock EN7523 `npu_rv32.bin`.)

---

## 2. NPU-Internal Hardware Fabric & SoC Master Ownership (`STOCK-VERIFIED` + `SOURCE-VERIFIED`)

Direct `LUI` MMIO scan + disassembly of `npu_rv32.bin` cross-referenced with `OpenNPU` `includes/soc/en7523/global.h` & `regs.h`:

| Address | Subsystem | Role & Proof |
|---|---|---|
| `0x1e800000..0x1e85ffff` | **384 KiB NPU Packet SRAM** | Rings, tables, `0x1e85e000` diag page, `0x1e85f000` NDBG page (`OpenNPU` `port.md`). Exposed to MT7916 PCIe DMA via `0x1fa90030..0x1fa9003c`. |
| `0x1e900000..0x1e903fff` | **16 KiB NPU Local Data/BSS SRAM** | `npu_data.bin` (`712 B`) loaded at `0x1e900000`; `.bss` follows (`npu_rv32.bin` @ `0x8400de2d`: `Error: OVER GLB_VAR_SRAM_SIZE`). |
| `0x1ec00000..0x1ec06fff` & `0x1ec0a000..0x1ec0b400` | **NPU-Internal 256-Entry HW Lookup / Table Engine** | `npu_rv32.bin` @ `0x84004b90..0x84004c58`: writes 256×64-bit entries to `0x1ec0a800 + idx*8` + control `0x1ec0b400`; reads status `0x1ec0a008` and shadow banks `0x1ec00000`/`0x1ec01c00`/`0x1ec02c00`. Exact bitfields remain `partial`. |
| `0x1ec08000` / `0x1ec08800` | **NPU Cluster Ctrl / Live Debug CSRs** | Boot trigger/base (`+0x000..0x044`); per-core live PC/SP/RA (`0x1ec08800 + core*0x100`, host alias via `get_npu_dbg_csr` @ `0xc00a68f4`). |
| `0x1ec09000` / `0x1ec09800` | **NPU PLIC (128 src) / 64× HW Global Mutexes** | Per-hart IRQ routing & hardware lock primitives. |
| `0x1ec0c000` / `0x1ec0d100` | **NPU Mailbox, Bridge DMA, MIB, Host Adaptor** | Queues `0..3` (per-hart), queue `8` (NPU->host notify), `MIB(n)` at `+0x140`, Host Adaptor TX/RX rings at `0x1ec0d100`. |
| `0x1ec10000` / `0x1ec10100` | **NPU Boot UART & Timer0** | Internal UART & tick timer (hart 2 timer IRQ 18). |
| **`0x1fb30000..0x1fb30008`** | **External SoC GDMA Channel 0** | **HARDCODED in `npu_rv32.bin` @ `0x84005c8c..0x84005cd6`!** Writes `SA0` (`0x1fb30000`), `DA0` (`0x1fb30004`), `CT0` (`0x1fb30008` = `(len<<16)\|0x100023`), polls sentinel byte `0xff` at `dst+len`. **Definitive proof Linux MUST reserve GDMA ch0 (and ch1 per upstream) and NEVER assert global `EN7523_GDMA_RST`!** |
| **`0x1fb54000`** | **External SoC QDMA0 TX Ring 6** | Accessed directly by `npu_rv32.bin` (`7` LUI refs starting `0x84002fb4`) for Wi-Fi->PPE->GPON upload path. |
| `0x1fa20000`, `0x1fa90000`, `0x1fb00000`, `0x1fbf0000` | **Chip-SCU, PCIe Win, NP-SCU, UART1** | Clock/ID queries, PCIe SRAM window setup, debug prints. |

---

## 3. Complete 39 MiB OpenWrt Reserved DRAM Forensic Map (`0x84000000..0x86e00000`)

Comparing **stock `G040E5`/`42X6` DTB** (only **1 MiB** in `reserved-memory`: `npu_binary@84000000 0x100000`, with pkt/BA buffers allocated dynamically by `mt_whnat.ko`) against **OpenWrt `overlay/target/linux/airoha/dts/en7523.dtsi`** (**39 MiB** static `no-map` across 5 nodes, of which `en7523-vnpt-gw040ns.dts:103` binds ONLY `memory-region = <&npu_binary>, <&npu_pkt>`):

| Physical Range | Size | DTS Node | Bound by GW040-NS DTS? | Actual Observed Ownership | Confidence |
|---|---:|---|---|---|---|
| `0x84000000..0x8400ec87` | `59.1 KiB` | `npu_binary@84000000` (`10 MiB`) | **YES** (`&npu_binary`) | `npu_rv32.bin` `.text` + `.rodata` | `SILICON-VERIFIED` |
| `0x8400ec88..0x840cffff` | `~773 KiB` | *(inside `npu_binary`)* | YES | Firmware code headroom (matches `OpenNPU` `DRAM LENGTH = 0xd0000`) | `SOURCE-VERIFIED` |
| `0x840d0000..0x840dffff` | `64 KiB` | *(inside `npu_binary`)* | YES | 4× hart stacks (`16 KiB` each, `OpenNPU` `linker.ld`) | `SOURCE-VERIFIED` |
| `0x840e0000..0x840fffff` | `128 KiB` | *(inside `npu_binary`)* | YES | Top of stock 1 MiB (`0x100000`) `npu_binary` slice | `STOCK-VERIFIED` |
| **`0x84100000..0x849fffff`** | **`9 MiB`** | *(excess tail of `npu_binary`)* | Bound, **unreferenced** | **Unused headroom** vs stock `0x100000` (`npu_rv32.bin` has zero hardcoded refs above `0x8400ffff` — earlier `0x852e`/`0x85ba` naive hits were proven to be RVC `c.mv` opcodes!) | `SOURCE-VERIFIED` |
| `0x84a00000..0x84afffff` | `1 MiB` | *(gap — normal Linux RAM)* | No | Already available to Linux | `SOURCE-VERIFIED` |
| **`0x84b00000..0x84bfffff`** | **`1 MiB`** | `npu_flag@84b00000` | **NO** | Unreferenced `no-map` placeholder in `en7523.dtsi` (0 driver hits) | `SOURCE-VERIFIED` |
| `0x84c00000..0x84ffffff` | `4 MiB` | *(gap — normal Linux RAM)* | No | Already available to Linux | `SOURCE-VERIFIED` |
| **`0x85000000..0x865fffff`** | **`22 MiB`** | `npu_pkt@85000000` (`26 MiB`) | **YES** (`&npu_pkt`) | **Active NPU packet buffer pool** (`NPU_PKT_BUF_SIZE = 0x1600000`, `airoha_npu_en7523.c:95`, sent via mailbox `SET cmd 9`) | `SILICON-VERIFIED` |
| **`0x86600000..0x867fffff`** | **`2 MiB`** | *(inside `npu_pkt`)* | **YES** (`&npu_pkt`) | **Active BA reorder node pool** (`NPU_BA_NODE_SIZE = 0x200000`, `airoha_npu_en7523.c:96`, sent via mailbox `SET cmd 8`) | `SILICON-VERIFIED` |
| **`0x86800000..0x869fffff`** | **`2 MiB`** | *(tail of `npu_pkt`)* | Bound, **unreferenced** | Guard tail inside `npu_pkt` (note: vendor firmware has no size parameter for BA pool — see `airoha_npu_en7523.c:94`!) | `SOURCE-VERIFIED`, `HYPOTHESIS` |
| `0x86a00000..0x86afffff` | `1 MiB` | *(gap — normal Linux RAM)* | No | Already available to Linux | `SOURCE-VERIFIED` |
| **`0x86b00000..0x86bfffff`** | **`1 MiB`** | `npu_phyaddr@86B00000` | **NO** | Unreferenced `no-map` placeholder in `en7523.dtsi` (0 driver hits) | `SOURCE-VERIFIED` |
| `0x86c00000..0x86cfffff` | `1 MiB` | *(gap — normal Linux RAM)* | No | Already available to Linux | `SOURCE-VERIFIED` |
| **`0x86d00000..0x86dfffff`** | **`1 MiB`** | `npu_rxdesc@86D00000` | **NO** | Unreferenced `no-map` placeholder in `en7523.dtsi` (0 driver hits) | `SOURCE-VERIFIED` |

### Memory Reclaim Policy (Strict Guardrail)
- **Active proven usage:** **`25 MiB`** (`1 MiB` code/stacks + `22 MiB` pkt pool + `2 MiB` BA pool; `27 MiB` if keeping the `2 MiB` BA guard tail).
- **Potentially reclaimable (up to `12 MiB`):** `0x84100000..0x849fffff` (`9 MiB` excess in `npu_binary`) + `npu_flag`/`npu_phyaddr`/`npu_rxdesc` (`3 × 1 MiB` unreferenced nodes).
- **DO NOT reclaim yet:** Because GW040-NS has `256 MiB`+ DRAM (plenty of headroom) and stock `npu_rv32.bin` cannot be passed explicit buffer lengths (only base pointers), **any reclaim must first be validated with a poison-pattern soak test on real silicon** proving `npu_rv32.bin` writes zero bytes into `0x84100000..0x849fffff`, `0x84b00000`, `0x86800000..0x869fffff`, `0x86b00000`, and `0x86d00000` under heavy `wifi_up` + `downstream` traffic!
