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
| `0x30c000` | `0x1ec0c000` | pending word: the core writes `1 << core` when it takes a message (`INFERRED`: write 1 to clear) |
| `0x30c030 + 16*core` | `0x1ec0c030+` | mailbox buffer address |
| `0x30c034 + 16*core` | `0x1ec0c034+` | mailbox length |
| `0x30c038 + 16*core` | `0x1ec0c038+` | sequence, incremented by the host: notifies the core |
| `0x30c03c + 16*core` | `0x1ec0c03c+` | mailbox control word |
| `0x30c140` | `0x1ec0c140` | boot scratch: core 0 checks it for `0xffffffff` before it clears bss |
| `0x30c168..0x30c170` | | `set_npu_needed_info`: packet-buffer base (`code_phys + 0x200000`) and two values |

The packet buffer that `npu.ko` hands over with command 9 is 22 MiB (`0x1600000`),
taken from low memory by the stock kernel at boot.

The firmware runs on a MediaTek `MD32RV` RV32IMC core (custom CSRs `0x7c0..`, `0x9c0..`
overlap Andes CSR numbering; corrected in [DP7.3-NPU-ISA.md](dp7/DP7.3-NPU-ISA.md);
capstone mis-decodes vendor opcodes as `.byte`). Entry: the first `0x20` bytes are NOP vectors, init at `0x20`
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

Callers: `mt7916_ap.ko` to core 0, mailbox 0 (section 2.3); `hw_nat.ko` to
core 3, mailbox 1 with the 56-byte VXLAN outer header
(`TCSUPPORT_NPU_TUNNEL_OFFLOAD`).

### 2.1 Host transaction (decoded from the stock kernel)

`host_notify_npuMbox()` rejects core > 3 or mailbox > 7 (returns 0). Registers
are per core, `0x30c030 + 16 * core`:

| reg | written with |
|---|---|
| `+0x0` BUF | payload DMA address |
| `+0x4` LEN | payload length |
| `+0xc` CTRL | control word, see below |
| `+0x8` SEQ | read, incremented, written back **last**: this is what notifies the core |

Control word as the host builds it: bit 0 = message flags bit 0 (caller waits
with its own timeout), bit 5 = message flags bits 1 or 2, bits 14:11 = mailbox
index.

The host then polls CTRL bit 1 (done), first at once, then every 50 us, for
`msg[+24]` rounds when flags bit 0 is set (300 when that is 0), else 300
rounds: 15 ms by default, 50 ms with the `1000` every caller passes. The return
value is CTRL bits 4:2.

| CTRL bits | meaning |
|---|---|
| 0 | host waits (set by host); firmware then completes after the handler |
| 1 | done (set by firmware) |
| 4:2 | status returned to the caller: 1 = handled, 0 = timeout, bad core/mailbox or no buffer |
| 5 | set by the host for flags bits 1/2; firmware does not call the handler |
| 14:11 | mailbox index |

There is no other error code: a timeout only prints a line and returns 0. The
transaction runs under one spinlock per core, so a caller can spin for up to
50 ms.

### 2.2 Host receive rings (`hostadpt.ko`)

NPU to host packets use two rings, one per band (the module keeps one counter
set for 5G and one for 2.4G; which ring is which is not decoded). Register block: host offset `0x30d000`.

| offset | meaning |
|---|---|
| `0x030` | interrupt status, write 1 to clear: bit 16 ring 0, bit 17 ring 1 |
| `0x034` | ring 0 interrupt enable, bit 16 |
| `0x038` | ring 1 interrupt enable, bit 17 |
| `0x180`, `0x190` | ring base (DMA) |
| `0x184`, `0x194` | descriptor count, 512 |
| `0x188`, `0x198` | set to 0 at init, not used again (`INFERRED`: NPU index) |
| `0x18c`, `0x19c` | host index, written after every descriptor that is given back, inside the receive loop and after a barrier (`VERIFIED-STOCK-RE`) |

NPU interrupts 0 and 1 (`SPI 118`, `119`) are ring 0 and 1.

Descriptor, 16 bytes, little endian:

| word | bits | meaning |
|---|---|---|
| 0 | 0 | done; host clears it to give the descriptor back |
| 0 | 13:1 | length in this buffer |
| 0 | 26:14 | length of the whole packet |
| 0 | 27 | last fragment of a packet |
| 1 | 24:0 | receive info handed to `hw_nat`: FOE index, CPU reason, source port (the host overwrites 24:20 with 1) |
| 1 | 27:25 | fragment number, from 1 |
| 1 | 31:28 | number of fragments |
| 2 | 31:0 | buffer DMA address, 3500 bytes mapped |
| 3 | 31:0 | host cookie (skb pointer) |

If both lengths match, the buffer is the packet: the host puts a fresh buffer
in the descriptor and passes the old one up. Otherwise it copies the fragments
into one skb. Ownership is the done bit only; there is no wrap bit.

### 2.3 Wi-Fi commands (`mt7916_ap.ko`)

The messages below were printed by running the driver's own functions in an
emulator with every kernel call stubbed (`scripts/re/emu-npu-cmds.py`), and by
reading the call sites that need a populated station table. The payload is
always 224 bytes, core 0, mailbox 0, wait flag set:

| off | field |
|---|---|
| +0 | bits 3:0 interface (band), bits 7:4 operation: 1 = set, 3 = get |
| +4 | command number |
| +8 | arguments; a get returns its value here, in place |

This is the `struct wlan_mbox_data` of the GPL driver (`op = ifindex |
type << 4`, `func_id`, data), and `NPU_OP_SET`/`NPU_OP_GET` have the same
values. Order at interface start:

| step | op | id | interface | argument |
|---|---|---|---|---|
| 1 | set | 5 `DRIVER_MODEL` | band | 2 |
| 2 | get | 3 `DBG_COUNTER` | 0, 1, 2 | address of the counters |
| 3 | get | 5 `WCID_DBG_COUNTER` | 0, 1 | address of the counters |
| 4 | set | 8 block ack node address | 0 | 2 MiB coherent buffer |
| 5 | set | 12 PCIe port type | 0 | 0 to 3, see below |
| 6 | set | 0 `PCIE_ADDR` | 0, 1 | PCIe BAR address + register offset of the band's RX ring base |
| 7 | set | 1 `DESC` | band | number of descriptors in the ring |
| 8 | get | 4 `RXDESC_BASE` | band | returns the address of the descriptor ring |

Before all of these, `npu.ko` sends set 9 (packet buffer address, 22 MiB) when it
has booted the cores. Set 3 (every frame to the CPU) is sent only from a debug
command of the Wi-Fi driver.

PCIe port type, from the host's table and the window registers the firmware
writes (`0x1fa90030/34` for port 0, `0x1fa90038/3c` for port 1):

| value | MT7916 as seen on the two root ports |
|---|---|
| 0 | one link, port 0 |
| 1 | one link, port 1 |
| 2 | first function (`7906`) on port 0, second (`790a`) on port 1 |
| 3 | first function on port 1, second on port 0: **the GW040-NS** |

Interface 0 is band 0 and its RX ring register is reached through the BAR of the
first function (`+0xd4540`); interface 1 is band 1 through the BAR of the second
function (`+0xd8550`). The descriptor rings are in SRAM: interface 0 at
`0x1e806020`, interface 1 at `0x1e800000`, 16 bytes per descriptor, at most 1536.

The host then writes the returned address, and the count, to the RX ring
registers of the MT7916. It allocates no buffers for that ring and never moves
its CPU index: the NPU owns the ring. Packets for the host come back through
the rings of section 2.2 and enter the same function as packets from a normal
MT7916 RX ring (`asic_rx_pkt_process`), so they start with the RX descriptor
of the MT7916 (`INFERRED` from the call; the descriptor content was not seen).

At run time:

| event | op | id | argument |
|---|---|---|---|
| station added, station removed | set | 6 `DEL_STA` | WCID |
| BA session start | set | 4 `BA_WIN_SIZE` | bits 2:0 TID, 10:3 WCID, 19:11 window size, 31:20 start sequence number |
| BA session stop | set | 4 `BA_WIN_SIZE` | TID and WCID as above, window 0 |
| BAR received | set | 14 | bits 2:0 TID, 10:3 WCID, 22:11 sequence number |
| test without BA | set | 10 `IS_TEST_NOBA` | 0 or 1 |
| error retry times | set | 13 | count |
| ethernet statistics | get | 2 `COUNTER` | interface 1 |

The WCID field is 8 bits wide; the MT7916 has more than 256 WCIDs, so a host
driver must keep stations with a higher number off the NPU path.

**The command numbers are not those of the GPL enum.** The firmware dispatches a
set with wait flag through a table of 15 handlers at `0x1e900024`. What each does was
read from the handler and from the strings it prints:

| id | firmware | `enum airoha_npu_wlan_set_cmd` |
|---|---|---|
| 0 | PCIe address | same |
| 1 | descriptor count | same |
| 2 | nothing | `INIT_DONE` |
| 3 | force to CPU, one flag per group of interfaces: 0 to 7, 8 to 15 | **differs** |
| 4 | block ack window | same |
| 5 | driver model | same |
| 6 | station removed | same |
| 7 | address per band, no caller found | - |
| 8 | block ack node address | **differs** (`PKT_BUF_ADDR` there) |
| 9 | packet buffer address | **differs** |
| 10 | test without block ack | same |
| 11 | PCIe link state, no caller found in the stock modules | **differs** |
| 12 | PCIe port type | **differs** (`IS_FORCE_TO_CPU` there) |
| 13 | error retry count | **differs** |
| 14 | BAR | **differs** |

An earlier version of this file said that 0 to 12 agree. That was wrong, it had been
taken over from the enum without a look at the handlers. The project for the GN630V
(section 7) found the same numbers on its own.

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

Together with section 2.1 the value 6 is "done, status 1". Still `UNDECODED`:
the callers of the handler registration function (`0x4054`). (No JAL, C.JAL,
AUIPC+JALR, LUI+ADDI or pointer in the 60,552-byte image refers to `0x4054` or
`0x3f5c`. The image has instructions with vendor encodings that a standard RV32
disassembler cannot follow: major opcode `0x67` with funct3 1 and 2 is "branch if
the register equals / does not equal a 5-bit constant", the other values of funct3
are more branches of that kind.) A twin must accept SEQ as the
trigger, keep these transitions, and let commands it does not implement time
out (status 0), not succeed.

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
- It drives QDMA itself (`qdma_init`): at boot it takes TX ring 6 of the LAN QDMA
  (base `0x1fb541c0`, 1024 descriptors), rewrites the descriptors and moves the CPU
  index; it uses TX interrupt queue 1. The host must leave both alone. It also uses
  channel 0 of the GDMA at `0x1fb30000` for copies.
- It handles PCIe link state (`pcie port%d link up`).
- `wifi_mail_{get,set}_{wait,nowait}_operation`, `wifi_mail_set_wait_PCIE_state`
  and the fields `funcType`, `funcId`, `interfaceid`: the wifi_mail layer is the
  firmware's command table (`not support unknow funcType`).
- Build string `Nov 10 2022`, Dinkumware C library.

## 5. Does the NPU touch the FOE table / PPE registers?

The firmware contains **no** reference to the PPE register block
(`0x1fb50e00..0x1fb50fff`) and no access to the FOE table through a known
address (scan: 318 CSR constants, FE/QDMA, SoC peripherals, shared DRAM only).
It hands a FOE index with every packet to the host (section 2.2), and `hw_nat.ko` is its mailbox client
for tunnels. So metadata exchange is `VERIFIED-STOCK-RE`; direct FOE/DRAM
table access is **not shown** and **not excluded** (`UNVERIFIED`; an access
through a base held in shared DRAM would not show up in an immediate scan).

## 6. What a QEMU model can do now

Implement the register map of section 1, the per-core mailbox registers and
the control-word transitions of section 3 for a *synthetic* firmware stub you
write yourself (a handler that sets bit1), mark every run MODEL-TESTED, and
return a timeout for any command without a stub. Do not reproduce the vendor
firmware's behaviour beyond this.

## 7. Comparison with other projects

See `NPU-EXTERNAL-SOURCES.md`.
