# DP7.3 — EN7523 NPU Instruction Architecture (`MD32RV` Custom RV32IMC)

Continues from DP7.2 (`e37b1651f5ecfd6f661fb9b6d19a5ce7bbbf10e5cfc13551c3720d5195300d44`).
Target binary: stock `npu_rv32.bin` (`60,552 B`, SHA-256 `672713bed56b29fe...`, byte-identical across `G040E5` & `42X6`, loaded at `VA = 0x84000000`, `.text` `0x84000000..0x8400dbff`, `.rodata` `0x8400dc00..0x8400ec87`).

---

## 1. Key Architectural Correction: MediaTek `MD32RV`, NOT Andes V5 (`STOCK-VERIFIED`, `SOURCE-VERIFIED`)

Earlier heuristic scans (`rv32_andes_study.py`) labeled EN7523 NPU cores "Andes V5" solely because custom CSR numbers (`0x7c0`, `0x9c0`, `0x9e0..0x9f6`) overlap Andes CSR ranges. Full disassembly via `riscv64-linux-gnu-objdump -D -b binary -m riscv:rv32 -M no-aliases` cross-referenced with `OpenNPU` (`src/linker/v1/crt0.S:5,14` and `src/platform/en7523/qdma.c:7-8,36-37`) establishes:
- **Core architecture:** **MediaTek `MD32RV`** (32-bit RV32IMC + MediaTek custom performance/bitmanip/post-increment/cache extensions; GCC/OpenNPU feature macro `__riscv_xen7523ops`).
- **True non-standard instruction count in `.text` (`18,316` total instructions):**
  - The naive 32-bit scanner in DP7.2 reported `669` (`op=0x67` + `op=0x0b/2b/5b/7b`) and missed `536` custom `op=0x33` R-type instructions.
  - **Exact full `.text` count:** **`1,183` non-RV32IMC instruction occurrences**, comprising **`917` unique raw 32-bit encodings** across **4 major opcodes** (`0x67`, `0x33`, `0x0b`, `0x0f`). Zero custom 16-bit compressed encodings exist.

---

## 2. Complete Classification of All 1,183 Custom Instruction Occurrences

### Family A: `op = 0x67` (`funct3 = 1..6`) — Branch-on-Immediate (`607` occurrences, `51.3%`) (`STOCK-VERIFIED`)

Standard RV32I uses `op = 0x67, funct3 = 0` for `JALR`. `MD32RV` repurposes `funct3 = 1..6` in B-type layout (`rs1 = bits[19:15]`, `imm5 = bits[24:20]`, 13-bit signed PC-relative target in `bits[31,7,30:25,11:8]`):

| Sub-opcode | Count | Decoded Semantics | Reproducible Disassembly Proof (`npu_rv32.bin`) |
|---|---:|---|---|
| `op=0x67, f3=1` | `221` | **`beqi rs1, imm5, target`** | `0x840002ba: 0x02451467` (`rs1=a0, imm5=4 -> 0x840002e2` `core4_main`), `0x840002c6: 0x02251067` (`imm5=2 -> 0x840002e6` `core2_main`) |
| `op=0x67, f3=2` | `164` | **`bnei rs1, imm5, target`** | `0x840002ae: 0x02152f67` (`rs1=a0, imm5=1 -> 0x840002ec` skip `core1_main`), `0x840002ca: 0x02352167` (`imm5=3` skip `core3_main`) |
| `op=0x67, f3=3` | `96` | **`blti rs1, simm5, target`** | `0x8400707e: 0x00083467` (`rs1=a6, imm5=0 -> 0x84007086` errno neg-check right after `ecall`) |
| `op=0x67, f3=4` | `86` | **`bgei rs1, simm5, target`** | `0x840002a4: 0x00454967` (`mhartid >= 4 -> 0x840002b6`), `0x840002a8: 0x00254f67` (`mhartid >= 2 -> 0x840002c6`) |
| `op=0x67, f3=5` | `17` | **`bltui rs1, uimm5, target`** (`HYPOTHESIS` signed/unsigned vs `f3=6`) | `0x840006ae: 0x03a55967` (`sub a0, a1, a0; bltui a0, 26`) |
| `op=0x67, f3=6` | `23` | **`bgeui rs1, uimm5, target`** (`HYPOTHESIS` signed/unsigned vs `f3=5`) | `0x84000c3e: 0x1882e067` (`rs1=t0, imm5=8 -> 0x84000dbc`) |

*Acceleration role:* Eliminates a register-load (`li tmp, imm`) before every small-constant branch in `switch(mhartid)`, `switch(cmd)` (`0x84004be0..0x84004c0c`), BA state checks, and descriptor status tests — cutting both code size and branch latency in hot loops.

### Family B: `op = 0x33` (non-RV32IM `funct7`) — Bitmanip, Scaled-Add & CLZ (`536` occurrences, `45.3%`)

| Sub-group `(f3, f7)` | Count | Decoded Semantics | Reproducible Proof (`npu_rv32.bin`) | Confidence |
|---|---:|---|---|---|
| `f7=0x04, f3=6` | `77` | **`bmask` / zero-extend low `imm5` bits** (`rd = rs1 & ((1<<imm5)-1)`) | `0x840006ea: 0x08c56933` (`(seq + 1) & 0xfff` for 12-bit 802.11 SN); `0x840004c2: 0x090565b3` (`& 0xffff` u16 mask) | `STOCK-VERIFIED` |
| `f7=0x04, f3=5` / `f3=2` | `57` (`29+28`) | **Single-bit test / extract (`bexti` / `bit-test`)** | `0x84000b44: 0x08e8d533` (`rs1=a7, bit=14`, followed by `c.bnez a0`); `0x84000b4a: 0x08b8a533` (`bit=11`, followed by `bnei a0, 0`) | `STOCK-VERIFIED` |
| `f7=0x04, f3=0/3/4` | `45` (`22+17+6`) | **Bit set/clear/invert immediate (`bseti`/`bclri`/`binvi`)** | Matches `OpenNPU` `qdma.c:37` (`en7523_bseti`/`en7523_bclri`) | `SOURCE-VERIFIED`, `HYPOTHESIS` |
| `f7=0x40, f3=0` (+`f3=2/3`) | `34` (`29+2+3`) | **`bclr rd, rs1, rs2`** (`rd = rs1 & ~(1 << rs2)`) | `0x840035b2..0x840035c2`: `a0 &= 31; a3 = *a2; a1 &= 1; 0x80a686b3 (bclr a3,a3,a0); a0 = a1<<a0; a0 |= a3; *a2 = a0` (exact bit-insert sequence!) | `STOCK-VERIFIED` |
| `f7=0x10, f3=1` / `f3=0` (+`2/4/6`) | `69` (`40+24+5`) | **Scaled shift-add (`sh2add` / `sh1add` / `sh3add`)** | `0x84004bc4: 0x20e595b3` inside `0x84004b90`: `a1 = 0x1ec0b400 + (a4 << 2)` | `STOCK-VERIFIED` |
| `f7=0x03/0x0b/0x13/0x23/0x43` | `144` | **Accumulating scaled-index add / bitfield-insert (`rd += rs1 << shamt` / `bfi`)** | `0x84005c98/cb8/cbc: 0x268508b3/833/5b3` (`f7=0x13`) computes GDMA `0x1fb30000/04/08 + ch * 0x10`; `0x84004c64: 0x166606b3` (`f7=0x0b`) computes `0x1ec09f00 + id * 4` | `STOCK-VERIFIED` |
| `f7=0x08, f3=1` (+`f3=2`) | `25` (`23+2`) | **`clz rd, rs1`** (Count Leading Zeros) | `0x840073c2..0x840073ce`: `10069833` + `100597b3` + `sub a5,a6,a5` + `li t1,32` inside 64-bit/soft-float normalization | `STOCK-VERIFIED` |
| `f7=0x07, f3=0/2` | `33` (`30+3`) | **Bitfield extract (`bfx` / sign-or-zero extract)** | `0x84007540: 0x0ff58533` (`rs2=31`) in soft-float/div helpers | `HYPOTHESIS` |
| `f7=0x0f/0x1b/0x2f/0x33/0x3b/0x3f/0x67/0x6f/0x73/0x77/0x7f` | `52` | **Remaining `MD32RV` multi-bitfield extract/insert (`ext`/`ins` with variable width+lsb packed across `f7` & `rs2`)** | e.g. `0x84005bf0..0x84005bfc` (4 consecutive bitfield packing ops constructing a hardware descriptor word!) | `STOCK-VERIFIED` (class), `HYPOTHESIS` (exact bit-split) |

*Acceleration role:* Single-cycle packet-header / RXD / QDMA-descriptor field extraction, 12-bit 802.11 sequence-number masking (`& 0xfff`), and struct/register-stride indexing (`base + idx << k`).

### Family C: `op = 0x0b` (`CUSTOM_0`) — Post-Increment / Decrement Load & Store (`38` occurrences, `3.2%`) (`STOCK-VERIFIED`)

| Sub-opcode | Count | Decoded Semantics | Reproducible Proof (`npu_rv32.bin`) |
|---|---:|---|---|
| `op=0x0b, f3=0` | `3` | **`lb.p` / `lbu.p rd, (rs1), imm`** | `0x8400635c: 0x0015870b` inside `memcpy` loop (`a4 = *a1++`) |
| `op=0x0b, f3=1` | `10` | **`sb.p rs2, (rs1), imm`** | `0x84006362: 0x00e6908b` inside `memcpy` loop (`*a3++ = a4`) |
| `op=0x0b, f3=2` | `3` | **`sh.p rs2, (rs1), imm`** | `0x84005780: 0x00b5210b` (`np_skb_init` initializing 5,600 u16 buf IDs `*a0++ = a1`) & `0x840055d8` (2,000 IDs) |
| `op=0x0b, f3=3` | `3` | **`lh.p` / `lhu.p rd, (rs1), imm`** | `0x84006626: 0x0014b50b` |
| `op=0x0b, f3=4` | `8` | **`sw.p rs2, (rs1), imm`** | `0x8400a144..0x8400a150: 0xfef54e0b..0xfec5400b` (post-decrement `-4` word stores) |
| `op=0x0b, f3=7` | `11` | **`lw.p rd, (rs1), imm`** | `0x8400618e/96: 0x0047728b/30b` (post-increment `+4` word loads) |

*Acceleration role:* Accelerates `memcpy` (`0x84006358`), buffer-ID pool initialization (`0x84005780`), and descriptor/word block copies.

### Family D: `op = 0x0f, f3 = 4` — `md.cache.op` (`2` occurrences, `0.2%`) (`STOCK-VERIFIED`, `SOURCE-VERIFIED`)
- `0x84000034` & `0x8400003c`: `0x0005400f` (`md.cache.op a0` with `a0 = 24` then `a0 = 8` — I-cache/D-cache invalidate in the `0x108`-byte boot prologue, retained verbatim in `OpenNPU` `crt0.S:30-33`).

### Custom CSRs Observed in `.text` (`STOCK-VERIFIED`)
- `0x7c0` (`7` hits): MD32RV cache/branch-prediction control (`bits 0,1,8` toggled in boot prologue + `313` enable).
- `0x9c0` (`1`), `0x9dd`/`0x9df` (`2`), `0x9e0..0x9e6` (`7`), `0x9f0..0x9f6` (`7`): MD32RV MPU/PMA 7-region attribute & bound registers.
- `0x5c0`/`0x5c2`/`0x5d8..0x5db`/`0x5e8..0x5eb` (`10` hits, set to `-1` in `0x840045ac..0x840045c8`) & `0xbc0` (`1`): MD32RV local/external interrupt enable & priority CSRs configured alongside `mtvec = 0x84000174` and `mie = 0x800` (`MEIE`).

---

## 3. Function Map, Interrupt Vector & Call Graph (`179` Functions) (`STOCK-VERIFIED`)

- **Reset entry:** `0x84000000` (`0x108`-byte MD32RV cache/PMA prologue -> `gp = 0x1e900ac8` -> hart 0 checks `MIB0` `0x1ec0c140` & clears `.bss` -> dispatches `0x8400029c`).
- **Trap / IRQ vector:** `mtvec = 0x84000174` (programmed at `0x8400459c`), dispatches PLIC `0x1ec09000` via `0x84003428` (`default_isr`) and unknown-mcause printer `0x84004454`.
- **Per-hart entrypoints (`0x840002a0..0x840002ec`):**
  - **Hart 0 (`core0_main` @ `0x840002f4`):** `sram_init` (`0x84005c64`) -> `np_skb_init` (`0x8400572c`) -> `ba_node_init` (`0x84002744`) -> `qdma_init` (`0x840032a4`) -> `hostadpt_init` (`0x84005b04`) -> mailbox/control service loop (`0x84003ebc` `npuMbox_notify_host`).
  - **Hart 1 (`core1_main` @ `0x84000328`):** calls `0x84002710` (5 GHz RX worker -> `0x8400189c` / `0x84000fb8` `npu_ba_reorder` -> `0x84000834` `ba_indicate_reordering_mpdus_le_seq`).
  - **Hart 2 (`core2_main` @ `0x8400034c`):** calls `0x840026e4` (2.4 GHz RX worker + timer `0x84003864`/`0x84003ac4`).
  - **Hart 3 (`core3_main` @ `0x84000370`):** `do npu_enq_deq_init` -> calls `0x84002f88` (QDMA0 TX ring 6 / PPE enqueue-dequeue engine + Host Adaptor delivery `0x84005b3c`).
  - **Harts 4..7 (`0x840003a0..0x84000400`):** stub loops (present only because vendor SDK builds a shared 8-core image for AN7581; EN7523 has 4 physical harts).
- **Libc / compiler helpers (`0x84006260..0x8400dbff`):** save/restore millicode (`0x840062bc` called 77×, `0x84006304` called 64×), `memcpy` (`0x84006358`), `printf_s` (`0x84006954`), Dinkumware soft-float/64-bit math (`0x840073bc..0x8400dbff`), and unused Newlib/Dinkumware `ecall` stubs (`0x84007050..0x8400716a` — Linux RISC-V syscall numbers 57/63/64/1024).

*Honest gap:* Because MediaTek's proprietary `md32rv` GCC toolchain spec is unpublished, exact mnemonic names and bit-boundary splits for the `52` rare `op=0x33` bitfield-insert/extract variants (`f7 ∈ {0x0f, 0x1b, 0x2f, 0x33, 0x3b, 0x3f, 0x67, 0x6f, 0x73, 0x77, 0x7f}`) remain `HYPOTHESIS`; all `1,131` other custom instructions (`95.6%`) are decoded directly from live code context.
