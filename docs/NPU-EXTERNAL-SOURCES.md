# EN7523 NPU: what other projects show

Four public sources were compared with our driver (`airoha_npu_en7523.c`), with the
GPL driver `airoha_all` and with the firmware of the owner's own GW040-NS (`V1.001`).
State of the sources: December 2026. Nothing below was run on a GW040-NS.

## 1. Three claims that are not the same

| claim | what proves it | what does not |
|---|---|---|
| **The NPU boots** | ready marker or a mailbox answer from every core | the module loads; a log line printed without a check |
| **The RX path works** | frames of a station arrive through the NPU ring, block ack and BAR included, and it survives a reset | a ring interrupt; a mailbox answer |
| **It is faster** | throughput and CPU load with the NPU on and off, same place, same client | a number without the "off" run; anything from QEMU |

| source | boots | RX path | performance |
|---|---|---|---|
| Kiwironic/openwrt-en7523 | **not shown**: the message "all NPU cores booted" is printed without any check | none: no ring, no mt76 part; its issue 1 says Wi-Fi runs on the CPU | none |
| `airoha_all` | the driver waits up to 40 s for the ready marker (source, no log) | in the source, for its own Wi-Fi driver | none |
| idiazraz/gn630v-alphawrt, stock firmware (commit `4344275`) | reported on a GN630V (same SoC class, MT7916) | reported | reported: routed 5 GHz 970 / 859 Mbit/s down / up, 860 / 260 before its PPE patches |
| the same with OpenNPU (0.7.0) | reported | works, but about 2,300 frames/s: 25 to 28 Mbit/s, 46 % loss; the project moved RX back to the CPU (384 / 488 Mbit/s) | **worse than the CPU** |
| OpenNPU 8.0.0 | reported for boards with an MT7915 | its README says MT7916 is not validated on hardware | none for this chip |
| **GW040-NS, this tree** | not run | not run; tested against a stand-in written by us | none |

"Reported" means the project says so in its notes. We have not repeated it. The gain
on the GN630V is of WED, NPU and PPE together; no run isolates the NPU.

## 2. Kiwironic/openwrt-en7523 in detail

- `econet-npu.c` starts the cores with `2 << core` in the core mask. The firmware of our unit
  and `airoha_all` need `1` for core 0 and `0x101 << n` for the others. With its values
  core 1 is never enabled.
- It sends set 9 (packet buffer) without looking at the status, and nothing after that.
- It loads `npu_data.bin` a second time at SRAM offset `0xbe90`. The stock `npu.ko` loads it
  once, to the virtual address `0xbe900000`, which is the fixed mapping of `0x1e900000`: offset
  0. The dispatch table the firmware reads at `0x1e900024` confirms it.
- It writes a 16-byte header into the packet buffer. The stock kernel allocates the
  buffer and stores its address, `npu.ko` passes that on; neither writes a header.
- It releases the NPU reset after the boot. The stock kernel has no access to that
  reset register (SCU `+0x830`, bit 9) that we could find, and neither does our driver touch it:
  the state is the one the bootloader leaves.
- Patch 924 is the mailbox DMA work of Daniel Pawlik for the EN7581. It does not
  touch the EN7523. Patch 950 only adds the Kconfig and Makefile lines.
- The device tree has the same register windows, interrupts and reserved
  regions we already have. No new facts.
- **Licence:** no licence file. The README says GPL-2.0-only OR BSD-2-Clause, the
  source header GPL-2.0-only. Release 2.0 took the firmware files out, the git
  history still has them.

So this is evidence for "the module loads on hardware" and no more. We take nothing from it.

## 3. What the comparison changed here

Read again in the firmware and the modules of our own unit (`VERIFIED-STOCK-RE`), after
the GN630V notes disagreed with our specification:

| before | now |
|---|---|
| command numbers of the GPL enum; 12 taken for "force to CPU" | numbers of the firmware's own table; 12 is the PCIe port type, 3 is force to CPU |
| packet buffer never set; the block ack node address got it instead | 9 = packet buffer (22 MiB), 8 = block ack nodes (2 MiB) |
| band 1 through the BAR of the first PCIe function | each band through its own function; port type 3 on this board |
| host used QDMA TX ring 6 as well | left to the NPU when its node is enabled (`950-52`) |
| WED: station `0x3ff`, no CTXD setup | real station number, CTXD and TX flow control (mt76 `105`, `950-53`) |

The first three would have made the driver fail on hardware. A frame could have gone
to the PPE although we meant to keep all of them on the CPU. The driver was never on by
default and the firmware is not in any image, so no release is affected.

## 4. Solved, reusable, missing

| topic | state |
|---|---|
| boot sequence of the four cores | solved: `airoha_all`, stock kernel and our driver agree |
| command table, port type, ring addresses | solved from the stock firmware, second source GN630V |
| ownership of QDMA ring 6, GDMA channel 0 | solved from the stock firmware |
| WED with MT7916 (CTXD, flow control, station number) | solved from the stock driver, second source GN630V |
| layout of a frame in the host ring | `INFERRED`, needs a frame from hardware |
| set 11 (PCIe link state) | GN630V sends it, no stock module does; not sent here |
| that stopping the cores ends their DMA | no source; the driver frees nothing for that reason |
| Wi-Fi to GPON in the PPE | GN630V binds on CPU reasons `0x0d` to `0x0f`; our PPE takes LAN ingress only (H-08) |
| NPU boot, RX path, speed on the GW040-NS | **missing**, needs the device (`BLOCKERS.md` B4) |

| source | licence | use here |
|---|---|---|
| `airoha_all` | GPL-2.0 | code may be used with its attribution |
| GN630V patches | GPL-2.0 | facts used and named in the patches; no code taken |
| OpenNPU | GPL-2.0, says it is derived from an analysis of the vendor firmware | facts only, see `OPENNPU-PLAN.md` |
| Kiwironic | unclear | nothing |
| vendor firmware | proprietary | read from the owner's unit, never in the repository, an image or a release |

## 5. First steps on hardware

Each step stops at the first failure and needs the owner's approval:

1. NPU node on, firmware from the owner's unit, `mt7915e npu_enable=0`: ready marker of all
   four cores, commands answered with status 1. This proves "boots" only.
2. One client on 5 GHz, `npu_enable=1`: frames in the host ring, the first one compared with
   the MT7916 RX descriptor; then block ack, roaming, a chip reset.
3. The same iperf3 run with NPU off and on, CPU load recorded, 2.4 and 5 GHz.
   The feature stays off unless the second run is better.

## Sources

- https://github.com/Kiwironic/openwrt-en7523
- https://github.com/idiazraz/gn630v-alphawrt
- https://sirherobrine23.com.br/airoha/OpenNPU
