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

## Firmware and host interface (exp5c static pass)

Method: `npu.ko` disassembly (objdump), `scripts/re/npu-fw-scan.py` (capstone
RV32IMC linear sweep of the user's own `npu_rv32.bin`, 60,552 B; noisy by
construction) and the kernel image for the helpers `npu.ko` imports
(`scripts/re/kernel-sym.py`). No firmware or module is shipped. Labels:
`VERIFIED-STOCK-RE` for what the code does, `INFERRED` for roles.

**Host side (`npu.ko`, GPL).** Thin loader: `init_module` -> `npuLoadRamTest`
(RAM self-test of the reserved region) -> `fileCopyToSram` for
`/userfs/npu_rv32.bin` and `/userfs/npu_data.bin` (refuses a file larger than
the window) -> `boot_all_npu_cores()` = `boot_npu_core(0..3)` (four cores).
Everything past that is imported from the kernel image: `boot_npu_core`,
`copy_file_to_ram`, `set_npu_needed_info`, `host_notify_npuMbox`,
`get_gdmpSram_dev`, `get_npu_dbg_csr`, `npu_init_code_phy_addr`,
`npu_wifi_offload_get_pkt_buf_addr`. The only API string is
`WIFI_MAIL_API_SET_WAIT_PKT_BUF_ADDR`: the host hands the NPU the Wi-Fi packet
buffer address through a mailbox, i.e. the NPU is a **Wi-Fi offload engine**,
and `get_gdmpSram_dev` suggests it also sits behind a GDM-side SRAM.
`host_dump_npu_csr` prints per core: cycle and instruction counters, `MTVAL`,
`MCAUSE`, `MEPC`, `MSTATUS`, `MICAUSE` (standard RISC-V machine CSRs plus an
Andes-style `MICAUSE`).

**What the firmware touches (address constants built with lui/addi, aligned
only; 19,730 instructions decoded):**

| Range | Hits | Reading |
|---|---|---|
| `0x1e900000`..`0x1e900f..` (CSR/mailbox window, 318 aligned constants) | most | per-core CSR/mailbox/IPC; busiest words `0x...e88/e8c` (23 each), `0x...eb4/eb8`, `0x...c40` (20), `0x...f80` (16), `0x...000` (24) |
| `0x1e806020`, `0x1e80c020`, `0x1e84c000` | few | local SRAM windows |
| `0x84000000`..`0x8400f0xx` | many | the 1 MiB reserved DRAM: shared state/rings at `0x8400e000`/`0x8400e340`/`0x8400f000`; first 60 KiB looks like code/data staging |
| `0x1fa90030`..`0x1fa9003c`, `0x1fa201bc` | 14 | SoC peripheral (PCIe 0x1fa90000 block is in the DTS; role `INFERRED`: doorbell/interrupt towards the Wi-Fi side) |
| `0x1fb50190`, `0x1fb51000`, `0x1fb54020..0x1fb541c8` | 12 | FE/QDMA-side registers (`0x1fb541c0` x6 is the most used) |
| **`0x1fb50e00`..`0x1fb50fff` (PPE block)** | **0** | **the firmware never addresses the PPE registers** |

So the static evidence agrees with the earlier note: stock's NPU is a Wi-Fi
data-path accelerator (PCIe/mailbox/DRAM rings/FE-QDMA), not part of PPE
flow offload, and HW NAT on the GW040 does not depend on it.

**Port feasibility (no change in the verdict).** A mainline-style NPU path
would need: the four-core loader sequence above (we have the register window
and the reserved region from the DTS); the kernel-side `boot_npu_core` /
mailbox protocol (not in any module: it is in the kernel image and would need
RE of that image); the firmware itself (proprietary, cannot be shipped, so
users would have to extract it from their own device); and an mt76 hook that
hands packet-buffer addresses over, which has no upstream counterpart on
EN7523 (upstream's AN7581 NPU interface differs). Nothing here is a blocker
for HW NAT; the NPU stays out of scope.

Not done: per-register field decoding of the CSR window (needs the kernel-side
`boot_npu_core` and `set_npu_needed_info` bodies and a dynamic trace), the
WED/WDMA per-register field map, and any run on hardware.

### Kernel-side boot and mailbox (decoded from the stock kernel image)

`scripts/re/kernel-sym.py kernel_fit.bin boot_npu_core 90` etc. The NPU control
block is `ctx` (a kernel global): `ctx+8` = mapped base of the 0x1e900000
window, `ctx+0xc` = physical address of the boot code in the reserved DRAM.
`VERIFIED-STOCK-RE` for the stores; names are ours.

| Register (`0x1e900000` + ) | Written by `boot_npu_core(core)` |
|---|---|
| `0x308020 + 4*core` | boot address (`ctx+0xc`), then a 0x666_65b0-loop delay call |
| `0x308004` | core 0: `1`. Cores 1..3: read, `\| (0x101 << core)`, write back (bit `core` and bit `core+8`) |
| `0x308000` | core 0: `1`; cores 1..3: `2`; then 100 x delay (`0x666_65b0`) |

`set_npu_needed_info()` writes `0x30c000+0x168 = ctx+0xc + 0x200000` (DRAM
base + 2 MiB, i.e. outside the 1 MiB `no-map` reservation seen in the DTS:
`INFERRED` that it is a pointer into the packet-buffer area), and two values
returned by kernel helpers to `+0x16c` and `+0x170`.

`host_notify_npuMbox(msg)` (the mailbox the Wi-Fi driver uses): `msg[0]` =
core (<= 3), `msg[1]` = mailbox index (<= 7), `msg[3]` = buffer address,
`msg[4]` (16-bit) = length, `msg[5]` bit 0 selects a different path (not
traced), `msg[7]` = cookie kept in a per-core x per-mailbox table. It stores
the address to `0x30c000 + 16*core + 0x30` and the length to `+0x34`, then
builds a control word (mailbox index in bits 14:11, `0x20` when flag bits 2:1
are set) for `+0x3c`. Rest of the function (completion wait, 300-iteration
retry counter `0x12c`) not decoded. This is enough to model the doorbell for a
twin stub; it is **not** enough to drive the NPU, which also needs the
firmware's own init handshake (traced by neither the module nor the kernel).

## Other EcoNet/Airoha sources worth comparing (not yet read)

A web search (standard mode) found no vendor GPL drop for the PPE. Leads, all
`UNVERIFIED` until read: the OpenWrt EcoNet target pulls ethernet driver code
from a third-party repository (`cjdelisle/econet_eth`, MIPS EN751221/EN7528);
a forum thread on EcoNet hardware NAT says the PPE appears derived from
MediaTek's `ra_hwnat_7510`, and that no vendor PPE source is available. If that
lineage holds, the FOE layout and `PPE_GLO_CFG` bits can be cross-checked
against the mainline MediaTek `mtk_ppe` driver, which is what our 64-byte
entry and field offsets already follow. Sources: [OpenWrt forum: EcoNet
Hardware NAT+QoS](https://forum.openwrt.org/t/econet-hardware-nat-qos/244162),
[OpenWrt forum: EN751221 support thread](https://forum.openwrt.org/t/openwrt-support-for-zyxel-pmg5617ga-and-econet-socs-first-gpon-support/144231?page=21).
