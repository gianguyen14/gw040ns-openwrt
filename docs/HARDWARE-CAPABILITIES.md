# EN7523 hardware capabilities on the GW040-NS

What the chip offers, what the driver uses, and how sure each line is. Evidence
labels are explained in [EVIDENCE.md](EVIDENCE.md).

## Switch

The GW040-NS has **no discrete MT7530**. The LAN ports are on the switch inside
the EN7523 (`airoha,en7523-switch`, MMIO at `0x1fb58000`), which Linux drives with
`mt7530.c` through its MT7531/MT7988 code path. The chip id register `0x7ffc`
reads `0x75300000` on the modem: a switch core of the MT7530 family, built into the SoC.
Registers below are offsets in the switch, `p` is the port.

| Capability | Register | Fields | Limits | Linux interface | State | Evidence |
|---|---|---|---|---|---|---|
| Storm meter | `0x201c+p*0x100` | 31 mode (1 rate, 0 packets), 30 broadcast, 29 multicast, 28 unknown unicast, 26 period (0: 1 s, 1: 125 us), 25:24 unit (64k, 256k, 1M, 4M), 23:16 / 15:8 / 7:0 threshold at 1000M / 100M / 10M | one meter per ingress port, shared by the classes; 255 units | tc flower + police, `skip_sw` | new, off by default | layout SOURCE-VERIFIED; **did not stop a real loop on the modem**, see below |
| - class bit order | same | the vendor command line documents 28 broadcast, 30 unknown unicast | | | GPL order used; `gw040ns-storm` takes only `bc,uc` and `bc,mc,uc`, which are the same either way | **conflict, needs the chip** |
| - bit 27 | same | set by the vendor for an external switch, meaning unknown | | | left as found | unknown |
| Ingress limiter | `0x1800+p*0x100` | 31:16 and 12 rate / 32 kbit/s, 15 enable, 11:8 exponent, 7 token bucket, 6:0 burst / 512 bytes | burst 63.5 KiB, all traffic of the port | tc matchall + police | new, off by default | layout from the vendor module, MODEL-TESTED |
| Egress shaper | `0x1040+p*0x100` | same layout | per port | tc tbf | existed | SOURCE-VERIFIED |
| MAC learning limit | `0x200c+p*0x100` | 19:8 limit, 0xfff none | per port | none in the kernel | not used | from the vendor module |
| ACL | `0x2004` bit 10 per port, tables through VTCR | 64 rules, 32 rate entries by the vendor tool | shared by all ports | tc flower | not used, table format not decoded | vendor strings only |
| Mirror, isolation, STP state, VLAN filter, FDB, MDB, ageing | `mt7530.c` | | 4096 VLANs, 2048 FDB entries by the driver | bridge, tc mirred | existed | SOURCE-VERIFIED |
| Port counters | `0x4000+p*0x100` | | | `ethtool -S` | existed | SOURCE-VERIFIED |
| Counter of storm drops | | | | | **not known which one** | unknown |

Seen on the modem on 2027-01-01, a cable from LAN2 to LAN4 (dp4.5.1):

- Without protection about 75000 to 85000 frames a second circulate each way, and all
  of them reach the CPU port too.
- Storm meter at 1 Mbit/s for `bc,mc,uc` on both ports: accepted, in hardware by what the
  register reads back, and still 55000 frames a second. So the register is written but
  the limit has no effect, or not the one the layout promises. Cause not known.
- STP of the kernel: both ports went to forwarding. About one frame a second reached the
  CPU port while the ports were listening, but no BPDU arrived on lan2 or lan4. It gets lost between the
  Ethernet driver and the LAN ports. Patch 955-01 (DP6) is for this: the driver used all 8 bits of the
  switch tag as the port, the vendor driver only 2:0. In the emulator a BPDU with bit 7 set is lost by the
  old driver, and blocks the looped port with the patch (`tests/twin/hil_stp.py`). Whether the chip sets
  such a bit: `rx_dsa_tag_flags` in `ethtool -S eth0` will tell. HYPOTHESIS until then.
- The vendor firmware has no protection against a loop either: it switches STP off for its bridge, and
  the loop functions of its switch driver return an error without touching the switch (SOURCE-VERIFIED).
- The storm stopped by itself after some seconds in some of the runs, with the ports still
  up. Not understood, and not a protection.
- What is there until this is fixed: `scripts/loop-guard.sh`, in software. It takes one
  port of the loop down. Worked on the modem in the one run so far: the storm was over about 8 s after
  it began, with lan2 down. It is not instant, and while the cable stays the port is tried again
  every two minutes, with another short storm.

Consequences of the hardware, not of the driver:

- Unknown multicast alone cannot be limited: the meter counts all multicast. The
  driver refuses such a rule instead of limiting IPTV and mDNS silently.
- Different rates for the classes of one port are refused, there is one meter.
- The three thresholds get the same rate, so a link speed change does not alter it.
- With the 1 s period a whole second of traffic can come as one burst.
- Broadcast includes ARP and DHCP requests. There is no exemption for them: a port
  that floods loses its own ARP too, the other ports do not. EAPOL and BPDUs are
  group addressed and count as multicast.
- The router's own address is in the FDB of the switch when the ports are in a
  bridge, so traffic to the Internet is not "unknown unicast". With a port outside
  a bridge it is unknown, so `gw040ns-storm` refuses such a port.

## Frame engine and CPU path

| Block | What there is | Use | Evidence |
|---|---|---|---|
| QDMA RX | 16 rings, 4-word messages with checksum state, PPE hash and source port | ring 0 for data, 15 for OMCI, 11 to 14 for LRO | SOURCE-VERIFIED |
| QDMA TX | 8 rings, TSO, checksum, two completion queues | used | SOURCE-VERIFIED |
| TX interrupt moderation | `0x54`/`0x4c` 27:16 completions per interrupt, `0x60` 15:0 delay | threshold 1, delay not set | from the vendor module, unit of the delay unknown |
| RX interrupt moderation | `0x210+q*0x20` 15:8 packets, 7:0 delay | off | from the vendor module, unit unknown |
| RX ring empty | interrupt status `0x24` 31:16 | handled now | SOURCE-VERIFIED, MODEL-TESTED |
| PPE | 512 flows in SRAM, 16K in DRAM | off by default, see DP4-ACCELERATION.md | runs on the modem without bound flows |
| WED, NPU | Wi-Fi offload | off by default | not run on the chip |
| GPON | GEM, T-CONT, 8 queues per T-CONT, trTCM | used | O5 on the modem |

## Who owns what

| Resource | Owner | Also reads |
|---|---|---|
| Switch registers, storm meter, limiter | `mt7530` under its register lock | `ethtool -d` |
| QDMA rings and interrupts | `airoha_eth` | |
| TX ring 6 and completion queue 1 | NPU when it is on, else `airoha_eth` | |
| PPE tables | `airoha_ppe` | debugfs |
| GEM and T-CONT services | OMCI through `airoha_eth` | |

No user space tool writes registers. The storm meter sits in the switch, before the
PPE. `gw040ns-accel` still refuses HW NAT while there are tc filters of ours on a
LAN port: whether both work together has not been tried.
