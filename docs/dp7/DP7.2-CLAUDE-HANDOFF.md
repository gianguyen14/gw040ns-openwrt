# DP7.2 — Handoff to Claude (Unknown Blocks & Firmware Archaeology)

Continues from [DP7.1-CLAUDE-HANDOFF.md](DP7.1-CLAUDE-HANDOFF.md). Pure static RE & firmware archaeology complete — zero production edits, zero firmware builds, zero MMIO writes, zero SMC calls, zero overclock.

---

## 1. Critical Safety & Architecture Discoveries for Claude

1. **BL31 `0x82000301` (`AIROHA_SIP_AVS_HANDLE`) INCOMPATIBILITY (`STOCK-VERIFIED`):**
   - GW040-NS's stock BL31 (`V7_3_267_700_verify_20240123_v099-dirty`) does **NOT** implement upstream `clk-en7523.c` ops `0xddddddd1` (`AIROHA_AVS_OP_FREQ_DYN_ADJ`) or `0xddddddd2` (`AIROHA_AVS_OP_GET_FREQ`)! Calling them prints `Warning : ecnt_avs_handler r1 not support` and returns `-2`.
   - Stock `0x82000301` only accepts `x1 = 0` (drop to 500 MHz) or `x1 = 1` (restore saved `oriarmpll`), gated by cached eFuse byte `0xbb` (IDDQ). Passing `x1 = 0, x2 = 0x100` safely returns IDDQ without touching any PLL.
   - **Impact on CPUFreq:** Do NOT assume upstream SMC CPUFreq works on GW040-NS BL31. Keep CPUFreq disabled/safe until silicon `pkgid` + boot-clock verification.
2. **EXTREME DANGER — NEVER CALL SMC `0x82000001` (`"PKID"` / `"SKEY"`) (`STOCK-VERIFIED`):**
   - Disassembly of `0x80004d3c` proves `"PKID"` (`0x44494b50`) **WRITES** eFuse row 0 via `efuse_write_data` (`0x1fbf8208..0x1fbf821c` + VPP rail `0x1fbf0200`/`0x1fbf0214`) — it is **NOT** a read helper! `"SKEY"` writes the secure key eFuse. **Never invoke `0x82000001` on real silicon.**
3. **NPU GDMA Channel 0 Hardcoded Ownership (`STOCK-VERIFIED`):**
   - `npu_rv32.bin` @ `0x84005c8c..0x84005cd6` directly writes `0x1fb30000..0x1fb30008` (GDMA ch0). Linux `airoha-gdma` **MUST** reserve ch0/ch1 (`airoha,npu-gdma`) and **NEVER** assert global `EN7523_GDMA_RST` while NPU is active.
4. **Watchdog `0x1fbf0100`/`0x1fbf012c`/`0x1fbf0138` Independently Verified (`STOCK-VERIFIED`):**
   - BL31 `PSCI_SYSTEM_RESET` (`0x80005d70`) literally uses APB Timer 3 / WDT (`0x1fbf0100` bit 5 & bit 25, `0x1fbf012c`, `0x1fbf0138 = 1`) for cold SoC reboot — independent hardware confirmation for `airoha_wdt.c`!
5. **Read-Only RBUS Contention & Post-Mortem Diagnostics (`STOCK-VERIFIED`):**
   - Safe, **100% read-only** debugfs candidates for Claude (zero writes needed):
     - `0x1fa000d0` (`TIMEOUT_STS0`) & `0x1fa000d4` (`TIMEOUT_STS1`, faulting `errAddr`) — survives reboot to diagnose MMIO hangs!
     - `0x1fa000f4..0x1fa0010c` (`Block_Cnt0..6`) & `0x1fa00134..0x1fa0014c` (`DMA_Port0..6`) — BL2 already enables `Block_en = 1` & `Block_Mask = ~0x7f`! Empirically map ports `0..6` to DMA masters by running one engine at a time on silicon.
     - `0x1efbc80c` (`cpu_top` `rdbypass_cnt`).
   - **NEVER write** `0x1efbc800..0x1efbc808` (`cpu_top` bufferable/rdbypass/pending) or `0x1fa000d8..0x1fa000f0` without full validation.
6. **Zero Dead Ends Left to Chase:**
   - `0x1fb90000` (`'u3h'`), `0x1fa84700` (`'ippc'`), `0x1fc00000` (`'tc3162'`) = dead legacy MIPS resources.
   - `0x1fa27000`, `0x1fa2d000` = binary table scan false positives.
   - `0x1e82xxxx`/`0x1e860000` = BL2 `.data`/`.bss`/stack inside 384 KiB NPU Packet SRAM.
   - `0x1fb22000`/`0x1fb26000` = `DRAMC_NAO`/`DDRPHY_NAO` (boot-only calibration; `airoha-dramc.c` only needs AO `0x1fb24000`/`0x1fb28000`).
   - `UNZIPMEM_SEL` (`0x1fb00954`) = 0 callers anywhere; no HW decompression engine exists.
   - Stock `npu_rv32.bin` (`V1.001`, Nov 10 2022) = Wi-Fi RX/BA/QDMA0/PPE only (zero tunnel/crypto/TR471/DBA/L4S).
7. **NPU 39 MiB Reserved DRAM (`0x84000000..0x86e00000`):**
   - Active proven usage is `25 MiB` (`1 MiB` binary/stacks + `22 MiB` pkt + `2 MiB` BA); `12–14 MiB` appears unreferenced by `airoha_npu_en7523.c`, **but DO NOT reclaim** without first running a poison-pattern silicon soak test under heavy `wifi_up` + `downstream` traffic.

---

## 2. DP7.2 Deliverables Index

- [DP7.2-UNKNOWN-MMIO.md](DP7.2-UNKNOWN-MMIO.md) — 14/14 undecoded DP7.1 regions resolved, 7 partial upgraded, 4 new blocks discovered, honest gap log
- [DP7.2-UNZIPMEM.md](DP7.2-UNZIPMEM.md) — `NP-SCU + 0x954` disassembly, 0-caller audit, `down_Unzip`/`up_Unzip` software semaphore proof
- [DP7.2-SMC-INVENTORY.md](DP7.2-SMC-INVENTORY.md) — complete BL31 `rt_svc_descs`, `ecnt_sip_svc`, `arm_arch_svc`, `std_svc`/PSCI, PLL table, MMIO map
- [DP7.2-NPU-MEMORY-MAP.md](DP7.2-NPU-MEMORY-MAP.md) — MediaTek `MD32RV` RV32IMC + PMA + internal `0x1ec0xxxx` fabric + GDMA ch0 proof + 39 MiB DRAM audit
- [DP7.2-RBUS-REVERSE.md](DP7.2-RBUS-REVERSE.md) — 33 decoded RBUS registers (`0x1fa000a0..0x1fa0014c`) + `cpu_top` (`0x1efbc800`) + contention safety
- [DP7.2-MMIO-COVERAGE.json](DP7.2-MMIO-COVERAGE.json) — machine-readable v2 MMIO coverage matrix (`remaining_undecoded: 0`, `remaining_partial: 6`)
- [DP7.2-CLAUDE-HANDOFF.md](DP7.2-CLAUDE-HANDOFF.md) — this handoff document
