# EN7523 NPU: host/firmware protocol as far as it is decoded

Everything here comes from the stock `npu.ko`, `hostadpt.ko`, `hw_nat.ko`,
`mt7916_ap.ko`, the stock kernel image and the firmware file `npu_rv32.bin`
(your own dump; nothing from them is redistributed). Label for every row:
`VERIFIED-STOCK-RE` unless marked `INFERRED` or `UNDECODED`. Nothing has run
on silicon. A model must not invent an ACK where this file says `UNDECODED`.

## 1. Address map (shared by host and firmware)

The host sees the NPU through `0x1e900000` (size `0x313000`, DT `npu@1e800000`
second window). The firmware uses the **same** addresses: host offset
`0x300000` is the firmware's `0x1ec00000`. Firmware variables sit at
`0x1e901000..0x1e902fff` (SRAM). Shared DRAM starts at `0x84000000` (1 MiB
reserved; log strings live around `0x8400e000`, shared state at `0x8400e340`
and `0x8400f000`).

| host offset | firmware address | meaning |
|---|---|---|
| `0x308000` | `0x1ec08000` | start trigger (core 0: 1, cores 1..3: 2) |
| `0x308004` | `0x1ec08004` | core mask (core 0: 1; core n>0: `\|= 0x101 << n`) |
| `0x308020 + 4*core` | `0x1ec08020+` | boot vector (code physical address) |
| `0x30c000` | `0x1ec0c000` | doorbell/pending word: firmware writes `1 << core` |
| `0x30c030 + 16*core` | `0x1ec0c030+` | mailbox buffer address |
| `0x30c034 + 16*core` | `0x1ec0c034+` | mailbox length |
| `0x30c03c + 16*core` | `0x1ec0c03c+` | mailbox control word |
| `0x30c140` | `0x1ec0c140` | boot scratch: core 0 checks it for `0xffffffff` before it clears bss |
| `0x30c168..0x30c170` | | `set_npu_needed_info`: packet-buffer base (`code_phys + 0x200000`) and two values |

The firmware is an Andes-style RV32IMC core (custom CSRs `0x7c0..`, `0x9c0..`
for memory attributes; capstone mis-decodes a few custom opcodes as
`.byte`). Entry: the first `0x20` bytes are NOP vectors, init at `0x20`
programs the memory-attribute CSRs for `0x1c000000`, `0x1e800000`,
`0x1e860000`, `0x20000000`, `0x30000000`, `0x80000000`; hart 0 then checks
`0x1ec0c140`, clears bss, sets `sp = 0x30004000` and calls `main`.
The image has eight entry symbols `core0_main .. core7_main`; the host
boots cores 0..3 only.

## 2. Mailbox message (host `host_notify_npuMbox(msg)`)

Layout built by every caller (`hw_nat.ko`, `mt7916_ap.ko`, `npu.ko`):

| off | field |
|---|---|
| +0 | core (0..3) |
| +4 | mailbox index (0..7) |
| +8 | payload virtual address |
| +12 | payload physical address |
| +16 | payload length (halfword) |
| +20 | flags byte (bit0 set by the Wi-Fi/VXLAN callers) |
| +24 | timeout (1000 in every caller) |
| +32 | byte, caller specific |
| +36 | command id (Wi-Fi callers) |
| +40 | argument |

Callers: `mt7916_ap.ko` to core 0, mailbox 0 with command ids 3
(force-to-CPU), 4 (BA record add/del), 6 (MAC table insert/delete), 10
(`forTestNoBaFlag`), 13 (error retry times), 14 (BAR); `hw_nat.ko` to core 3,
mailbox 1 with the 56-byte VXLAN outer header (`TCSUPPORT_NPU_TUNNEL_OFFLOAD`).

The host side writes buffer address, length and a control word (mailbox index
in bits 11..13, `0x20` when the caller asked for more than a simple notify)
into the per-core registers of section 1, then waits with a retry count of
`0x12c`. `UNDECODED`: the wait loop's exact poll register and error values.

## 3. Firmware mailbox service

Handler at firmware `0x3f5c` (`VERIFIED-STOCK-RE`; some instructions
mis-decode): reads the core number, writes `1 << core` to the doorbell word,
loads buffer/length/control of that core, and processes the control word:

- if bit0 is clear: control = `((control & ~0x1e) | 6) & 0xffe7` (bits 1 and 2
  set; bits 3, 4 and the upper half cleared) and, unless bit5 is set, the
  handler is looked up in a table at `0x1e9002e0 + 0x50*core + 0x30 +
  4*mailbox` (8 entries per core, 0x50-byte per-core records) and called
  indirectly with the buffer and length;
- a null handler logs a string at `0x8400e08d` (error text in shared DRAM);
- on completion, if bit0 of the original control was set, bit1 is set
  (`control |= 2`).

`UNDECODED`: the meaning of bits 3/4/5 and of the upper control half, the
callers of the handler registration function (`0x4054`), and the response
payload layout of each command. A twin must accept the doorbell, keep the
control-word transitions above, and answer commands it does not implement
with a timeout, not with success.

## 4. What the NPU does (firmware strings and structure)

- Wi-Fi RX offload: `npu_npu_init_rxd`, `npu_npu_init_rxd_5G`,
  `npu_set_pcie_base` ("5G pcieBase ... mem_base ... hw_rx_desc"), per-band
  `rx_ring_size`, `npu_ba_reorder`, `ba_node_init`,
  `ba_indicate_reordering_mpdus_le_seq`, `wcid` checks: it owns the MT7916 RX
  ring walk, MPDU/MSDU handling and Block-Ack reordering, which is why the
  host sends BA records, BAR and the station table (section 2).
- Packet metadata: `piNode[%d]->crsn`, `->foe`, `->pkt_len` are printed per
  packet. The NPU carries a CPU-reason and a FOE index with each packet
  (`INFERRED`: from the log format only).
- It drives QDMA itself (`qdma_init`) and handles PCIe link state
  (`pcie port%d link up`).
- `wifi_mail_{get,set}_{wait,nowait}_operation`, `wifi_mail_set_wait_PCIE_state`
  and the fields `funcType`, `funcId`, `interfaceid`: the wifi_mail layer is the
  firmware's command table (`not support unknow funcType`).
- Build string `Nov 10 2022`, Dinkumware C library.

## 5. Does the NPU touch the FOE table / PPE registers?

The firmware contains **no** reference to the PPE register block
(`0x1fb50e00..0x1fb50fff`) and no access to the FOE table through a known
address (scan: 318 CSR constants, FE/QDMA, SoC peripherals, shared DRAM only).
It does receive a FOE index per packet, and `hw_nat.ko` is its mailbox client
for tunnels. So metadata exchange is `VERIFIED-STOCK-RE`; direct FOE/DRAM
table access is **not shown** and **not excluded** (`UNVERIFIED`; an access
through a base held in shared DRAM would not show up in an immediate scan).

## 6. What a QEMU model can do now

Implement the register map of section 1, the per-core mailbox registers and
the control-word transitions of section 3 for a *synthetic* firmware stub you
write yourself (a handler that sets bit1), mark every run MODEL-TESTED, and
return a timeout for any command without a stub. Do not reproduce the vendor
firmware's behaviour beyond this.
