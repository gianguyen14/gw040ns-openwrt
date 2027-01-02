# DP7.3 — Stock EN7523 NPU Firmware vs OpenNPU Comparison & Mesh RX Analysis

Compared artifacts:
- **Stock EN7523 NPU:** `npu_rv32.bin` (`60,552 B`, `V1.001`, `Nov 10 2022`) + `npu_data.bin` (`712 B`), byte-identical across `G040E5` & `42X6` (`STOCK-VERIFIED`).
- **OpenNPU (EN7523 port):** `/root/vgp-42x6v1/ext-kiwironic/OpenNPU` (`3,206` LOC in `src/platform/en7523/*.c`, `docs/port.md`, `docs/mailbox.md`, `docs/provenance.md`, commit lineage `93597a6c` + ClankerNPU `50e92a1c` + v24) (`SOURCE-VERIFIED`).

---

## 1. Side-by-Side Architecture Comparison

| Dimension | Stock `npu_rv32.bin` (`V1.001`) | `OpenNPU` (`en7523_mt7916_defconfig`) |
|---|---|---|
| **ISA / Toolchain** | MediaTek `MD32RV` RV32IMC + **1,183 custom insn occurrences** (`op=0x67`, `0x33`, `0x0b`, `0x0f`) + Dinkumware libc | **Pure standard RV32IM** (`check-image.py` forbids RVC & custom ops **except** the two `0x0005400f` `md.cache.op` words in the `0x108`-byte boot prologue); builds with stock GNU GCC 14 |
| **Core Allocation (4 harts)** | **Hart 0:** init + mailbox; **Hart 1:** 5 GHz RX; **Hart 2:** 2.4 GHz RX + timer; **Hart 3:** QDMA0 ring 6 + host delivery | **Hart 0:** init + mailbox + 1s MIB stats; **Hart 1:** **BOTH 2.4G & 5G RX** (`rx_schedule.c`, `RX_BUDGET=8`, `EMPTY_SKIP=7`) + QDMA/PPE; **Hart 2:** timer IRQ 18; **Hart 3:** Host Adaptor delivery (`host.c`) |
| **Buffer / Queue Engine** | Uses **hardware queue/table fabric `0x1ec00000..0x1ec0b7ff`** (`0x84004bd0`) + **GDMA ch0** (`0x84005c8c`) + 64 HW mutexes (`0x1ec09800`) | Uses **software buffer-ID ring** (`5,600` IDs in Packet SRAM `sram.c`) + CPU `npu_memcpy` + HW mutexes (`0x1ec09800`); does **NOT** touch `0x1ec00000..0x1ec0b7ff` or GDMA ch0 |
| **Memory Footprint** | Code `60.5 KiB` @ `0x84000000`; `.data` `712 B` @ `0x1e900000`; Packet SRAM `0x1e800000..0x1e85ffff`; pkt pool `22 MiB` + BA `2 MiB` | Code `<= 832 KiB` (`0xd0000`) @ `0x84000000`; stacks `64 KiB` @ `0x840d0000`; `.data+.bss <= 16 KiB` @ `0x1e900000`; NDBG @ `0x1e85f000`, diag @ `0x1e85e000` |
| **Mailbox ABI** | **Stock compact 12-SET / 4-GET IDs** (`SET 9` = `PKT_BUF_ADDR`, `SET 8` = `BA_NODE_ADDR`, `SET 13` = `RETRY`, `SET 14` = `BAR`) — matches `airoha_npu_en7523.c`! | **34-command upstream GPL ABI** (`SET 8` = `PKT_BUF_ADDR`, `SET 7` = `BA_NODE_ADDR`, `SET 2` = `START/STOP`, `SET 15` = `RETRY`, `SET 16` = `BAR`, `GET 10` = version) — **INCOMPATIBLE** with GW040-NS `airoha_npu_en7523.c` without host driver ABI switch! |
| **Boot / Init Robustness** | Requires ARM QDMA already up (`0x840002f4` returns if not ready); MIB0-based cold-boot check | Explicit release/acquire BSS sentinel, worker pause/ack barrier before config changes, late QDMA attach from hart 1 |
| **Telemetry & Fault Diagnostics** | Minimal UART `printf` + `GET 2/3/5` | Rich live `NPU_MIB(0..30)` counters (`rx[0..1]`, `host_full`, `qdma_full`, `host_drop`, `ppe_punt`, `ppe_free`, `free_ids`, `fatal_pc`/`cause`) + `0x1e85e000` diag page |
| **Silicon Validation** | **`SILICON-VERIFIED`** on GW040-NS (`wifi_up` + `downstream`, 327/308 Mbps & 564/251 Mbps, zero faults) | **MT7916 on EN7523 is compilation + host-model tested ONLY** (`OpenNPU/docs/port.md:77-78`: *"MT7916 has compilation/model coverage only"*) |

---

## 2. Root-Cause Analysis of Reported Mesh RX Limitation (`SOURCE-VERIFIED`, `HYPOTHESIS`)

On `idiazraz/gn630v-alphawrt` (AN7529CT/EN7523 + MT7916), enabling `CONFIG_MT7915_NPU=y` caused **802.11s mesh RX to cap at ~2,300 fps (~25–28 Mbps, 46% UDP loss)**, whereas host-direct RX achieved **384/488 Mbps** (`docs/DP5-PLAN.md:37`, `docs/upstream/COMMUNITY-DRAFTS-PHASE4.md:127`). Static code audit of both stock `npu_rv32.bin` and `OpenNPU` identifies **four compounding mechanisms**:

1. **100% hardware header-translation miss on 4-address mesh frames (`SOURCE-VERIFIED`):**
   - `OpenNPU` `wifi_rx.c:83-88` checks `if (!(w1 & 0x4000))` (MT7916 RXD 802.3 header-translation flag). 4-address (`ToDS=1, FromDS=1`) 802.11s/WDS mesh frames are **not** 802.3-translated by hardware (and WED v1 has no 4-address station path — `DP4-ACCELERATION.md:71`). Therefore **100% of mesh frames return `-1` (punt to host)** and can NEVER enter QDMA0 ring 6 / PPE!
2. **Double-hop Host Adaptor bottleneck (`SOURCE-VERIFIED`):**
   - Instead of MT7916 DMAing directly into Linux `mt7915e` NAPI rings, every punted mesh frame must traverse: `MT7916 -> NPU Packet SRAM -> NPU BA/parse (hart 1/2) -> NPU software host queue (256/512 slots, host.c) -> NPU hart 3 -> Host Adaptor 16B ring (512 slots) -> ARM IRQ -> airoha_npu_en7523.c NAPI -> mt7915e`.
   - Under bursty UDP mesh traffic, `host_full` stalls or `host_drop` occurs (`host.c:82-86`), explaining 46% UDP loss.
3. **OpenNPU single-hart dual-band polling budget (`SOURCE-VERIFIED`):**
   - Unlike stock (which dedicates hart 1 to 5G and hart 2 to 2.4G), `OpenNPU` `rx_schedule.c` runs **both bands on hart 1** with `RX_BUDGET = 8` frames/pass and `EMPTY_SKIP = 7`, adding scheduling jitter on pure-punt mesh bursts.
4. **Possible BA/WCID interaction on mesh peers (`HYPOTHESIS` — needs 2-node silicon trace):**
   - If mesh peer `ADD_BA` / `WCID` updates are not mirrored identically to NPU (`SET 4` `BA_WIN_SIZE` / `SET 14` `BAR_INFO`), BA reorder timeouts (`10` ticks in `rx_schedule.c:13-18`) can stall in-order release to ~2,300 fps!

**Reusable Techniques (Without Assuming Binary Compatibility):**
- From `OpenNPU`: (a) `NPU_MIB(0..30)` live diagnostic publication; (b) pause/ack synchronization before runtime config updates; (c) explicit release/acquire cold-boot BSS barrier; (d) late QDMA ring attachment; (e) keeping pure RV32IM compatibility (only the two `0x0005400f` boot cache words are required!).
- From Stock: (a) splitting 5 GHz (hart 1) and 2.4 GHz (hart 2) onto separate harts instead of sharing hart 1; (b) utilizing GDMA ch0 / `0x1ec00000..0x1ec0b7ff` only if benchmarking proves CPU copy overhead is the bottleneck.
