# DP7.2 — `UNZIPMEM_SEL` & `down_Unzip` / `up_Unzip` Forensic Trace

Pure static RE across `g040e5_kernel.bin`, all 39 `G040E5` `.ko` modules, all 49 `42X6` `.ko` modules, `mtd0.bin` (`BL2`), `BL31`, `BL33`, `npu_rv32.bin`, and `airoha-linux` (`264e0299709f3431d48834232251c53ff9148088`).

---

## 1. Exact Disassembly of `GET_SHARE_UNZIPMEM_SEL` / `SET_SHARE_UNZIPMEM_SEL` (`STOCK-VERIFIED`)

In `g040e5_kernel.bin` (`VA = file_off + 0xc0088000`), global `0xc0792b78` holds `struct ecnt_scu *` whose `+0x04` pointer is the mapped **NP-SCU base (`0x1fb00000`, size `0x960`)**:

```arm
; GET_SHARE_UNZIPMEM_SEL @ 0xc00a2808 (file 0x1a808)
0xc00a2808: movw r3, #0x2b78
0xc00a280c: movt r3, #0xc079   ; &scu_dev
0xc00a2810: ldr  r3, [r3]
0xc00a2814: ldr  r3, [r3, #4]  ; NP-SCU base (0x1fb00000)
0xc00a2818: ldr  r0, [r3, #0x954] ; read 0x1fb00954
0xc00a281c: dsb  sy
0xc00a2820: bx   lr

; SET_SHARE_UNZIPMEM_SEL @ 0xc00a2be0 (file 0x1abe0)
0xc00a2be0: push {r4, lr}
0xc00a2be4: mov  r4, r0
0xc00a2be8: dsb  st
0xc00a2bec: bl   #0xc0099e70   ; ecnt_sync_before_write
0xc00a2bf0: movw r3, #0x2b78
0xc00a2bf4: movt r3, #0xc079
0xc00a2bf8: ldr  r3, [r3]
0xc00a2bfc: ldr  r3, [r3, #4]  ; NP-SCU base (0x1fb00000)
0xc00a2c00: str  r4, [r3, #0x954] ; write 0x1fb00954
0xc00a2c04: pop  {r4, pc}
```

Neighboring SCU helper in the same compilation unit:
- `GET_SCU_RST_ACC_CHK_BMA` (`0xc00a27ec`) / `SET_SCU_RST_ACC_CHK_BMA` (`0xc00a2bb8`) read/write **`NP-SCU + 0x92c` (`0x1fb0092c`)**. Note that `airoha-linux` `pcs-en7580.c:27` names `0x92c` `EN7580_SCU_XSI_CTRL` on EN7580.
- `get_l2c_sram_size` (`0xc00a2824`) is placed immediately after `GET_SHARE_UNZIPMEM_SEL` (`0xc00a2808`), reading cached L2C SRAM size at `*(0xc0792b78 + 4)`.

---

## 2. Exhaustive Caller & Reference Audit (`STOCK-VERIFIED`)

| Binary / Tree Scanned | References to `GET_SHARE_UNZIPMEM_SEL` / `SET_SHARE_UNZIPMEM_SEL` / `0x1fb00954` |
|---|---|
| `g040e5_kernel.bin` (`.text` `B`/`BL` scan `0x0..0x560000`) | **0 callers** (only pointer entries exist in `__ksymtab` @ `0xc06cc9d4`/`0xc06ccbcc` and `__kcrctab`/`kallsyms` @ `0xc05ce458`/`0xc05ce4d8`) |
| All 39 `G040E5` `/lib/modules/*.ko` | **0 references** |
| All 49 `42X6` `/lib/modules/*.ko` | **0 references** |
| `mtd0.bin` (`BL2`) | **0 references** (`BL2` uses software LZMA) |
| `bl31_or_bl32.bin` (`BL31`) | **0 references** |
| `bl33_uboot.bin` (`BL33`) | **0 references** |
| `npu_rv32.bin` | **0 references** |
| `airoha-linux` (`6.18.64`) / `OpenNPU` | **0 references** |

### Separate Symbols: `down_Unzip_interruptible` & `up_Unzip` (`STOCK-VERIFIED`)
Disassembly of `down_Unzip_interruptible` (`0xc00eb36c`, file `0x6336c`) and `up_Unzip` (`0xc00eb5bc`, file `0x635bc`) proves they are **pure software kernel semaphore wrappers** (modifying `sem->count` by `±10`, `0xa`, under spinlock `#0xc058fc3c` / `#0xc058fccc`) — **completely unrelated to any hardware block or MMIO register**, and also have **0 direct callers** in `g040e5_kernel.bin` or any stock `.ko` module (likely legacy TrendChip/EcoNet SquashFS/image-unzip concurrency throttling left exported in kernel/locking/semaphore.c).

---

## 3. Verdict on `UNZIPMEM_SEL`

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Dedicated hardware decompression engine (LZMA/zlib/gzip) | **RULED OUT (`STOCK-VERIFIED`)** | Zero decompression MMIO registers, zero IRQs, zero DMA channels, zero drivers anywhere in BL2/BL31/BL33/kernel/modules; `BL2` decompresses in software. |
| Bootloader decompression memory selector | **NOT USED (`STOCK-VERIFIED`)** | Neither `BL2` (`mtd0.bin`) nor `BL33` (`bl33_uboot.bin`) ever reads or writes `0x1fb00954`. |
| Shared on-chip SRAM mux bit inside NP-SCU (`0x1fb00954`) | **PLAUSIBLE HARDWARE LEGACY (`HYPOTHESIS`)** | Placed at `NP-SCU + 0x954` right next to `get_l2c_sram_size` (`0xc00a2824`) inside `ecnt-scu` (`size 0x960`). On older EcoNet/TrendChip SoCs, shared SRAM banks were sometimes muxed between boot/unzip scratch and peripheral SRAM. |

**Action for Claude:** **Do NOT touch `0x1fb00954` (`UNZIPMEM_SEL`)** and do **not** expect any hardware compression/decompression offload on EN7523.

*What external evidence would fully resolve bit-level semantics of `0x1fb00954`:* The EcoNet EN7523 NP-SCU register databook (`0x1fb00900..0x1fb0095f`) or a vendor SDK source file calling `SET_SHARE_UNZIPMEM_SEL`.
