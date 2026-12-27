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
| A doorbell could get lost with `xmit_more` | SOURCE-VERIFIED | by reading `__airoha_dev_xmit()`; the loss itself was **not** reproduced |
| LAN reception stayed dead after an RX ring ran dry | SOURCE-VERIFIED, MODEL-TESTED | `tests/twin/hil_ring.py`: old kernel dead, new one recovers; upstream report from AN7583 |
| When the chip raises RX_NO_CPU_DSCP | UNKNOWN | |
| Storm meter register layout | SOURCE-VERIFIED | GPL mt762x driver, and the module of the vendor on this modem writes the same fields |
| Which class bit is broadcast | **UNKNOWN**, two sources disagree | GPL names and the default of the vendor say bit 30, the help text of the vendor tool says bit 28 |
| Storm limit takes effect before the CPU | MODEL-TESTED | a choice of the model |
| Chip revision of the switch | UNKNOWN | `0x7ffc` not read yet |
| Throughput, latency, CPU load of any of this | **not measured** | needs the modem and a wired PC |

## Tests

| Test | Shows | Negative control |
|---|---|---|
| `tests/twin/pathcost.py` | instructions and register accesses per packet | the kernel without the patches |
| `tests/twin/hil_ring.py` | recovery of an empty RX ring | the kernel without 951-05 fails it |
| `tests/twin/hil_switch.py` | storm meter end to end, refusals, rollback, lost settings, concurrency | `--cli-order`: the class bits turned round fail it |

The model of the switch is `tests/twin/qemu-switch.patch`; its assumptions are listed in it.

Vendor binaries were read for register facts only. No vendor code, dump or data of
a device is in this repository.
