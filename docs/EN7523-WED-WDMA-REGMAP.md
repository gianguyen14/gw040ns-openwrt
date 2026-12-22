# EN7523 WED / WDMA register list from the stock `mt_whnat.ko`

Evidence: `VERIFIED-STOCK-RE` for every (offset, name) pair below. The stock
module prints these registers from `dump_wed_value()` / `dump_wdma_value()`
(`ctx[4] + offset`, name string in r1); `scripts/re/whnat-regmap.py` pairs each
call with its name and offset exactly (relocation symbol, same basic block).
The right-hand column is the Linux `mtk_wed_regs.h` name at the same offset; a
name that is also equal after dropping the prefix is a strong hint of the same
register, an offset-only match proves nothing.

**What this is not:** a bitfield map. The dumpers print whole words, so no field
boundaries come out of them. Field layouts must come from `wed_init`,
`wed_eint_handle`, the `/proc` writers and `mt_whnat.ko` set-bit code, which
are not decoded yet (`UNVERIFIED`). Whether the EN7523 WED is a v0/v1 core
that mt76 + `mtk_wed` could drive is also `UNVERIFIED`.

Counts (`VERIFIED-STOCK-RE`): WED 72 registers, 23 at an offset Linux defines,
11 with the same name; WDMA 20 registers, 5 at a defined offset, 3 with the
same name (`GLO_CFG` 0x204, `INT_GRP1` 0x250, `INT_GRP2` 0x254). The stock WED
dump names use a different scheme (`WED_EX_INT_STA`, `WED_ST`, `WED_WPDMA_ST`)
for offsets where Linux has the same register under another name, so the
overlap is real but partial: the register file looks like an older/sibling
revision of the MediaTek WED, not a copy of the Filogic one.

Regenerate:

```sh
python3 -I scripts/re/whnat-regmap.py mt_whnat.ko whnat.dis mtk_wed_regs.h
```
(`whnat.dis` = `objdump -dr` of the module, both from your own firmware.)

## WED: 72 stock dumped registers, 23 at an offset Linux defines

| offset | stock name (mt_whnat.ko) | Linux mtk_wed_regs.h name at that offset |
|---|---|---|
| `0x000` | `WED_REV` | `RING_OFS_BASE`, `PCIE_INT_MASK` |
| `0x00c` | `WED_CTRL` | `CTRL`, `RING_OFS_DMA_IDX` |
| `0x010` | `WED_AXI_CTRL` | - |
| `0x01c` | `WED_CTRL2` | - |
| `0x020` | `WED_EX_INT_STA` | `EXT_INT_STATUS` |
| `0x028` | `WED_EX_INT_MSK` | `EXT_INT_MASK` |
| `0x050` | `WED_IRQ_MON` | - |
| `0x060` | `WED_ST` | `STATUS` |
| `0x064` | `WED_WPDMA_ST` | - |
| `0x068` | `WED_WDMA_ST` | `WPDMA_STATUS` |
| `0x06c` | `WED_BM_ST` | - |
| `0x080` | `WED_TX_BM_CTRL` | `TX_BM_CTRL` |
| `0x084` | `WED_TX_BM_BASE` | `TX_BM_BASE` |
| `0x088` | `WED_TX_BM_TKID` | `TX_BM_INIT_PTR` |
| `0x090` | `WED_TX_BM_STS` | - |
| `0x09c` | `WED_TX_BM_INTF` | `TX_BM_INTF` |
| `0x0a0` | `WED_TX_BM_DYN_TH` | `TX_BM_DYN_THR` |
| `0x0a8` | `WED_TX_BM_RECYC` | - |
| `0x0b0` | `WED_TX_BM_VB_FREE_0_31` | - |
| `0x0b4` | `WED_TX_BM_VB_FREE_32_63` | - |
| `0x0b8` | `WED_TX_BM_VB_USED_0_31` | - |
| `0x0bc` | `WED_TX_BM_VB_USED_32_63` | - |
| `0x100` | `WED_TXD_DW0` | - |
| `0x104` | `WED_TXD_DW1` | - |
| `0x108` | `WED_TXD_DW2` | - |
| `0x10c` | `WED_TXD_DW3` | - |
| `0x110` | `WED_TXD_DW4` | - |
| `0x114` | `WED_TXD_DW5` | - |
| `0x118` | `WED_TXD_DW6` | - |
| `0x11c` | `WED_TXD_DW7` | - |
| `0x120` | `WED_TXP_DW0` | `TXP_DW0` |
| `0x124` | `WED_TXP_DW1` | `TXP_DW1` |
| `0x1c0` | `WED_TX_FREE_TO_TX_BM_TKID_MIB` | - |
| `0x1c4` | `WED_TX_BM_TO_WDMA_RX_DRV_TKID_MIB` | - |
| `0x200` | `WED_INT_STA` | `INT_STATUS` |
| `0x204` | `WED_INT_MSK` | `INT_MASK` |
| `0x208` | `WED_GLO_CFG` | `GLO_CFG` |
| `0x2a0` | `WED_TX0_MIB` | - |
| `0x2a4` | `WED_TX1_MIB` | - |
| `0x2d0` | `WED_TX_COHERENT_MIB` | - |
| `0x2e4` | `WED_RX1_MIB` | - |
| `0x300` | `WED_TX0_BASE` | - |
| `0x304` | `WED_TX0_CNT` | - |
| `0x308` | `WED_TX0_CIDX` | - |
| `0x30c` | `WED_TX0_DIDX` | - |
| `0x310` | `WED_TX1_BASE` | - |
| `0x314` | `WED_TX1_CNT` | - |
| `0x318` | `WED_TX1_CIDX` | - |
| `0x31c` | `WED_TX1_DIDX` | - |
| `0x410` | `WED_RX1_BASE` | - |
| `0x500` | `WED_WPDMA_INT_STA_REC` | - |
| `0x520` | `WED_WPDMA_INT_CTRL` | `WPDMA_INT_CTRL` |
| `0x560` | `WED_PCIE_CFG_BASE` | `PCIE_CFG_BASE`, `PCIE_CFG_BASE` |
| `0x570` | `WED_PCIE_INTS_TRIG` | `PCIE_INT_TRIGGER` |
| `0x580` | `WED_WPDMA_CFG_BASE` | `WPDMA_CFG_BASE` |
| `0x5a0` | `WED_WPDMA_TX0_MIB` | - |
| `0x5d0` | `WED_WPDMA_TX0_COHERENT_MIB` | - |
| `0x5f0` | `WED_WPDMA_RX1_COHERENT_MIB` | - |
| `0x600` | `WED_WPDMA_TX0_BASE` | - |
| `0x610` | `WED_WPDMA_TX1_BASE` | - |
| `0x710` | `WED_WPDMA_RX1_BASE` | - |
| `0x900` | `WED_WDMA_RX0_BASE` | - |
| `0x910` | `WED_WDMA_RX1_BASE` | - |
| `0x940` | `WED_WDMA_RX0_THRES_CFG` | - |
| `0xa00` | `WED_WDMA_INFO` | - |
| `0xa10` | `WED_WDMA_LOAD_DRV_IDX` | - |
| `0xa20` | `WED_WDMA_INT_STA_REC` | - |
| `0xaa0` | `WED_WDMA_CFG_BASE` | `WDMA_CFG_BASE` |
| `0xae0` | `WED_WDMA_RX0_MIB` | - |
| `0xaf0` | `WED_WDMA_RX0_PROCESSED_MIB` | - |
| `0xbc0` | `WED_DBG_CTRL` | `RTQM_ENQ_I2N_DMAD_CNT` |
| `0xbd0` | `WED_DBG_PRB0` | `RTQM_ENQ_ERR_CNT` |

## WDMA: 20 stock dumped registers, 5 at an offset Linux defines

| offset | stock name (mt_whnat.ko) | Linux mtk_wed_regs.h name at that offset |
|---|---|---|
| `0x100` | `WDMA_RX_BASE_PTR_0` | - |
| `0x104` | `WDMA_RX_MAX_CNT_0` | - |
| `0x108` | `WDMA_RX_CRX_IDX_0` | - |
| `0x10c` | `WDMA_RX_DRX_IDX_0` | - |
| `0x110` | `WDMA_RX_BASE_PTR_1` | - |
| `0x114` | `WDMA_RX_MAX_CNT_1` | - |
| `0x118` | `WDMA_RX_CRX_IDX_1` | - |
| `0x200` | `WDMA_INFO` | - |
| `0x204` | `WDMA_GLO_CFG` | `GLO_CFG` |
| `0x20c` | `WDMA_DELAY_INT_CFG` | - |
| `0x210` | `WDMA_FREEQ_THRES` | - |
| `0x220` | `WDMA_INT_STA` | `INT_STATUS` |
| `0x228` | `WDMA_INT_MSK` | `INT_MASK` |
| `0x240` | `WDMA_INT_STS_GRP0` | - |
| `0x244` | `WDMA_INT_STS_GRP1` | - |
| `0x248` | `WDMA_INT_STS_GRP2` | - |
| `0x250` | `WDMA_INT_GRP1` | `INT_GRP1` |
| `0x254` | `WDMA_INT_GRP2` | `INT_GRP2` |
| `0x280` | `WDMA_SCH_Q01_CFG` | - |
| `0x284` | `WDMA_SCH_Q23_CFG` | - |


## Bits confirmed from the stock reset path

`VERIFIED-STOCK-RE` for the stock accesses, `VERIFIED-SRC` for the Linux
names. `scripts/re/whnat-seq.py whnat.dis whnat_hal_hw_reset` lists the MMIO
accesses of the stock reset function in program order (context field, offset,
immediates). The context holds two bases: field `+0x8c` is the WDMA block and
`+0xbc` is the WED block (the offsets that follow only make sense that way).
Every constant below is the Linux `mtk_wed_regs.h` bit at the same offset:

| stock access | value / bit | Linux name |
|---|---|---|
| WDMA `+0x204` | clear bit 2, poll | `MTK_WDMA_GLO_CFG` (RX DMA enable) |
| WDMA `+0x208` | `0x30000`, then `0` | `MTK_WDMA_RESET_IDX` `_RX` (bits 17:16) |
| WDMA `+0x108`, `+0x118` | `0` | `MTK_WDMA_RING_RX(n)` CPU index (n = 0, 1) |
| WED `+0x008` | `BIT(31)` | `MTK_WED_RESET_WED` |
| WED `+0x008` | `0x1000` | `MTK_WED_RESET_WED_TX_DMA` |
| WED `+0x008` | `0x80000`, `0x20000`, `0x10`, `0x1` | `WDMA_INT_AGENT`, `WDMA_RX_DRV`, `TX_FREE_AGENT`, `TX_BM` |
| WED `+0x208` | clear bit 0, poll | `MTK_WED_GLO_CFG` (TX DMA enable) |
| WED `+0xa04` | clear bit 2, set `BIT(13)` | `MTK_WED_WDMA_GLO_CFG_RX_DRV_EN`, `..._RX_DIS_FSM_AUTO_IDLE` |
| WED `+0x00c` | clear `0x400`, `0x100` | `MTK_WED_CTRL_WED_TX_FREE_AGENT_EN`, `..._TX_BM_EN` |

So, for the registers the reset path touches, the EN7523 WED/WDMA are the same
register layout and the same reset order as the mainline `mtk_wed` v1 code
(`INFERRED` as to the whole IP, `VERIFIED-STOCK-RE` for these accesses). That
is the strongest argument yet that the mainline `mtk_wed` reset and ring code
can be reused for EN7523 with an Airoha-specific front end; whether the rest
(token/buffer manager, the NPU interplay of
`docs/NPU-PROTOCOL-SPEC.md`) matches is not shown.

## Addresses, interrupts and set-up values (exp8)

From the stock device tree (`VERIFIED-STOCK-RE`):

| Block | Register window | SPI |
|---|---|---|
| WED0 (PCIe port 0) | `0x1fa02000` + `0xb00` | 67 |
| WED1 (PCIe port 1) | `0x1fa03000` + `0xb00` | 68 |
| WDMA0 | `0x1fa06000` + `0x400` | 69, 70, 71 |
| WDMA1 | `0x1fa06400` + `0x400` | 72, 73, 74 |

`whnat_hif_init` uses PCIe register bases `0x1fa91000` / `0x1fa92000`. No clock
or reset property is in the WED nodes.

`scripts/re/emu-whnat.py` runs the vendor set-up functions in Unicorn and
compares every write with the constants of our driver: **21 of 21 equal**.

| Register | Value | Meaning |
|---|---|---|
| WED `+0xa04` | sets `0x00210020` | burst size 2, `WCOMPLETE_SEL`, `AXI_W_AFTER_AW` |
| WDMA `+0x204` | sets `0x1c000000` | RX info words 1..3 reserved |
| WED `+0xaa0` | `0x1fa00000` | bus base for WDMA |
| WED `+0xaa4` | `0x62046220` / `0x66046620` | WDMA0 / WDMA1 register offsets |
| WED `+0xaa8` | `0x61006000` / `0x65006400` | WDMA0 / WDMA1 ring offsets |
| WED `+0x504` | `0x32` | WPDMA interrupt trigger, RX and TX done |
| WED `+0x520` | sets `0x200000` | `SUBRT_ADV` |
| WED `+0x570` | `0x10000` | PCIe interrupt trigger |
| WED `+0xa28`, WDMA `+0x228`, `+0x254` | `0x30000` | RX done of both WDMA rings |
| WED `+0x028` | `0x006f0013` | external interrupt mask |

Buffer manager (read from `whnat_hal_wpdma_ring_init`): `TX_BM_CTRL` = pause,
buffers / 128 in 6:0, ring size / 256 in 22:16; `TX_BM_DYN_THR` = `0x007f0001`;
then reset bit 0 until it reads 0, enable `CTRL` `0x500`, clear pause. That is
the mainline v1 sequence.

**There is an open driver.** The `airoha_all` tree has `airoha_wed.c` (WED v1,
based on `mtk_wed.c`). It uses the same values except the external interrupt
mask (`0x2c008003`) and `+0xa04` (also bits 23 and 24): ours keeps the EN7523
vendor values. The register windows are the same as in the table above.

The notes at the top of this file that call the bitfields and the block's
suitability `UNVERIFIED` date from before this section. Still unverified: all
behaviour on silicon.
