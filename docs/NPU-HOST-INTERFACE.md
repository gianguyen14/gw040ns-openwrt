# EN7523 NPU: interface between host and firmware

**Draft, not checked by a second person.** Not to be given to an implementer before that
(`OPENNPU-PLAN.md` section 3). Written by people who have read the vendor firmware. It
says what a host and an MT7916 need from a firmware, not how the vendor's does it. Where the
vendor's behaviour is a choice and not a need, it is left out or marked *free*.

Nothing here has run on hardware. `?` marks what is not known.

## 1. Hardware

Four RV32 cores (32-bit, M and C extensions). Host window `0x1e900000`, size `0x313000`;
the cores see the same physical addresses.

| offset | register |
|---|---|
| `0x000000` | data memory, the host loads at most 64 KiB |
| `0x308000` | start trigger: 1 for core 0, 2 for the others |
| `0x308004` | core enable: 1 for core 0; for core n > 0 add bits n and n + 8 |
| `0x308020 + 4n` | start address of core n, physical |
| `0x30c000` | message pending, bit n for core n, write 1 to clear |
| `0x30c030 + 16n` | message buffer address |
| `0x30c034 + 16n` | message length |
| `0x30c038 + 16n` | sequence number; a write tells core n that there is a message |
| `0x30c03c + 16n` | control and status, section 3 |
| `0x30c140 + 4m` | 32 scratch words |
| `0x30d030` | host ring interrupt status, bit 16 + r, write 1 to clear |
| `0x30d034 + 4r` | host ring interrupt enable, bit 16 + r |
| `0x30d180 + 16r` | host ring r: base, count, NPU index, host index (4 words) |

Interrupts to the host: SPI 118 for ring 0, SPI 119 for ring 1. Memory: code region at
`0x84000000`, packet region at `0x85000000` (sizes from the device tree). A second window,
`0x1e800000`, 384 KiB, is SRAM and holds the RX descriptors.

Whether clearing the enable bits ends all bus accesses of a core: `?`. A firmware of our own should
offer a stop command that is answered only when its DMA is idle.

## 2. Start

1. The host copies the code to the code region, data to SRAM offset 0.
2. It writes scratch words: 10 = code region + 2 MiB, 11 = L2 cache setting (SCU `+0x280`),
   12 = SCU `+0x284` bit 9, set on an FPGA board only, 31 = 0. SCU is the block at `0x1fb00000`.
   The firmware takes its delays and timers from word 12: a wrong 1 makes it count for 50 MHz.
3. For each core, 0 first: start address, enable bits, trigger, 100 ms pause.
4. OpenNPU sets scratch word 31 to `0xcccccccc` when it is ready for messages. The vendor's firmware
   never writes that word, and the vendor's driver waits for nothing but the pauses of step 3. So the
   host must not take a missing marker for a failure: the answer to the first message decides.
5. Core 0 of the vendor's firmware then waits until the base of host ring 1 is set, reads the bases of both
   rings once and prints a line. It must not get a message in that moment: the handler prints, too, and the
   lock of the printer is not recursive. So: first messages, then ring 0, then ring 1 with its base last,
   then a pause.

## 3. Messages

One buffer of 224 bytes, core 0, mailbox 0. The host writes address, length, control, and last
the sequence number plus one.

Control word: bit 0 = the host waits; bit 1 = done, set by the firmware; bits 4:2 = result,
1 = handled; bit 5 = no handler to be called; bits 14:11 = mailbox. The vendor polls bit 1 for 50 ms;
our driver waits up to 1 s.

An unknown command must not end with result 1.

| word | content |
|---|---|
| 0 | byte 0: bits 3:0 interface, bits 7:4 operation: 1 = set, 3 = get |
| 1 | command |
| 2.. | argument, or the answer to a get |

Interface 0 is band 0 (2.4 GHz), 1 is band 1 (5 GHz).

| op | id | argument / answer |
|---|---|---|
| set | 0 | bus address of the RX ring register of this band, in the BAR of its PCIe function |
| set | 1 | number of RX descriptors, at most 1536 |
| set | 3 | 1 = every frame to the host. Interface 0 for band 0, 8 for band 1 |
| set | 4 | block ack window: TID 2:0, station 10:3, size 19:11 (0 = end), start sequence 31:20 |
| set | 5 | radio type, 2 = MT7916 |
| set | 6 | station number: added or removed, forget its state |
| set | 8 | 2 MiB of zeroed memory for reordering, *free* |
| set | 9 | 22 MiB of memory for packet buffers |
| set | 12 | PCIe layout: 0 / 1 = one link on port 0 / 1, 2 = first function on port 0 and second on port 1, 3 = the other way round |
| set | 14 | BAR: TID 2:0, station 10:3, start sequence 22:11 |
| get | 4 | bus address of the RX descriptor ring the firmware has prepared |

Order: 9, 5, 8, 12, 3, then for each band 0, 1, get 4.

## 4. Data path

**In:** the firmware owns the MT7916 RX data ring of each band: descriptors, buffers, CPU index.
The host writes base (from get 4) and count to the chip and does not touch the ring again.
Descriptor and frame formats are those of the MT7916, see `mt76` in the Linux kernel (GPL).

**Out:** two rings, one per band (ring 0 for band 0: `?`), in host memory, 512 descriptors of 16 bytes, little endian:

| word | bits | content |
|---|---|---|
| 0 | 0 | done: set by the firmware, cleared by the host |
| 0 | 13:1 | length in this buffer |
| 0 | 26:14 | length of the frame |
| 0 | 27 | last part |
| 1 | 24:0 | information of the frame engine, 0 if the frame never went there |
| 1 | 27:25 | part number, from 1 |
| 1 | 31:28 | number of parts |
| 2 | | buffer address, 3500 bytes |
| 3 | | host cookie, not to be changed |

The buffer starts with the RX descriptor of the MT7916, as it would in a ring of the host (`?`, from
the way the host uses it). The host index starts at 0 and is the next
descriptor the host will look at, so it equals the NPU index when the ring is empty.

**Has to do:** frames of a station and TID leave in sequence order inside the block ack window; a
BAR or a full window moves it; a gap must not hold frames for ever (timeout: *free*); no
frame is lost without a count when the host ring is full.

## 5. Shared hardware

The vendor's firmware uses TX ring 6 and TX interrupt queue 1 of the LAN QDMA and channel 0
of the GDMA. A firmware that only fills the host rings needs none of the QDMA, and then the host
can keep the ring. Which of them it takes has to be told to the host: `?`, no command for that exists.

## 6. Sources

Own analysis for interoperability of one unit owned by the author of the port; the GPL driver
`airoha_all`; `mt76`. Open points: the `?` above, the RX behaviour under chip reset, the cache
and memory attributes the cores need.
