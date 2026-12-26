# GW040-NS stock `hw_nat.ko`: reverse-engineering notes (v1.3.0-exp3)

These notes answer the questions the v1.3.0 HW-NAT work depends on: FOE
entry stride, `TB_CFG` BIT(3), IPv4/IPv6 field offsets, and how the stock
driver starts, stops and clears the PPE.

All findings are **[STOCK-RE]**: they come from disassembling the stock
firmware binaries. None of them was observed on a running modem. The binary
itself is proprietary and is **not** in this repository or in any release.
Only addresses and short descriptions are quoted here.

## 0. Provenance

| Item | Value |
|---|---|
| Source | `rootfs` squashfs extracted from the GW040-NS MTD dump (private) |
| Module | `/lib/modules/hw_nat.ko`, "Ralink Hardware NAT v2.01", license=Proprietary, not stripped |
| SHA-256 | `08d7e292386f7ee6304a1a41ef829b046f9e5a17c6334836edb281ef4891a989` |
| Same file | byte-identical to the `G040E5VN…` firmware image extract (`userfs/profile.cfg` names `GW040-NS`, `TCSUPPORT_CPU_EN7523=y`, `TCSUPPORT_RA_HWNAT=y`) |
| Tool | `arm-linux-gnueabi-objdump -dr` (relocations resolved), `readelf -r` |
| Addresses | `.text` offsets inside the module (no load address) |

## 1. Entry size is 64 bytes on GW040-NS

**How the module is loaded.** `usr/script/lib_modules`, function
`modules_insmod_hw_nat()`, runs
`insmod /lib/modules/hw_nat.ko SRAM_FOE_NUM=7` when
`TCSUPPORT_CPU_EN7523` is set. `PPE_FOE_LEN` is **not** passed.

**Module parameter defaults.** The `__param` table and `.data` give:

| Parameter | Variable | Default |
|---|---|---|
| `PPE_FOE_LEN` | `.data+0x18` | **0x40 = 64** |
| `SRAM_FOE_NUM` | `.data+0x10` | 16 (7 from insmod) |
| `FOE_NUM` | `.data+0x08` | 16 |
| `PPE_TYPE` | `.data+0x20` | 3 |

`gPpeFoeSize` is `.data+0x1c`, also 64.

**`init_module`, EN7523 branch** (taken when `GET_HIR()` is 10 or 12):

- `0x325c`: `SRAM_FOE_NUM == 7` → `0x41b4` prints
  "SRAM_FOE_NUM=%d, means PPE_FOE_NUM=512" and sets the SRAM entry count to
  512.
- `0x41cc`–`0x41dc`: `gPpeFoeSize = PPE_FOE_LEN` (64). The DRAM entry count
  is capped at 16384 for 64 B (8192 for 80 B, `0x42b4`).
- `0x3de4`/`0x40ac`: with 512 SRAM entries it prints
  "EN7523 PPE SRAM HW default setting is 512 at 64byte".
- `0x3cb0`: `foeSize == 64` → `0x4124`: `TB_CFG(0xbfb50e1c) &= ~BIT(3)`.
  `foeSize == 80` → `0x3cc4`: `|= BIT(3)`.

**Conclusion.** The GW040-NS stock firmware runs the PPE with **64-byte
entries, 512 SRAM entries and `TB_CFG` BIT(3) = 0**. That is what 950-40
programs (`PPE_TB_ENTRY_SIZE_MASK` from `PPE_ENTRY_SIZE == 80`, which is 0).

## 2. Field offsets (64-byte layout)

The print helpers `ipv4_hnapt_print()`, `ipv6_3_5t_print()` and
`dslite_4to6_print()` are word-indexed templates. `ipv6_3_5t_print()` prints
up to 20 words, i.e. the **80-byte** IPv6 template (data@52, ib2@56,
SP_TAG@60, full SMAC). This is the template b04cf6cb cites. It is used only
when `foeSize == 80`. On GW040-NS it never applies (§1).

The offsets the hardware really uses come from the code that **fills**
entries. In `PpeFillInL2Info()` (`0x1b470`), `FoeSetMacInfo(p, mac)` stores
`mac[0..3]` big-endian at `p+0..3` and `mac[4..5]` at `p+7, p+6`.

- **IPv4 HNAPT** (generic branch `0x1b4f0`, and `0x1b6f0`):
  - DMAC at +48;
  - SMAC at +56;
  - vlan1 at +44, etype/SP_TAG at +46;
  - vlan2 at +52;
  - PPPoE id at +60.

  With `ib2` = word 4 (+16) and `data` = word 10 (+40), this matches the
  `ipv4_hnapt_print()` labels and 950-40's
  `static_assert`s (`ipv4.ib2 @16`, `ipv4.data @40`, `ipv4.l2.etype @46`).
- **IPv6, 64 bytes** (branch `0x1b654`, taken only when
  `gPpeFoeSize == 64`):
  - SMAC is **not** stored. Its index from `find_and_update_shrink_table()`
    goes into byte 62 bits [4:0] (SMAC_ID).
  - DMAC is at +52.
  - Halfwords at +48 (vlan1), +50 (etype/SP_TAG), +56 (vlan2) and +60
    (PPPoE).

  With `data` at word 10 (+40) and `ib2` at word 11 (+44), this is exactly
  950-40's `ipv6.data @40`, `ipv6.ib2 @44`, `ipv6.l2.etype @50`, and
  upstream's 64-byte `airoha_foe_mac_info` with `smac_id`.

### b04cf6cb verdict

b04cf6cb ("fix the EN7523 IPv6 FOE entry layout", 80-byte IPv6 arm, full
SMAC) is correct for a firmware that loads `hw_nat.ko` with
`PPE_FOE_LEN=80`. The cited Zyxel EX3501-T0 print helper is the same
80-byte template. It is **wrong for GW040-NS**, which runs 64-byte entries.
Cherry-picking it would make `sizeof(struct airoha_foe_entry)` 80 while the
table is 64-byte. **Not cherry-picked.**

If a later release wants 80-byte entries, it has to switch the entire table
format: `PPE_ENTRY_SIZE`, `TB_CFG` BIT(3), SRAM entry count 256, and every
`static_assert`. b04cf6cb alone is not enough.

## 3. Starting, stopping and clearing the PPE

Register-access helpers: `RegModifyBits(addr, val, bit, width)` (`0xc23c`),
`get_frame_engine_data` / `set_frame_engine_data`. `PPE_GLO_CFG` is
`0xbfb50e00`.

| Function | What it does to `PPE_GLO_CFG` |
|---|---|
| `init_module` `0x3af8`–`0x3be4` | sets bit 1, 8, 9, 6; clears 5, 4, 3, 2; (HIR 10/12: sets 15); **EN (bit 0) last** |
| `init_module` `0x3fcc` | bits 16, 17 |
| `cleanup_module` `0x42c8` | `SetGdmaFwd(0)` (GDM forwarding away from the PPE, via `fe_core` hooks) **first**, then `PpeSetCacheEbl(0)`, then **EN cleared first** of the GLO_CFG bits |
| `ecnt_ppe_do_nptv6_mode` | bit 17 only |
| any other function | read only (bit 6, bit 17) |

Findings:

- **Stock never stops the engine at runtime.** EN is written only at module
  init and exit.
- **Stock never polls BUSY (bit 31).** There is no BUSY read anywhere, and
  no delay between clearing EN and the following writes.
- On unload, stock first **stops feeding packets into the PPE** (GDM forward
  config, `SetGdmaFwd(0)`) and only then clears EN.
- On load: tables are set, EN is set, then the SRAM table is wiped
  (`FoeDelSramEntryAll`, `0x3d60`, EN7523 only). GDM forwarding to the PPE
  (`SetGdmaFwd(1)`) is enabled **last**.

### SRAM port

- `sramSetEntryValue` (`0xc6c0`): `RAM_CTRL(0xbfb50f1c) = (idx<<8)&0xffff00 | WR | REQ`,
  then polls `ACK` (bit 31) up to 10 times with no delay. On timeout it
  returns `-ETIME`.
- `sramGetEntryValue` (`0xc738`): the same with `REQ` only.
- `sramSetOneEntry` (`0xc7b0`): writes `RAM_ENTRY[0..foeSize/4-1]`
  (`0xbfb50f20+`).
- `setPpeEntry` (`0xc7f8`), under a spinlock with IRQs off: `memcpy` into the
  DRAM shadow at `PpeFoeBase + idx*foeSize`, then pushes it through the SRAM
  port.
- `FoeDelSramEntryAll` (`0xccec`, EN7523 only), under a spinlock with IRQs
  off: for every SRAM index, zero the shadow, write `RAM_ENTRY[0]=0` (only
  `ib1`) and commit. Called at init with **EN set**.
- `hwnat_delete_foe_entry_unlock` (`0x19198`) deletes one entry at runtime by
  zeroing the whole entry and `setPpeEntry`. **The engine stays running.**
- `ppeCacheClearAll` / `ppeCacheClearOne` (`0xf34`) return immediately on
  HIR 10/12. EN7523 has no PPE cache to flush.

What this means for 950-40:

| Stock fact | Consequence for 950-40 |
|---|---|
| SRAM port used only with EN=1 | rc3 used it with EN=0 and with the SRAM table off, and on hardware the port did not answer. 950-90 uses it like stock. Before that: use with EN=0 was **unverified**. exp3 adds a canary self-test and fails closed. Upstream's probe-time `airoha_ppe_flush_sram_entries()` already writes the SRAM with EN=0, so a GW040-NS dmesg without "failed to flush SRAM entry" would show that *writes* are ACKed while stopped. |
| BUSY never used | BUSY semantics are unknown. exp3 adds a 20 ms settle gap plus a second read-back, and counts `late_writeback`. |
| Deletes in place under traffic | The vendor relies on a write-back never restoring a deleted entry. That is consistent with an **ib1-only** write-back (INFERRED). Under a full-entry write-back profile, stock deletes would be unreliable too (twin vector PPE-BIND-01). |
| SRAM wiped at init | exp3: the first engine start goes through the same wipe + verify gate. Before exp3, `hw_init` started the engine on whatever the SRAM held. |
| GDM forward redirected before EN clear | Adopted in 950-90. It was left out because v1.2.0 was thought to run with EN=0 and the ingress on PPE1. On hardware EN is 1 at that time, so rc3 was the first to stop the engine with the ingress on it, and the connection was lost. |

## 4. `TB_CFG` / `TB_HASH_CFG` and the chip ID

Stock compares `GET_HIR()` with 10 and with 12. Two clues say EN7523 is
**HIR 12** (**[INFERRED]**):

- `thermal.ko` (driver version string `7523.3.20220609`, messages
  "en7523 CPU reported temperature") initialises only when `GET_HIR() == 12`.
- In `hw_nat.ko`, `0x3d84` sends HIR 12 to `0x3ffc`. That branch sets
  `TB_CFG` bits 31 and 30 and `TB_HASH_CFG(0xe50)` bit 24, then bit 29
  (`0x3dc8`). HIR 10 clears bit 30 instead.

950-40 sets `TB_CFG` 31/30/29 (`EN7523_PPE_SRAM_TABLE_EN`, `DRAM_TABLE_EN`,
`SRAM_HASH1_EN`), the same as stock HIR 12. It does **not** set
`TB_HASH_CFG` bit 24. That bit is unknown on EN7523 (on EN7581 it is
`DRAM_HASH1_EN`). It can only change hash placement and capacity, not
forwarding safety, so it is left as is. Check: the read-only `devmem` line in
`tests/twin/run_ppe_vectors.sh --target device`.

## 5. QDMA congestion (58c59825 context)

- Our driver sets `REG_TXQ_CNGST_CFG` (QDMA+0x10a0) `DROP_EN | DEI_DROP_EN`.
- Stock `qdma_wan.ko` (EN7516-family QDMA code) configures TXQ congestion
  at runtime through `qdma_set_txq_cngst_cfg` and its `qdmamgr_wan` ioctls.
  The stock scripts toggle `/proc/tc3162/fe_dyn_qdma_wan_txq_cngst`
  (`cache_on.sh` writes 0, `cache_off.sh` writes 1).
- The stock run-time value cannot be read from a static image.

See `docs/v130-exp3-upstream-review.md` §2.

## 6. Invalidate, drain, cache and reset (exp4 pass)

Question: does the stock module, or upstream's related code, show a way to
drain the PPE, invalidate an entry reliably, or reset it? Findings only; the
meaning of `BUSY` is **not** derived here.

### Stock `hw_nat.ko` (VERIFIED-STOCK-RE)

| Function | EN7523 (HIR 10/12) behaviour |
|---|---|
| `ppeCacheClearAll` (`0x4750`), `ppeCacheClearOne` (`0x47cc`) | return at once. The cache request/poll path ("request for clean cache is timeout", `PpeSetCacheEbl` `0x15e4`, register `0xf34` bit 0) exists only for other chip IDs. EN7523 has no PPE cache to flush. |
| `hwnat_delete_foe_entry_unlock` (`0x19198`) | `getPpeEntry(idx)`, zero the **whole** entry (`gPpeFoeSize` bytes), `setPpeEntry(idx)`. For idx < 16384 only. No engine stop, no BUSY read, no delay, no cache operation. |
| `FoeDelSramEntryAll` (`0xccec`) | zeroes `ib1` of every SRAM entry through the SRAM port, at init, with EN already set. |
| `cleanup_module` (`0x42c8`) | `SetGdmaFwd(0)` (stop feeding the PPE) first, then cache off, then EN cleared. |
| PPE reset | none. No string or function in the module refers to a PPE or FE reset; `PPE_GLO_CFG` is written only by `init_module`, `cleanup_module` and the NPTv6 helper. |

So stock never needed a drain on EN7523: it deletes in place and relies on the
hardware not restoring the old entry. That is consistent with either "no
write-back ever restores a deleted entry" or "it does, and stock is exposed to
it". The binary cannot tell these apart (INFERRED either way).

### Upstream, other EcoNet SoCs (VERIFIED-SRC, `airoha_all`, V1 engine)

`airoha_ppe_v1_engine_disarm()` restores the GDM ingress to the CPU first,
then flushes the table, then clears `EN`. `airoha_ppe_v1_engine_arm()` polls
`PPE_GLO_CFG_BUSY` **before** setting `EN` and returns `-EBUSY` on timeout.
That is EN751221/EN7528 code, not EN7523: it shows how the vendor-family
sequence is ordered, not what the EN7523 `BUSY` bit means.

### What this changes

- **Ordering.** Stock and upstream V1 both stop feeding the PPE (GDM
  redirect) before clearing `EN`. Our gate only clears `EN`. The GDM ports stay
  pointed at PPE1, which was taken for the v1.2.0 state (EN=0; on hardware EN is 1 there; traffic goes via
  the CPU). A GDM redirect would be a stronger drain and is the obvious
  candidate for a hardware A/B (`UNVERIFIED`; not implemented, because it
  changes a verified datapath).
- **BUSY.** Our gate already refuses to restart while `BUSY` is set after the
  settle gap; this matches upstream's "wait for BUSY clear before arming".
  Whether `BUSY` can be set at all with `EN=0` on an idle EN7523 is what
  `gw040ns-ppe-diag busy` measures in the RAM-boot image. Under traffic it is
  still unknown.
- **Cache / reset.** Nothing to add: no cache on EN7523, no reset domain used
  by stock. A full FE reset as a last-resort drain is not available from the
  evidence and was not added.

## 7. Ingress steering and the FE reset path (exp5 pass)

All of this is static reading of the stock 4.4.115 modules (`hw_nat.ko`,
`fe_core.ko`, `qdma_lan.ko`, `qdma_wan.ko`). Instruction-level facts are
`VERIFIED-STOCK-RE`; what a register or hook *means* is `INFERRED` unless
stated. Nothing here is `VERIFIED-HW`.

### 7.1 GDM ingress follows PPE `EN` in stock

`qdma_lan.ko::qdma_fwd_cfg_timer_expires` (and the same function in
`qdma_wan.ko`) is a periodic timer. It reads `PPE_GLO_CFG` (`0xbfb50e00`) and
tests bit 0 (`EN`):

| `EN` | action |
|---|---|
| 1 | for GDM index 0..3, `__ECNT_HOOK(0x13, ..)` with forward port **4** |
| 0 | the same four calls with forward port **5** |

`SetGdmaFwd()` in `hw_nat.ko` (`0x11a8`) issues the same group-0x13 hook
sequence (ports 4/5, per GDM index) and, on HIR != 10, writes `0x55500` or
`0x500` to a frame-engine register. Port numbers 4 and 5 match the upstream
`FE_PSE_PORT_PPE1` (4) and `FE_PSE_PORT_CDM2` (5). So stock re-asserts "PPE1
while EN=1, CDM2 while EN=0" on a timer and in `SetGdmaFwd`.

Not recovered: the register behind hook group 0x13 (the handler is reached
through an `ecnt_register_hook` table in another module), so the exact GDM
register and bitmask for EN7523 are taken from the upstream
`GDM_FWD_CFG` layout (`0x0500` GDM1, `0x1500` GDM2, four 4-bit classes), not
from stock. The mapping group 0x13 -> `GDM_FWD_CFG` is `INFERRED`.

Consequence for the A/B knob: the "off" target is not CDM1 by assumption.
Stock uses 5; this driver programs CDM1 or CDM2 per QDMA in `PPE_DFT_CPORT`.
`en7523_drain_port` defaults to "whatever `PPE_DFT_CPORT` holds for that GDM"
and can be forced to 0 or 5.

### 7.2 `fe_core.ko`: drain then SCU reset (not used by hw_nat)

`fe_do_scu_reset` (`0x106f8`) and `fe_do_core_reset` (`0x109c4`):

1. hooks 0x11, 0x12, 0x19 (read a state byte), 0x17 (value 13, 6), 0x14
   (12, 13, 14): stop traffic classes (meaning `INFERRED` from the call
   pattern)
2. `arm_delay_ops` delay of `0x066665b0` (units not recovered)
3. up to 5 times: OR of FE registers `0x110`, `0x118`, `0x11c`; leave early
   when zero, else print "WARNING!do scu reset when there is pkt in PSE!"
4. SCU `0xbfb00834`: set bit 21 (`0x200000`), clear it again, delay
5. undo steps 1 in reverse

So stock has a *drain-then-reset* sequence for the whole frame engine
(PSE), including a "packets in PSE" poll, and it is not applied to the PPE
alone. `hw_nat.ko` never calls it. It is driven from `fe_api_do_fe_reset`,
`fe_pse_reset_*` (a PSE-stall watchdog with `fe_pse_reset_threshold` and
`fe_pse_reset_action`).

Not adopted: an FE reset resets QDMA/GDM too and would drop GPON traffic and
possibly the xPON datapath; it is a last-resort recovery and its effect on the
GPON MAC is unknown. Recorded as a candidate for a *fault* path only, behind
hardware evidence.

### 7.3 Other stock PPE register users

- `qdma_lan/wan.ko` also read `0xbfb50f18`: it is a VLAN TPID compare
  (`isTPID`), not a PPE control register.
- `fe_core.ko` uses `0xbfb50e00` (read) in `fe_isr`/`init_module`.
- No stock module writes a PPE cache, flush or reset register on EN7523.

### 7.4 What stays unknown (for H-01)

| Question | Evidence |
|---|---|
| Does `EN=0` stop write-back of an entry already in the pipeline | none (stock never stops EN at runtime) |
| Does `BUSY` cover that write-back | none (stock never reads BUSY) |
| Does steering GDM ingress away first help | stock does it, but it also keeps the engine running; no timing data |
| Is there a reset that drains the PPE | only the whole-FE reset in 7.2 |

## 8. Hook group 0x13 resolved: GDM forwarding register (exp5b)

Method: instruction-level reading of the stock modules (objdump of the
user's own firmware), plus `scripts/re/stock-fwcfg-trace.py` for the constants.
No stock binary is shipped. Labels: `VERIFIED-STOCK-RE` for instructions,
`INFERRED` for meaning.

1. **Registrants.** The hook ops structs carry the group at +0x1c
   (`ecnt_hook_ops`): `qdma_wan` 0x11, `qdma_lan` 0x12, **`fe_core`
   `ecnt_fe_api_op` 0x13**, `hw_nat` PPE 0x14, `eth` 0x17. So
   `__ECNT_HOOK(0x13, 0, data)` is handled by `fe_core::ecnt_fe_api_hook`
   (0xf688), which indexes `fe_operation[data[0]]`.
2. **Op 10** is `fe_api_set_fw_cfg` (0xca1c). It does, with no barrier, no
   read-back and no BUSY/EN check:
   - `base = {0: FE+0x0500, 1: FE+0x1500, else: FE+0x1100}[data[1]]` (GDM1,
     GDM2, GDM3 forward-config registers; same addresses as upstream
     `REG_GDM_FWD_CFG`);
   - `shift = {0: 0, 1: 4, 2: 8, 3: 12}[data[14]]`, mask `0xf << shift`;
   - `reg = (reg & ~mask) | (data[15] << shift)`.
   So the 4-bit-per-class layout assumed by the driver (UCFQ 15:12, BCFQ
   11:8, MCFQ 7:4, OCFQ 3:0) matches stock's field arithmetic.
3. **Who calls it.** `qdma_lan::qdma_fwd_cfg_timer_expires` (GDM index 0 =
   GDM1) and `qdma_wan::qdma_fwd_cfg_timer_expires` (index 1 = GDM2) read
   `PPE_GLO_CFG` (FE+0xe00) bit 0. EN=1 -> port 4 (PPE1), EN=0 -> port 5
   (CDM2), for classes 0, 1 and 2 only. **Class 3 (bits 15:12) is never
   touched**, so stock does not move that class away from the PPE when EN
   drops. (This corrects the earlier note "GDM idx 0..3": the 0..3 loop is
   over classes, and the timer covers two GDMs, one each.) `SetGdmaFwd` in
   `hw_nat` uses the same op with ports 4/5.
4. **Timer arming:** superseded by §9 (it is never armed in the module set). Whether the field order matches upstream class names on EN7523
   is `INFERRED` (arithmetic equal, names are upstream's).

Consequences for H-01:
- Stock **does not drain by steering in step with EN**: the timer is
  asynchronous to EN and leaves class 3 alone. It is not a proven drain
  sequence; H-01 stays open.
- The CPU-side target is settled in §9: stock's static disable steering is
  GDM1 -> CDM1, GDM2 -> CDM2, which equals the AUTO drain. (An earlier
  reading of this section, "CDM2 for both", came from the dormant timer.)
- No part of this is verified on silicon.

## 9. Stock steering is static, not timer-driven (exp5c)

Method as §8, plus `scripts/re/emu-setgdmafwd.py` (Unicorn emulation of the
real `SetGdmaFwd` instructions with recording stubs). Emulation of stock code
is `MODEL-TESTED`; the code itself is `VERIFIED-STOCK-RE`.

**The fwd-cfg timer is never armed.** In both `qdma_lan.ko` and `qdma_wan.ko`
the timer sits at `gpQdmaPriv+0x5a8`. Its only references are
`init_timer_key` (in `qdma_reset` and one init function; sets `function =
qdma_fwd_cfg_timer_expires`, `data = qdma_*_fwd_timer`) and `del_timer_sync`
at exit. No `mod_timer`/`add_timer` takes that address (the other
`mod_timer` sites are the debug timers `qdma_dma_busy_timer`,
`qdma_trigger_timer`, `qdma_reg_polling_timer`, `qdma_dump_dbg_cntr_value`),
and no other module references `gpQdmaPriv`. So in this module set the
callback is dormant (`VERIFIED-STOCK-RE` for the absence of arming sites;
"dormant at run time" is `INFERRED`, it assumes nothing in the kernel image
arms it). The exported `qdma_lan_fwd_timer` / `qdma_wan_fwd_timer` words are
only the timer's `data` argument and are also written by xpon's
`xmcs_set_storm_ctrl_config` as a storm-control threshold: a reused name, not
a period.

Indirect arming was checked too: the `mod_timer` sites in `qdma_dump_dma_busy`
and the other debug functions use static timer objects (relocations to local
symbols), not `gpQdmaPriv+0x5a8`; the kernel image cannot reach a module-private
timer, and `gpQdmaPriv` is not exported.

**What stock really does** is `hw_nat::SetGdmaFwd(enable)`: called with 1 at
the end of `init_module` (after `ecnt_register_hook`) and with 0 in
`cleanup_module` **before** `PpeSetCacheEbl(0)` and before EN is cleared. For
each GDM it issues the op-10 hook for **all four classes (0..3)**:

| input | GDM1 | GDM2 | GDM3 (only `GET_HIR()==10`) | `FE+0xe48` |
|---|---|---|---|---|
| enable, XSI=0, AE_SEL=0 | 4 (PPE1) | 4 | 4 | 0x00000500 |
| enable, XSI=1 or AE_SEL=1 | 4 | 3 | 4 | 0x500 / 0x55500 (XSI) |
| disable, XSI=0 | **0 (CDM1)** | **5 (CDM2)** | 0 | 0x00000500 |
| disable, XSI=1 | 0 | 5 | 5 | 0x00055500 |

`g_wan_mode == 1` skips the GDM2 block entirely. `FE+0xe48` is upstream's
`PPE_DFT_CPORT0` (GLO_CFG+0x48); the value has fport 2 -> CDM2 (5), and
`XSI` adds fports 3 and 4. `TCSUPPORT_WAN_XSI_VAL`, `TCSUPPORT_AE_WAN_SEL_VAL`
and `g_wan_mode` are kernel variables in `.bss` (zero in the image); their
run-time values on the GW040 are not known (`UNVERIFIED`; XSI=0 is the
expectation for a GPON board with no 10G port).

Consequences:
1. The stock disable steering is **GDM1 -> CDM1, GDM2 -> CDM2, all four
   classes**. That is exactly what `en7523_drain=1` with the AUTO port does
   (CPU port from `PPE_DFT_CPORT`). The "CDM2 for both" in §8 was wrong; it
   came from the dormant timer. `en7523_drain_port=5` is **not** a stock
   configuration for GDM1.
2. Stock steers away **before** clearing EN, for all classes including 3. Our
   `en7523_drain` order must stay: steer, wait for `drain_us`, clear EN, poll
   BUSY. Stock has no EN-following asynchronous steering at all.
3. Enable-side steering at stock init is also all four classes. Our
   `gdm_redirect` should therefore restore **all four** classes, not only a
   subset (the driver already treats the register as one unit).
4. Hardware ID: §4 above infers EN7523 = `GET_HIR()==12` (thermal driver and
   the TB_CFG branch). Under that reading the GDM3 steering (`GET_HIR()==10`
   only) would not apply to the GW040. HIR 12 is `INFERRED` (the register
   `(sysbase+0x64)>>16` was never read on a unit), so keep GDM3 as a model
   profile, not as a fact either way. (An earlier draft of this section called HIR 10 the
   EN7523 branch; that contradicted §4 and is corrected here.)

**Address anomaly: resolved (`VERIFIED-STOCK-RE` for the mechanism).** The
kernel helpers `get_frame_engine_data` / `set_frame_engine_data` (kernel image,
decompressed from the stock FIT; `0xc00a54a0` / `0xc00a5158`) do this: if
`addr > 0xa0000000` (unsigned) the physical address is `addr & 0x1fffffff`,
otherwise it is taken as is; it must be 4-byte aligned and fall in one of three
windows (`0x1fb50000`+0x2600, `0x1fb54000`+0x4000, `0x1fb58000`+0x8000);
anything else prints `Datapath(%s) get reg error, reg=0x%08X`, a read returns 0
and a write is dropped.

`hw_nat` has 163 sites that look like `sub rX, rY, #0x81000000` (a few `add`).
Read literally, `0xbfb5xxxx - 0x81000000 = 0x3eb5xxxx` would be rejected. That
reading is **wrong**: the module's vermagic is `4.4.115 SMP mod_unload ARMv7
p2v8`, i.e. built with `CONFIG_ARM_PATCH_PHYS_VIRT`. `0x81000000` is the
kernel's `__PV_BITS_31_24` placeholder. All 163 instructions are listed in the
module's `.pv_table` (163 entries, every one an `add`/`sub` with immediate
encoding `0x481` = `0x81` ror 8), and the module loader rewrites the immediate
byte at load time with `PHYS_OFFSET - PAGE_OFFSET`. With `PHYS_OFFSET`
`0x80000000` and `PAGE_OFFSET` `0xc0000000` (the kernel text is at
`0xc0088000`) the patched constant is `0xc0000000`, so the `sub` form is a
`__phys_to_virt()`: `0xbfb50e48 - 0xc0000000 = 0xffb50e48`, which the helper
masks to `0x1fb50e48`, inside the first window. The loader path is now read from the stock kernel image
(`VERIFIED-STOCK-RE`): `module_finalize` (`0xc008f6xx`) looks up the module
section named `.pv_table` (string at `0xc066bdd4`) and calls
`fixup_pv_table(start, size)` (`0xc00896a0`), whose worker (`0xc008964c`)
does, for each entry, `insn = (insn & ~0xff) | (__pv_offset >> 24)` when the
instruction has a rotated immediate (`tst ip, #0xf00`). With
`__pv_offset = PHYS_OFFSET - PAGE_OFFSET = 0x80000000 - 0xc0000000` the byte is
`0xc0`, i.e. the immediate becomes `0xc0000000`. `PAGE_OFFSET` is visible in the
kernel text addresses; `PHYS_OFFSET = 0x80000000` is the EN7523 DRAM base
(`INFERRED` for this stock kernel, `VERIFIED-SRC` for the OpenWrt DTS that
boots on this SoC). (`__pv_offset` itself is set in `head.S` at boot; that code was
not read.)
The vendor code simply wraps a KSEG1-style constant in `phys_to_virt()`.

Consequences:
- The earlier "67 rejected" result was a static-analysis artifact, and the
  hypothesis H-C in §10 (stock never effectively writes the MTU block) loses
  its premise. The stock `FE+0xe20` FOE base, `FE+0xe04`, `FE+0xe48`, the MTU
  block, cache and `setup_ip_chk` writes all reach the hardware.
- Stock `dmesg` should have no `get reg error` from `hw_nat`. The diagnostic in
  §11 stays as a cheap check of this conclusion, not as the arbiter of a doubt.
- The register meanings in §9/§10 that came from `sub`-form sites are as valid
  as those from plain sites.

## 10. `PPE_MTU_*` and the 0xf0c block

`PpeSetMtu(mtu)` (no HIR check) writes the 0xf0c.. block, and
`PpeSetLargePktSupport` writes, for non-HIR-12 chips,
`FE+0xf0c = mtu | (mtu+4)<<16`, `+0xf10 = (mtu+8) | (mtu+12)<<16`,
`+0xf14 = mtu+16` (large-packet profile: 2000, 2004, ..., 2016). HIR 12 writes
nine such fields from `+0xf04`. On HIR 12, which is EN7523 per §4, large-packet support therefore programs
**nine fields from `+0x304`** (the same start as upstream's `REG_PPE_MTU(0,0)`,
two 14-bit fields per word), each `2000 + 4*index`; `PpeSetMtu` still writes
its five from `+0x30c`. So the block is "N fields, value = mtu + 4k"
and stock names the first `PPE_MTU_DRP` and the rest `PPE_MTU_VLYR_0..3`.

Two readings fit, and the stock code alone cannot separate them:

- **H-A (VLAN layers):** field k limits packets carrying k VLAN tags; +4 per
  tag. Fits the names and the +4 step.
- **H-B (egress fport index):** upstream indexes the same array by egress
  port (fields 1, 2, 7 for GDM1/GDM2/GDM4). Stock's EN7523 fields 4..8 would
  then be PPE1, CDM2, CDM3, ... and stock never sets the GDM1/GDM2 fields
  (they stay at reset default). The +4 step would be a vendor convenience.

Our driver follows upstream (H-B) and dumps all five words in `ppe_mtu_regs`.
- **H-C (stock never effectively writes them): refuted.** It depended on the
  `sub` addresses being rejected; they are `__phys_to_virt()` stubs patched at
  module load (§9), so the stock MTU writes are effective. Only H-A and H-B
  remain; §14 now favours H-A (stock register names).

A distinguishing test on silicon: write distinct values to each field and
send a frame of known length with 0, 1 and 2 VLAN tags through a bound flow
from GDM1 to GDM2; the field that changes the drop point identifies the
reading. Not run (no device I/O). `UNVERIFIED`.

## 11. Address audit of all accessor calls (exp6)

`scripts/re/fe-addr-audit.py hw_nat.ko [--list] [--nopv]` tracks the constant
passed in `r0` at every `get_frame_engine_data` / `set_frame_engine_data` call
(movw, movt, mov, add/sub/orr/bic immediates, register copies; straight-line
only), applies the p2v patch of §9 to the 163 `.pv_table` instructions, and
then the kernel helper's rules. Result for the stock `hw_nat.ko`: **233
accessor calls: 222 accepted, 0 rejected, 11 not constant in the straight-line
trace** (the tracker keeps callee-saved registers across calls; an earlier
revision that dropped them reported 176 / 0 / 57) (`VERIFIED-STOCK-RE` for the arithmetic). With `--nopv` (placeholder
read literally) it prints the old, wrong 109 / 67 / 57. The 11 unknowns are computed addresses.
`VERIFIED-STOCK-RE`; nothing about our driver changes.

Read-only diagnostics to run on a stock unit (no register is written; run only
when a device is available and authorised):

```sh
dmesg | grep -c 'get reg error'        # >0 means the helper rejected addresses
dmesg | grep -m5 'get reg error'       # which addresses (reg=0x%08X)
# the same registers through the vendor's own tool, to compare with the driver:
# FOE table base (phys 0x1fb50e20), GLO_CFG (0x1fb50e00), DFT_CPORT (0x1fb50e48),
# GDM1/GDM2 forward config (0x1fb50500 / 0x1fb51500), MTU block (0x1fb50f0c..14)
```
Expected: count 0 (§9). A non-zero count would mean the load-time patch value
is not what §9 infers.

## 12. Other-SoC source search (exp7)

No vendor `hw_nat` / `ra_hwnat_*` GPL source was found by web search (two
rounds, including EN7512/EN7521/EN7523 and `TCSUPPORT_RA_HWNAT` terms).
The only public EcoNet-side code that mentions the PPE is the net-next
EN751221/EN7528 Ethernet series (Sep 2026): its patch 2/2 says "PPE is not
supported at this time" and only maps the windows `0x1fb50c00-0x1fb51000`
(PPE), `0x1fb52000-0x1fb52400` (PPE accounting) and `0x1fb52400-0x1fb54000`
(unused), with RX descriptor `ppe_entry` bits 13..0 and `ETX_FPORT_PPE = 4`.
Those match our PPE offsets (`FE+0xe00..` falls in the first window) and the
port number 4 used by the stock steering; they give no register fields. The
series' later review replies and patch 1/2 were not read (`UNVERIFIED`).

Follow-up (rc1): patch 1/2 (binding) and the replies were read as far as the
archive showed them; the driver body of patch 2/2 was only partly readable, and
lore and patchwork refused access. The binding has one register window, two
QDMA interrupts and five resets, and no WED, WDMA or NPU. The comments seen
(Lunn: `phy-mode` in the example; Kicinski: split the series, build with `W=1`)
name no DMA, reset or PPE defect. No later version was found. The useful open
source for this SoC family is the `airoha_all` tree (§16).

## 13. How stock actually runs `hw_nat` (activation path)

`VERIFIED-STOCK-RE` from the stock rootfs (`userfs/profile.cfg`,
`usr/etc/init.d/rcS`, `usr/script/lib_modules`, `usr/script/wlan_load.sh`):

- Profile for this firmware: `TCSUPPORT_CPU_EN7523=y`, `TCSUPPORT_RA_HWNAT=y`,
  `TCSUPPORT_HWNAT_V3=y`, `TCSUPPORT_RA_HWNAT_ENHANCE_HOOK=y`,
  `TCSUPPORT_NPU=y`, `TCSUPPORT_NPU_WIFI_OFFLOAD=y`,
  `TCSUPPORT_WLAN_MT7916_TXOFFLOAD=y`, `TCSUPPORT_WLAN_MT7916D=y`.
- `modules_insmod_hw_nat` (rcS, after `modules_insmod_qdma`): only when
  `/proc/tc3162/sys_has_hwnat` exists, then on EN7523
  `insmod /lib/modules/hw_nat.ko SRAM_FOE_NUM=7` (module string: "means
  PPE_FOE_NUM=512", so 512 SRAM entries, as in our driver).
- `modules_insmod_npu` runs right after: `insmod npu.ko`, 10 ms, `insmod
  hostadpt.ko` (only with `TCSUPPORT_NPU_WIFI_OFFLOAD`).
- `wlan_load.sh`: `insmod mt7916_ap.ko`, then `mt_whnat.ko` because
  `TCSUPPORT_WLAN_MT7916_TXOFFLOAD` is set, and
  `echo $(tcapi get WLan11ac_Common NpuOffloadEn) > /proc/npu_offload_5G`:
  NPU Wi-Fi offload for the 5 GHz radio is a runtime switch.

So on this product stock loads **all** of `hw_nat` (PPE), `npu` + `hostadpt`
(NPU) and `mt_whnat` (WED) together; the PPE is not optional there, and
`hw_nat` registers hooks that `mt7916_ap`/`mt_whnat` call. What is actually
*written at runtime* by stock (as opposed to reachable in the binary) is not
known without a device: the S0 stage of `docs/SILICON-SESSION-RUNBOOK.md`
reads it back.

## 14. Stock PPE register names (from `PpeRegDump`)

`VERIFIED-STOCK-RE` (offset and name pairs read from the stock `PpeRegDump`
after the p2v patch of §9; `fe-addr-audit.py hw_nat.ko --regdump`). Offsets are
from the frame-engine base `0x1fb50000`; add nothing for PPE1 (it starts at
`FE+0xc00`, so `FE+0xe00` is `PPE+0x200`, upstream `GLO_CFG`).

```
0x1fb50e00 FE+0x0e00  PPE_GLO_CFG
0x1fb50e04 FE+0x0e04  PPE_FLOW_CFG
0x1fb50e08 FE+0x0e08  PPE_IP_PROT_CHK
0x1fb50e0c FE+0x0e0c  PPE_IP_PROT_0
0x1fb50e10 FE+0x0e10  PPE_IP_PROT_1
0x1fb50e14 FE+0x0e14  PPE_IP_PROT_2
0x1fb50e18 FE+0x0e18  PPE_IP_PROT_3
0x1fb50e1c FE+0x0e1c  PPE_TB_CFG
0x1fb50e20 FE+0x0e20  PPE_TB_BASE
0x1fb50e24 FE+0x0e24  PPE_TB_USED
0x1fb50e28 FE+0x0e28  PPE_BNDR
0x1fb50e2c FE+0x0e2c  PPE_BIND_LMT_0
0x1fb50e30 FE+0x0e30  PPE_BIND_LMT_1
0x1fb50e34 FE+0x0e34  PPE_KA
0x1fb50e38 FE+0x0e38  PPE_UNB_AGE
0x1fb50e3c FE+0x0e3c  PPE_BND_AGE_0
0x1fb50e40 FE+0x0e40  PPE_BND_AGE_1
0x1fb50e44 FE+0x0e44  PPE_HASH_SEED
0x1fb50e48 FE+0x0e48  PPE_DFP_CPORT
0x1fb50e84 FE+0x0e84  PPE_MCAST_PPSE
0x1fb50f00 FE+0x0f00  PPE_MTU_DRP
0x1fb50f04 FE+0x0f04  PPE_MTU_VLYR_0
0x1fb50f08 FE+0x0f08  PPE_MTU_VLYR_1
0x1fb50f0c FE+0x0f0c  PPE_MTU_VLYR_2
0x1fb50f10 FE+0x0f10  PPE_MTU_VLYR_3
0x1fb50f18 FE+0x0f18  PPE_VLAN_TPID
0x1fb50ff0 FE+0x0ff0  PPE_CRSN_MASK
0x1fb50f20 FE+0x0f20  CAH_CTRL
0x1fb50f24 FE+0x0f24  CAH_TAG_SRH
0x1fb50f28 FE+0x0f28  CAH_LINE_RW
0x1fb50f2c FE+0x0f2c  CAH_WDATA
0x1fb50f30 FE+0x0f30  CAH_RDATA
0x1fb50f08 FE+0x0f08  PPE_MTU_DRP
0x1fb50f0c FE+0x0f0c  PPE_MTU_VLYR_0
0x1fb50f10 FE+0x0f10  PPE_MTU_VLYR_1
0x1fb50f14 FE+0x0f14  PPE_MTU_VLYR_2
```

The dump has two MTU groups, for the two `GET_HIR()` families (the group at
`0xf00` is the HIR-12 layout that §10 attributes to EN7523): `PPE_MTU_DRP`
at `FE+0xf00`, then `PPE_MTU_VLYR_0..3` as consecutive registers. The other
family starts the same five registers at `0xf08`. Stock names the limits
**VLYR** (VLAN layer) and one **DRP** (drop) register; no register is named
after an egress port.

Arbitration of H-A (per VLAN layer, +4 per tag) against H-B (per egress port,
upstream indexing): the stock names and the `+4` step both point to **H-A**
(`INFERRED`; field widths and which half-word is which are not read), and the
upstream `FP_EGRESS_MTU(n)` indexing of the same offsets (`PPE+0x304 ..`) looks
like an EN7581 interpretation that is not what the EN7523 names say. Our driver
programs by egress port, so on EN7523 it fills the first fields of
`VLYR_0/VLYR_1` with port limits and leaves the rest 0. The stock text
"Hit bind and exceed MTU" shows an over-limit bound flow goes to the CPU, so
the failure direction is a slower path, not a drop (`INFERRED`). Silicon test
stays S1.3/S2 in `SILICON-SESSION-RUNBOOK.md`.

## 15. `__pv_offset`, the 11 computed accesses, and the entry cache (exp8)

**`__pv_offset` is `0xc0000000`: `VERIFIED-STOCK-RE`.** §9 left
`PHYS_OFFSET` inferred. The stock FIT loads and enters the kernel at
`0x80088000`. The image is linked at `0xc0088000` (the literal next to
`stext` is `0xc0088084`, `0xc0000000`). `__fixup_pv_table` (`0xc00881d0`)
computes run address minus link address, checks that it is a multiple of
16 MiB and stores it as `__pv_offset`: `0x80088210 - 0xc0088210 = 0xc0000000`.
The module loader ORs its top byte into the placeholders (§9).

**The 11 calls the address audit cannot resolve** are all explained:

| Call | Address |
|---|---|
| `foeHashL2bSmacEn` | `+0xe88`, lost at a branch by the tracker |
| `RegModifyBits` (2) | helper: address comes from the caller |
| `ppe_set_ether_type` (2) | `+0xed0 + 4 * (index / 2)`, UDF ethertype table |
| `sramSetDualEntry` | SRAM port data words, `+0xf20 + offset + 4 * i` |
| `FoeGetAllEntries` (3), `FoeDumpCacheData` (2) | read-only dumps; the second returns early on EN7523 |

**No entry cache to flush.** Mainline `mtk_ppe_stop()` clears the PPE cache and
our gate does not, so a stale cached entry looked possible. It is not:
`ppeCacheClearAll`, `ppeCacheClearOne`, `FoeClearCache`, `PpeSetCacheEbl` and
`PpeSetCacheMode` return at once for HIR 10 and 12, and on EN7523 the offsets
of the cache registers (`+0xf20..`) are the SRAM port (`VERIFIED-STOCK-RE`).
Nothing to add to the gate.

## 16. WED egress in a FOE entry (HIR 12)

For its Wi-Fi TX magic (`0x7615`) stock's `PpeSetForcePortInfoOffload` /
`PpeSetPortInfo` set PSE port 3 (GDM3) and `PSE_QOS`, NBQ from TX message bits
17:13, channel from bits 12:8 and the SP_TAG (`etype`) from the next halfword
(`VERIFIED-STOCK-RE`). The `airoha_all` driver fills the same fields with
NBQ = WDMA ring, channel = 6 + ring, etype = `wcid << 6 | bss`
(`VERIFIED-SRC`). Where stock takes those numbers from was not traced.
