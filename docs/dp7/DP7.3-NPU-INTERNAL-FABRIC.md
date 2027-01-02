# DP7.3 — NPU Internal Fabric (`0x1ec00000..0x1ec12290`) & Hardware Block Map

Sources: `npu_rv32.bin` disassembly (`0x84000000..0x8400dc00`), `OpenNPU` (`includes/soc/en7523/global.h`, `includes/soc/regs.h`, `src/platform/en7523/*`), and `g040e5_kernel.bin` (`get_npu_dbg_csr` @ `0xc00a68f4`, `get_npu_hostadpt_reg` @ `0xc00a6920`, `enable_npu_rbus_decoder` @ `0xc00a7d58`).

Note on host visibility: On EN7523, the host ARM CPUs access the NPU internal fabric through `npu@1e800000` `reg[1]` (`0x1e900000`, size `0x313000`): `host_addr = 0x1e900000 + (npu_addr - 0x1e900000)` = identical physical offset (`0x1ec08000..0x1ec12fff`).

---

## 1. Complete NPU Internal Fabric Register Map (`0x1ec00000..0x1ec12290`)

| Address Range | Subsystem | Verified Role & Registers | Evidence |
|---|---|---|---|
| **`0x1ec00000..0x1ec06fff`** | **NPU Hardware Packet-Queue / Buffer-Manager Banks (`QM`/`BM`)** | Driven exclusively by `0x84004bd0` (`18`-command dispatcher called `16×` by `np_skb_init` / queue ops @ `0x840057a0..0x84005980`):<br>• `0x1ec00000 | (id<<2)` — Queue/Buffer word 0 read (`0x84004c34`, `0x84004db4`)<br>• `0x1ec00400 + id*4` — Poll/status (`0x84004d88`: waits while `== 0x90000000` busy!)<br>• `0x1ec00800 + id*4` — Queue read/status (`0x84004c82`)<br>• `0x1ec01400` — Alloc/dequeue port (`0x84004df4`: low 8 bits `0..255` = slot index!)<br>• `0x1ec01800` — Global status/error (`0x84004d6c`)<br>• `0x1ec01c00 | (id<<2)` — Queue/Buffer word 1 read (`0x84004c30`)<br>• `0x1ec02c00 | (id<<2)` — Queue/Buffer word 2 / valid check (`0x84004c14`)<br>• `0x1ec05400 + id*4` / `0x1ec05c00 + id*4` — Queue push / pop control (`0x84004d06`, `0x84004d50`) | `STOCK-VERIFIED` |
| **`0x1ec08000..0x1ec08044`** | **NPU Cluster Boot Control** | `+0x000` `CR_CORE_BOOT_TRIGGER`, `+0x004` `CR_CORE_BOOT_CONFIG`, `+0x020 + 4*n` `CR_CORE_BOOT_BASE(n)`, `+0x044` `CR_CLUSTER_VERSION`. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1ec08800..0x1ec08bff`** | **Per-Core Live Debug CSRs** | `0x1ec08800 + core*0x100`: `+0x00` live `PC`, `+0x04` `SP`, `+0x08` `RA`. Exposed to host via `get_npu_dbg_csr` (`0xc00a68f4`). | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1ec09000..0x1ec091ff`** | **NPU PLIC (128 IRQ sources)** | `+0x18` priorities (packed 4/word), `+0x98 + hart*16` enables, `+0x118 + hart*4` thresholds, `+0x138 + hart*4` active/claim. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1ec09800..0x1ec09fff`** | **64× Hardware Global Mutexes** | `+0x000` status, `+0x200` (`0x1ec09a00`) `TRY_ACQ`, `+0x300` `ACQ`, `+0x400` `REL`, `+0x700` (`0x1ec09f00`) `PRI_ACQ` (`0x84004c58`: writes `mhartid` or `0x100ff` release @ `0x84004dda`!). | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1ec0a000..0x1ec0b7ff`** | **256-Entry Hardware Table & Queue Control (`0x1ec0a008`, `0x1ec0a800`, `0x1ec0b400`)** | **Resolved in DP7.3:**<br>• **`0x1ec0a008`**: Active queue/slot status register; `(val >> 6) & 0x3fc` yields 4-byte-aligned index (`0..255`), `val >> 8` yields slot ID (`0x84004c18`, `0x84004d2c`, `0x84004dce`).<br>• **`0x1ec0a800..0x1ec0afff`**: **256 × 64-bit hardware table** (`0x1ec0a800 + idx*8` low word, `+4` high word), written by `0x84004b90` and `0x84004e06..0x84004e26`.<br>• **`0x1ec0b000..0x1ec0b3ff`**: 256 × 32-bit auxiliary metadata read at `0x84004da8`.<br>• **`0x1ec0b400..0x1ec0b7ff`**: 256 × 32-bit per-entry control/doorbell (`0x1ec0b400 + idx*4`, low 7 bits `0x7f` read at `0x84004d4a`). | `STOCK-VERIFIED` (address/indexing), `HYPOTHESIS` (exact field names inside 64-bit entry) |
| **`0x1ec0c000..0x1ec0c1ff`** | **Host <-> NPU Mailbox, Bridge & MIB** | `+0x000` `MBOX_INT_STS` (W1C), `+0x004 + n*4` `MBOX_INT_MASK(n)`, `+0x030 + q*0x10` `MBQ_CTRL0..3` (queues `0..3` per-hart, `q=8` NPU->host notify), `+0x140 + n*4` `NPU_MIB(n)`. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1ec0d100..0x1ec0d1ff`** | **Host Adaptor DMA Rings** | TX rings (`+0x000 + r*0x10`: base/max/cpu/dma), RX rings (`+0x080 + r*0x10`), host->NPU rings (`-0x060`). Initialized at `0x84005b04`, accessed by `0x84005b3c`. | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1ec0f200`** | **NPU RBUS Decoder Control** | `BIT(0)` toggled by `enable_npu_rbus_decoder` (`g040e5_kernel.bin` @ `0xc00a7d58`), gated on `get_l2c_sram_size() == 0x20000`. | `STOCK-VERIFIED` |
| **`0x1ec10000..0x1ec108ff`** | **NPU Boot UART & Timers (0..3)** | `0x1ec10000` 16550-like UART; `0x1ec10100..0x1ec108ff` 4× timers (`0x84003ac4` `timer_init`, `timer_no 0..3`, hart 2 owns timer IRQ 18). | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |
| **`0x1ec11000` / `0x1ec12290`** | **NPU Interrupt/Bridge Debug** | Referenced in trap handler `0x84004454` (`0x1ec11000`) and `OpenNPU` `regs.h` (`0x1ec12290` `NPU_BRIDGE_DBG_BASE`). | `STOCK-VERIFIED`, `SOURCE-VERIFIED` |

---

## 2. Key Negative Findings on NPU Internal Accelerators (`STOCK-VERIFIED`)

1. **No internal packet parser / hardware classifier / crypto engine inside `0x1ec00000..0x1ec12290`:**
   - All 802.11 RXD header parsing, BA sequence-number reordering (`0x84000fb8` `npu_ba_reorder`), and PPE FoE metadata inspection happen in **software on harts 1 & 2** (accelerated only by MD32RV bitmanip/branch-imm instructions).
   - `0x1ec00000..0x1ec0b7ff` is a **hardware queue/table/mutex fabric** (256-slot queue/descriptor engine + 64 hardware mutexes), NOT a programmable packet classifier.
2. **External SoC engines touched directly by NPU:**
   - **GDMA channel 0 (`0x1fb30000..0x1fb30008`):** hardcoded in `0x84005c8c` (called from `0x84005be0`) for bulk SRAM/DRAM transfers.
   - **QDMA0 TX ring 6 (`0x1fb541c0/1c8/1cc`) & IRQ queue 1 (`0x1fb54048/4c/68/6c`):** accessed in `0x84002f88`, `0x840031e4`, `0x840032a4` (`qdma_init`) and FE regs `0x1fb50190`/`0x1fb50fe4`/`0x1fb50fe8`.
   - **PCIe inbound SRAM windows (`0x1fa90030..0x1fa9003c`):** programmed in `npu_init` (`0x8400299e..0x84002aa2`) to expose `0x1e800000..0x1e80c020` (`48 KiB` on DBDC port 3) to MT7916 Wi-Fi RX DMA.
   - **NO WED (`0x1fa02000`) or WDMA (`0x1fa06000`) access anywhere in `npu_rv32.bin` (`0` references)!**
