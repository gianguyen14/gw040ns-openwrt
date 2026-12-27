# Evidence

| Label | Means |
|---|---|
| VERIFIED-SILICON | seen on a GW040-NS |
| SOURCE-VERIFIED | follows from the source of the kernel or of a GPL driver |
| MODEL-TESTED | the real firmware did it on the QEMU twin, whose hardware is a model |
| UNKNOWN | nobody has shown it |

MODEL-TESTED is never a statement about the chip, least of all about speed.

## Claims of this branch

| Claim | Label | Where from |
|---|---|---|
| Routed packets were copied once each for lack of headroom | SOURCE-VERIFIED, MODEL-TESTED | `ip_finish_output2()` wants 16 bytes, there were 14; `pskb_expand_head` in the profile of every packet, gone after 951-02; upstream made the same change |
| 7 status registers read and written per interrupt, 2 of them aliases, 3 of absent rings | SOURCE-VERIFIED, MODEL-TESTED | `REG_INT_STATUS()`, `en7523_soc_data`; access counts |
| The doorbell needs no read | SOURCE-VERIFIED | the other bits are read once and written back unchanged, as the vendor driver does on every packet; that they never change by themselves is an assumption |
| A doorbell could get lost with `xmit_more` | SOURCE-VERIFIED, MODEL-TESTED | `tests/twin/hil_txburst.py`: packets stay behind in the old driver when a burst ends with a dropped packet or on another GPON ring, until somebody sends again; never in the new one |
| Writing the doorbell without a read keeps the order | SOURCE-VERIFIED | `writel()` has the barrier for the descriptors before it, `dma_wmb()` too; the read came before the write and flushed nothing |
| No RX buffer is posted twice or lost when pages run out | MODEL-TESTED | `hil_txburst.py rx` compares ring, buffers and page pool from inside, after 25 rounds without memory |
| Reset, start and stop of QDMA and PPE are those of PPE test3 and test4 | SOURCE-VERIFIED | the PPE patches are byte for byte the same; of `airoha_eth.c` only the 10 functions of the packet path, ring setup and the interrupt handler changed |
| LAN reception stayed dead after an RX ring ran dry | SOURCE-VERIFIED, MODEL-TESTED | `tests/twin/hil_ring.py`: old kernel dead, new one recovers; upstream report from AN7583 |
| When the chip raises RX_NO_CPU_DSCP | UNKNOWN | |
| Storm meter register layout | SOURCE-VERIFIED | GPL mt762x driver, and the module of the vendor on this modem writes the same fields |
| Which class bit is broadcast | **UNKNOWN**, two sources disagree | GPL names and the default of the vendor say bit 30, the help text of the vendor tool says bit 28 |
| Storm limit takes effect before the CPU | MODEL-TESTED | a choice of the model |
| Chip id of the switch | VERIFIED-SILICON | `0x7ffc` reads `0x75300000`: the id of an MT7530, revision field 0. The switch is still the one inside the SoC. It speaks for the MT7530 register map, but settles neither the class bits nor whether every MT7530 function is there |
| The new RX, interrupt and TX code carries GPON traffic | VERIFIED-SILICON | test build dp2, 27.12.2026: see BENCHMARK.md. One run of 41 s, 52 minutes after boot |
| Recovery of an empty RX ring, and bursts that end badly | not seen on silicon | bursts occur (489 frames shared a doorbell, all completed), but none is known to have ended badly; the ring never ran dry as far as is known |
| Throughput, latency, CPU load of any of this | **not measured** | needs the modem and a wired PC |

## Tests

| Test | Shows | Negative control |
|---|---|---|
| `tests/twin/pathcost.py` | instructions and register accesses per packet | the kernel without the patches |
| `tests/twin/hil_ring.py` | recovery of an empty RX ring | the kernel without 951-05 fails it |
| `tests/twin/hil_txburst.py` | every packet of a burst reaches the hardware: dropped last packet, other ring, full ring, 6 threads; RX ring and page pool stay whole | the driver without 951-04 leaves packets behind, without 951-05 the RX ring stays empty |
| `tests/twin/hil_switch.py` | storm meter end to end, refusals, rollback, lost settings, concurrency; ARP, DHCP and PPPoE pass (`--case safe`) | `--cli-order`: the class bits turned round fail the case `bc`, and must not fail `safe` |

The model of the switch is `tests/twin/qemu-switch.patch`; its assumptions are listed in it.

Debug kernel: KASAN, lockdep, DMA-API, list, object and atomic-sleep checks, with the same
tests. KCSAN does not exist for 32-bit ARM, so data races are covered by lockdep and by the
threads of `txburst` only. smatch, sparse and W=1 report nothing for the changed files that
they do not report for the old ones.

## Where the code is from

| Patch | From | Licence |
|---|---|---|
| 951-01 | written here; field names after the GPL mt762x switch driver | GPL-2.0 |
| 951-02 | adapted from Lorenzo Bianconi's patch, signed off, on the linux-mediatek list | GPL-2.0 |
| 951-03, 951-04 | written here | GPL-2.0 |
| 951-05 | adapted from Vitaliy Sochnev's patch, signed off, on the linux-mediatek list | GPL-2.0 |

One public file that turned up in a search was marked confidential by its owner. It was
deleted, and no name, value or line here is from it.

Vendor binaries were read for register facts only. No vendor code, dump or data of
a device is in this repository.
