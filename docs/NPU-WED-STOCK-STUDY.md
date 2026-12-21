# NPU / WED / WDMA on EN7523: stock study (research only)

Labels as elsewhere; nothing here is `VERIFIED-HW`. Nothing is integrated.

## NPU
Already established in `en7523-hw-acceleration.md` §2: stock `npu.ko` boots a
Wi-Fi-only RV32 firmware (no PPE/FOE function). HW NAT does not need it.
A Wi-Fi offload port would need the stock firmware blob (proprietary, not
redistributable) plus the upstream `airoha_npu` mailbox protocol, whose
function set targets EN7581. No port path without that blob.

## WED / WDMA
`mt_whnat.ko` (GPL) is a MediaTek WED v1-style driver. Method:
`scripts/re/whnat-reg-table.py` extracts the register offsets its dump
routines print and compares offsets (not names; the name pairing is heuristic
and was seen to shift) with Linux `mtk_wed_regs.h`, expanding one-argument
macros for n=0..3.

Result: 90 offsets dumped by the stock WED dumper, 44 defined at the same
offset in `mtk_wed_regs.h`. By range: 0x000-0x1ff 3/14, 0x200-0x3ff 3/10,
0x400-0x5ff 13/19, 0x600-0x7ff 3/12, 0x800-0xbff 22/35. The overlap is
partial, so the block layout is related to but not the same as upstream's;
the macro expansion is limited, so the real overlap may be higher.
`INFERRED`: a port needs a per-register map for EN7523, not a rename.

Blockers already listed (`en7523-hw-acceleration.md` §4) stand: PSE port used
by WDMA on EN7523, mt76 `mt7915e` WED attach on 32-bit ARM, and the flowtable
path (`airoha_ppe_get_wdma_info()`) that only resolves `mtk_wdma`. Not
implemented in v1.3.x.

## Not done in this pass
Per-register field maps, interrupt/IRQ routing for the 6 WDMA IRQs, and
anything on silicon.
