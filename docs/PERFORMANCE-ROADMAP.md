# Performance roadmap

Rule for every entry: a bottleneck that was shown, a minimal change, an A/B run, and
it goes out again if it does not help. Numbers are in [BENCHMARK.md](BENCHMARK.md),
labels in [EVIDENCE.md](EVIDENCE.md).

## In this branch

| Patch | Problem | Change |
|---|---|---|
| 951-02 | every routed packet was reallocated and copied, 2 bytes of headroom short | reserve NET_SKB_PAD in the RX buffers |
| 951-03 | 7 status registers read and written per interrupt, 5 of them for nothing | touch only the ones with an enabled source |
| 951-04 | a register read before each TX doorbell; a doorbell could be left out when the last packet of a burst was dropped or changed ring | keep the upper bits, ring once per burst and ring |
| 951-05 | LAN reception never came back after an RX ring ran dry | take the interrupt of the empty ring, keep polling while it is empty |
| 951-01 | a broadcast storm on a LAN port reaches the CPU | storm meter and ingress limiter of the switch, off by default |

## Next, in this order

| # | Work | Why | Blocked by |
|---|---|---|---|
| 1 | Baseline on the modem | nothing below can be ranked without it | wired PC, permission to flash |
| 2 | HW NAT with bound flows | takes the whole path off the CPU, larger than all the rest together | wired trial of test4 |
| 3 | Interrupt moderation through `ethtool -C` | about 9 register reads and writes per packet remain for single packets | unit of the delay registers, latency has to be measured on the chip |
| 4 | Storm meter: bit order, bit 27, drop counter | before it can be called hardware offload | three short tests on the modem |
| 5 | IRQ affinity, RPS/XPS | two cores, all of Ethernet on one threaded NAPI per queue | baseline; the twin has no cache or contention to show it |
| 6 | HW NAT and storm meter together | refused today | 2 and 4 |
| 7 | Flow hash from hardware for packets the PPE does not know | the software hash is 617 instructions per packet in the model | whether the chip gives a hash at all |
| 8 | WED, then NPU | Wi-Fi is on the CPU | 2 first; NPU firmware may not be redistributed |
| 9 | ACL of the switch | per class limits, exemptions for ARP and DHCP | table format unknown |
| 10 | Managed switch interface (LuCI, ubus) | postponed, no gain in speed | 4 |

## Looked at and left alone

- Smaller DMA sync on RX: `page_pool` syncs 2048 bytes per packet; less is only
  right if the length of the longest write is known.
- `xmit_more`: DSA hands over one packet at a time, there is nothing to batch.
- Checksum cost in the profile: the twin does not report L4 checksums as valid, the
  chip may. Not a bottleneck until seen on the modem.
- RX stall recovery by reset (posted for AN7583, not merged): not seen here.
- Kernel tunables: none changed.
