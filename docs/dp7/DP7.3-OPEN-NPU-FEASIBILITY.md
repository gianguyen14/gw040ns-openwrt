# DP7.3 — Clean-Room Open-Source EN7523 NPU Firmware Feasibility Assessment

Evaluates whether an open-source, maintainable, clean-room NPU firmware can replace the proprietary binary blob (`npu_rv32.bin`, `60,552 B`, `V1.001`) on VNPT iGate GW040-NS (EN7523 + MT7916), based on [DP7.3-NPU-ISA.md](DP7.3-NPU-ISA.md), [DP7.3-NPU-INTERNAL-FABRIC.md](DP7.3-NPU-INTERNAL-FABRIC.md), [DP7.3-NPU-DATAPATH.md](DP7.3-NPU-DATAPATH.md), and [DP7.3-STOCK-VS-OPENNPU.md](DP7.3-STOCK-VS-OPENNPU.md).

---

## 1. Bottom-Line Verdict

| Question | Verdict | Evidence Class |
|---|---|---|
| **Is a standard-toolchain (GNU GCC RV32IM) open-source EN7523 NPU firmware technically feasible?** | **YES — PROVEN.** Neither the proprietary `MD32RV` compiler (`1,183` custom insn hits) nor the undocumented `0x1ec00000..0x1ec0b7ff` hardware queue fabric nor GDMA ch0 is required to run full Wi-Fi RX + BA + QDMA0/PPE upload on EN7523. | `SOURCE-VERIFIED` |
| **Is `OpenNPU` drop-in ready for GW040-NS production today?** | **NO — 4 concrete blockers remain** (mailbox ABI mismatch, zero MT7916 silicon validation on EN7523, single-hart dual-band bottleneck, and non-clean-room provenance). | `SOURCE-VERIFIED`, `EXTERNAL-BLOCKER` |
| **Is a strict clean-room rewrite worth building right now for GW040-NS?** | **DEFER (Medium/Long-term).** Stock `npu_rv32.bin` is already `SILICON-VERIFIED` on GW040-NS DP5.6 (`wifi_up` + `downstream`, 0 faults, 327/308 Mbps & 564/251 Mbps). Priority should go to DP6/DP7.1 host-side gains first, then an opt-in experimental open NPU path. | `SILICON-VERIFIED` (stock), `SOURCE-VERIFIED` (open) |

---

## 2. Technical Proof of Feasibility (`SOURCE-VERIFIED`)

Three major unknowns before DP7.3 are now **resolved**:

1. **No proprietary `MD32RV` compiler or custom ISA required:**
   - Although stock `npu_rv32.bin` uses `1,183` MediaTek `MD32RV` custom instructions (`op=0x67` branch-imm, `op=0x33` bitmanip/scaled-add, `op=0x0b` post-inc load/store), **every single one is purely a code-size / cycle-count optimization**, not a mandatory hardware-control instruction.
   - The **ONLY** mandatory custom instruction on EN7523 silicon is **`0x0005400f` (`md.cache.op a0`)**, emitted **twice** in the `0x108`-byte boot prologue (`+0x34` I-cache invalidate, `+0x3c` D-cache invalidate) via `.word 0x0005400f` before jumping to standard RV32IM C code.
   - `OpenNPU` (`ext-kiwironic/OpenNPU`) proves this end-to-end: it compiles `3,206` LOC (`src/platform/en7523/*.c`) with standard GNU `riscv32-unknown-elf-gcc` (`-march=rv32im -mabi=ilp32`) and enforces zero RVC / zero other custom encodings via `tools/check-image.py`.
2. **No undocumented `0x1ec00000..0x1ec0b7ff` hardware queue fabric or GDMA ch0 required:**
   - Stock `npu_rv32.bin` uses the hardware queue/table fabric (`0x1ec00000..0x1ec0b7ff`) and GDMA ch0 (`0x1fb30000`) for internal buffer management.
   - `OpenNPU` proves that a **software 5,600-slot buffer-ID ring in Packet SRAM (`0x1e800000..0x1e85ffff`) + 64× hardware mutexes (`0x1ec09800`) + CPU `npu_memcpy`** completely bypasses `0x1ec00000..0x1ec0b7ff` and frees GDMA ch0!
3. **Complete hardware interface is now documented:**
   - Every register block needed for a clean-room firmware is mapped in [DP7.3-NPU-INTERNAL-FABRIC.md](DP7.3-NPU-INTERNAL-FABRIC.md) and [DP7.3-NPU-DATAPATH.md](DP7.3-NPU-DATAPATH.md):
     - Boot/CSR/PMA setup (`0x108`-byte prologue, `0x7c0..0x7ce` vendor CSRs, `0x1ec08000` cluster control)
     - PLIC (`0x1ec09000`), HW mutexes (`0x1ec09800`), Timers (`0x1ec10100`), UART (`0x1ec10000`)
     - Host Mailbox & MIB (`0x1ec0c000..0x1ec0c1ff`), Host Adaptor RX rings (`0x1ec0d100..0x1ec0d1ff`)
     - PCIe inbound SRAM windows (`0x1fa90030..0x1fa9003c` -> `0x1e800000..0x1e80c020`)
     - QDMA0 TX ring 6 (`0x1fb541c0/1c8/1cc`), QDMA0 IRQ queue 1 (`0x1fb54048/4c/68/6c`), FE PPE recycle regs (`0x1fb50190`/`0x1fb50fe4`/`0x1fb50fe8`).

---

## 3. Clean-Room IP & Provenance Assessment (`SOURCE-VERIFIED`)

A critical distinction must be maintained between **"open-source on GitHub"** and **"strict clean-room"**:

- **`ext-kiwironic/OpenNPU` provenance:** `OpenNPU/docs/provenance.md` explicitly states that its `en7523` backend descends from `ClankerNPU` v24 (`50e92a1c`) and **"does not claim to be an independent reimplementation."** It carries GPLv2 headers, and its boot prefix (`0x108` bytes, `sha256: 1752af1bbce53493...`) matches the stock hardware CSR initialization sequence.
- **What a strict clean-room implementation requires:**
  1. Re-authoring all C modules (`boot/crt0`, `mbox`, `sram`, `wifi_rx`, `wifi_ba`, `qdma`, `host`, `ppe`, `sched`) strictly from the documented register/descriptor specifications in [DP7.3-NPU-INTERNAL-FABRIC.md](DP7.3-NPU-INTERNAL-FABRIC.md) and [DP7.3-NPU-DATAPATH.md](DP7.3-NPU-DATAPATH.md) without copying decompiled stock code.
  2. Re-authoring the `0x108`-byte startup sequence as documented RISC-V CSR writes (`0x7c0..0x7ce` cache/PMA/branch-predictor enables + the two `0x0005400f` `md.cache.op` instructions + `gp`/`sp`/stack setup) — purely functional hardware initialization sequences.
  3. **Effort estimate:** Small codebase (~`2,500–3,500` LOC of bare-metal RV32IM C + ~`150` lines of assembly), easily buildable in seconds in CI with `gcc-riscv32-unknown-elf` and unit-testable with a C/Python host harness before touching silicon.

---

## 4. Engineering Blockers & Improvements Required Over Current `OpenNPU`

Before any open-source NPU firmware can match or exceed stock `npu_rv32.bin` on GW040-NS, five concrete gaps must be solved:

| # | Gap / Blocker | Classification | Concrete Resolution |
|---|---|---|---|
| **1** | **Mailbox ABI mismatch** (`OpenNPU` uses 34-cmd upstream GPL ABI: `SET 8`=`PKT_BUF`, `SET 7`=`BA_NODE`, `SET 2`=`START/STOP`; GW040-NS `airoha_npu_en7523.c` uses stock compact ABI: `SET 9`=`PKT_BUF`, `SET 8`=`BA_NODE`, `SET 14`=`BAR`) | `SOURCE-VERIFIED` | Either implement a **stock-ABI compatibility mode** in the open NPU firmware (recommended: zero risk to existing GW040-NS Linux driver) OR add an explicit version-probed ABI switch in `airoha_npu_en7523.c` (`GET 10` probe). |
| **2** | **Zero MT7916 silicon validation on EN7523** (`OpenNPU/docs/port.md:77-78`: *"MT7916 has compilation/model coverage only"*; only MT7915 on xx230v/Askey had hardware tests) | `EXTERNAL-BLOCKER` | Requires staged silicon bring-up on GW040-NS with opt-in boot flag and automatic fallback to stock `npu_rv32.bin` (or `force_to_cpu=1`). |
| **3** | **Dual-band hart bottleneck** (`OpenNPU` runs both 2.4 GHz & 5 GHz RX on hart 1 with `RX_BUDGET=8`, `EMPTY_SKIP=7`; hart 2 only services timer IRQ 18) | `SOURCE-VERIFIED` | Split **5 GHz RX onto hart 1** and **2.4 GHz RX + timer onto hart 2** (matching stock's hart layout), eliminating cross-band polling jitter under concurrent dual-band load. |
| **4** | **802.11s 4-address Mesh RX bottleneck** (`~2,300 fps` / `46%` UDP loss reported on AlphaWRT when NPU active) | `SOURCE-VERIFIED` (punt path), `HYPOTHESIS` (BA/WCID sync) | Increase Host Adaptor software queue / batching depth in `host.c`, split harts 1 & 2, and verify `SET 4` (`BA_WIN_SIZE`) / `SET 14` (`BAR`) sync for mesh peers; even better, expose live `NPU_MIB` `host_full`/`host_drop`/`ba_timeout` counters to prove the exact bottleneck on silicon. |
| **5** | **Coherency, W1C IRQ, and `wifi_up` + `downstream` + OMCI coexistence** | `HYPOTHESIS` | Verify D-cache flush/invalidate semantics (`0x0005400f` / uncached PMA window), QDMA0 ring 6 completion via IRQ queue 1, PPE `en7523_wifi_up` off->on toggle without L2B `ty=2` corruption, and zero interference with GPON O5/OMCI. |

---

## 5. Additional Capabilities an Open NPU Firmware Could Unlock (Beyond Stock)

Stock `npu_rv32.bin` is frozen at `V1.001` (Nov 10 2022) with minimal diagnostics. An open-source firmware unlocks three real advantages that stock cannot provide:

1. **Always-on Rich `NPU_MIB(0..30)` Telemetry (`SOURCE-VERIFIED`):** Per-band RX packets, `host_full`, `host_drop`, `qdma_full`, `ppe_punt`, `ppe_free`, `free_ids`, `ba_reorder_drop`, `fatal_pc`/`fatal_mcause` — immediately diagnosable via read-only debugfs without UART.
2. **Freeing GDMA Channel 0 (`SOURCE-VERIFIED`):** Avoiding GDMA ch0 in the NPU firmware removes the hardcoded hardware conflict on `0x1fb30000` (though Linux should still keep ch0 reserved whenever stock `npu_rv32.bin` might be loaded!).
3. **Custom Mesh / 4-Address Fast-Punt Optimization (`HYPOTHESIS`):** Ability to tune Host Adaptor batching, interrupt moderation, and BA timeout parameters directly for 802.11s mesh workloads — impossible in closed stock firmware.

*What an open NPU firmware will **NOT** meaningfully accelerate:*
- **GPON -> Wi-Fi download:** Already hardware-offloaded by PPE + WED v1 + WDMA without NPU (`564 Mbps` on silicon); inserting RV32 NPU software would slow it down.
- **WireGuard / IPsec / AES crypto:** 4 scalar RV32IM cores without crypto extensions are slower than dual Cortex-A53 with VFPv4/NEON (`DP6`) + EIP-93v2 (`0x1fb70000`) and have no dedicated crypto engine inside `0x1ec0xxxx`.

---

## 6. Recommended Phased Validation Roadmap (For Future Claude Implementation)

1. **Phase 0 — Offline Spec & Host Model:** Keep stock `npu_rv32.bin` as the production default; build open RV32IM firmware with `stock-compact-ABI` option + host C simulation covering RXD parse, BA reorder, 4-addr mesh punt, QDMA0 ring 6 wrap, and `force_to_cpu` toggle.
2. **Phase 1 — Safe Opt-In Boot Test (`force_to_cpu=1`):** Load via opt-in `gw040ns-accel` switch (default OFF, deadman revert to stock `npu_rv32.bin` on fault/timeout); verify clean boot, `NPU_MIB` heartbeat, and 100% punt-to-CPU Wi-Fi stability.
3. **Phase 2 — Single-Band & Dual-Band `wifi_up` Silicon Soak:** Enable `wifi_up=1` alongside `downstream=1` (WED/WDMA) + GPON O5/OMCI; verify zero `fatal_pc`, zero `host_drop`, zero PPE `ty=2` L2B mismatch, and sustained upload >= stock (`>= 308 Mbps`).
4. **Phase 3 — 802.11s Mesh RX Benchmark:** Compare stock `npu_rv32.bin` vs open NPU vs NPU-off on a 2-node 802.11s mesh testbed using live `NPU_MIB` counters.
