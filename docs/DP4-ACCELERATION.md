# DP4: what the hardware does on the GW040-NS

DP4 connects every engine of the EN7523 that the driver can reach to a switch of its
own. All of them are **off after every boot**. Nothing in this table has been seen working on a
GW040-NS yet, except where it says so.

v1.3.0-dp4 on a modem (1 January 2027, Wi-Fi clients, a real provider): HW NAT started, ran under
traffic and stopped, without a fault or a dropped packet. No flow was offloaded, because the OLT selects the
GEM port by 802.1p priority and the driver refused that. dp4.1 changes this (`953-08`).

v1.3.0-dp4.1 on the same modem and line, one run of `gw040ns-wifi-check`, 45 s each way:

| | Software | HW NAT |
|---|---|---|
| Mean, best 5 s | 50, 156 Mbit/s | 66, 183 Mbit/s |
| CPU | 32 % | 40 % |
| CPU per 100 Mbit/s | 63 % | 59 % |
| Packets to Wi-Fi, dropped | 209600, 0 | 280673, 0 |
| NAT done by the PPE | 0 | 282836 (counted a moment apart) |

18 downloads were bound at the end and HW NAT went off cleanly. So the PPE does the NAT of Wi-Fi downloads on the
chip. It does not show a gain: the load was not the same in both halves, and the CPU still hands every
packet to the radio. Long runs and wired clients have not been tested.

Then speed tests on a phone on the modem's own 5 GHz, samples of 5 s, those above 400 Mbit/s:

| | Mbit/s to the phone | CPU busy | CPU per 100 Mbit/s |
|---|---|---|---|
| HW NAT on | 441, 466, 482 | 79, 83, 88 % | about 18 % |
| HW NAT off | 478 | 79 % | 17 % |

**For Wi-Fi clients HW NAT brings nothing so far**: same speed, no less CPU. There is only one fast sample
without it, and how many of these packets the PPE handled was not recorded. Leave it off.

- **SOURCE-VERIFIED**: read in the vendor's module or a GPL driver for this chip, built, not run
- **MODEL-TESTED**: the image of this release did it in the QEMU model
- **SILICON-VERIFIED**: seen on a GW040-NS
- **ELSEWHERE**: others report it from another board with this chip family; not repeated by us

## Capabilities

Since v1.3.0 "Hardware flow offloading" on the firewall page starts HW NAT, and WED and NPU when
their firmware is there (`gw040ns-hwnat`). The switches below are for trials by hand.

| Function | Switch (`gw040ns-accel ...`) | State | Evidence, limits |
|---|---|---|---|
| PPE: start, stop, wipe, roll back | `enable`, `disable` | **SILICON-VERIFIED** | with up to 18 downloads bound at the end of a run of 45 s |
| NAT LAN to GPON, IPv4 TCP and UDP, VLAN and PPPoE added | `enable` | MODEL-TESTED | `hil_flow.py`, `hil_gpon_flow.py` |
| NAT GPON to LAN, VLAN and PPPoE removed | `set downstream on` | MODEL-TESTED | `hil_gpon_down.py`; ELSEWHERE about 900 Mbit/s |
| NAT GPON to Wi-Fi, frame handed to the CPU | `set wifi on` | **SILICON-VERIFIED**, one short run, no gain shown | `hil_wifi_ppe.py`, with simulated radios; ELSEWHERE EX3501-T0, EX530v. The upload of a Wi-Fi client stays in software |
| IPv6 routing, both ways | `set ipv6 on` | MODEL-TESTED | `hil_gpon_ipv6.py`; 5-tuple entries of 64 bytes |
| Checksum of what the PPE rewrites | with the PPE | MODEL-TESTED | the model computes it, whether the chip does it the same way is open (H-11) |
| Fragments, IP options, multicast, TTL 1 | none | software on purpose | the PPE has no ports to compare, the packets go to the CPU |
| PPE table in SRAM | module parameter `en7523_sram` | off, DRAM is used | the SRAM port did not answer on the modem (PPE-TEST4.md) |
| Bridge offload (L2) | `en7523_offload` bit 4 | PARTIALLY IMPLEMENTED | LAN to LAN never leaves the switch chip, so only bridged GPON would gain |
| WED/WDMA: Wi-Fi transmit | `set wed on` | **PARTIALLY IMPLEMENTED**, works with the NPU and HW NAT: dp4.5.1 on a modem, 63 downloads bound to the WED, 0 refused; from 90 s to 170 s after the start the CPU counted 36 kB of download on the PPPoE interface. One speed test on a phone: 559/256 Mbit/s, CPU 59 % in a 15 s window of it. One run of some minutes, the end of the trial not seen yet | the EN7523 has the block (WED version 1); ELSEWHERE 92 to 106 MB/s at 6 to 12 % CPU on the EX530v |
| NPU: Wi-Fi receive | `set npu on` | **PARTIALLY IMPLEMENTED**, receive works: dp4.4 on a modem: both bands received through the NPU for 170 s, 230988 frames, 180 MB, 0 drops, 38 messages answered; no long run, no speed measured | One short trial on silicon. **EXTERNAL BLOCKER:** needs the vendor's firmware from your own unit, see below |
| TX checksum, scatter/gather, TSO, GSO | always | SOURCE-VERIFIED | in use since v1.2.0; 2.18 million packets without a drop on the modem |
| RX checksum, GRO | always | SOURCE-VERIFIED | |
| LRO, LAN port | `set lro on` | PARTIALLY IMPLEMENTED | SOURCE-VERIFIED, switching MODEL-TESTED; the model does not merge packets. Only for what is not in the PPE |
| LRO, GPON port | none | **UNSUPPORTED** | the driver refuses it while OMCI uses the same QDMA. Downloads belong in the PPE instead |
| Interrupt moderation | `set coalesce on` | MODEL-TESTED | the kernel defers the interrupt (50 us). The unit of the QDMA's own delay register is unknown |
| PSE flow control towards the QDMA | `set txfc on` | SOURCE-VERIFIED | from Benjamin Larsson, ELSEWHERE Genexis E650 |
| Pacing to the LAN switch | `set pace on` | SOURCE-VERIFIED | same source |
| GPON queues, T-CONT, GEM, trTCM | always | **SILICON-VERIFIED** (O5, OMCI, PPPoE) | scheduling between the queues not measured |
| Shaper per LAN port | `tc tbf` | SOURCE-VERIFIED | |
| Broadcast storm meter, ingress limiter | `gw040ns-storm`, `tc police skip_sw` | PARTIALLY IMPLEMENTED | storm meter: no effect on a real cable loop (HARDWARE-CAPABILITIES.md); not together with HW NAT |
| VLAN filter, FDB, multicast (MDB, IGMP snooping), isolation, mirror | bridge, `tc` | SOURCE-VERIFIED | in the switch, mainline `mt7530` |
| Switch ACL | none | **UNSUPPORTED** | table format unknown |
| Multicast in the PPE | none | **UNSUPPORTED** | no description of the entry; IPTV between ports is done by the switch |
| Wi-Fi mesh in the PPE | none | **UNSUPPORTED** | WED version 1 has no path for four-address stations here; the CPU forwards |

The IPv4, IPv6 and Wi-Fi flows are bound only for a packet that came in on the port and
VLAN of the flow: the engine itself compares addresses and ports alone.

## Measured speed

| | Download | Upload | What it is |
|---|---|---|---|
| GW040-NS, v1.3.0-dp3, software flow offload | 621.75 Mbit/s | 483.80 Mbit/s | peak at the GPON port, Wi-Fi clients |
| GW040-NS, v1.3.0-dp4.1, HW NAT, Wi-Fi | 183 Mbit/s | not measured | best 5 s of one run, not the limit |
| Genexis GN630V, AlphaWRT, HW NAT and WED | about 950 | about 800 | their report |
| Zyxel EX3501-T0, HW NAT | 895 to 940 | 938 | their report, wired |
| TP-Link EX530v, HW NAT | about 890 | | their report |

The model says nothing about speed.

## Testing over Wi-Fi only

No cable needed, and safe over a remote connection: the trial ends by itself.

```
gw040ns-wifi-check
```

Start a big download or a speed test on a phone or laptop first and keep it going for two minutes.
The script measures 45 s in software and 45 s with HW NAT, switches it off again and says PASS,
FAIL or NOTHING PROVEN. PASS means that the PPE did the NAT for at least half of the packets
sent over the air, by its own counters. Then, one at a time:

```
gw040ns-accel set downstream on
gw040ns-accel set wifi on
gw040ns-accel enable 180
gw040ns-accel validate
gw040ns-accel keep
```

`keep` holds until the next reboot, without it everything is back in software after 180 s.
WED and the NPU restart the Wi-Fi, so a client that is connected over it loses the line for about ten
seconds: `gw040ns-accel set wed on`, reconnect, `gw040ns-accel status`. If you cannot
get back in, wait three minutes.

## When something goes wrong

1. `gw040ns-accel disable` stops everything and says whether the kernel could verify it.
2. No connection: wait until the time limit is over (180 s unless you gave another).
3. Still nothing: switch the power off and on. Every boot starts in software.
4. The new image does not start: the bootloader still has the other slot, see
   [installation-and-rollback.md](installation-and-rollback.md).

The kernel hanging is the one case where only the power switch helps. There is no watchdog
on this board that is known to work.

## NPU firmware

It belongs to the vendor and is not in the repository, the image or the release. The driver
takes the two files of the stock system, unchanged, from your own unit:

| File in the image | Size | SHA-256 |
|---|---|---|
| `/lib/firmware/airoha/en7523_npu_rv32.bin` (`npu_rv32.bin`) | 60552 | `672713bed56b29fe73f4c0bf357502ccff206b7a0cf78c802c0761f8174b11e0` |
| `/lib/firmware/airoha/en7523_npu_data.bin` (`npu_data.bin`) | 712 | `546d7e0bcf97b7d7e80808c236f8afacecf03db6b43003c74bc197a5d973219a` |

Without them `set npu on` is refused and the block is never touched. The free
firmware of the GN630V project (OpenNPU) handles 2300 packets a second and is not a replacement
yet. On the EX530v the WED needs the NPU next to it and the access points heard nothing
otherwise: both are needed at the same
time. From dp4.5 on `set wed on` starts both in one go. The NPU starts only once after a boot, so
restart the modem first if it has been used. dp4.4 cannot run both, do not use `set wed on` there.

## Where the parts come from

| Source | Commit | Licence | Board, chip | Used here |
|---|---|---|---|---|
| Linux 6.18, `drivers/net/ethernet/airoha` | v6.18.54 | GPL-2.0 | EN7581, AN7583 | base of the driver |
| idiazraz/gn630v-alphawrt | `03247e61` | GPL-2.0 | Genexis GN630V, EN7523 | idea of the interrupt deferral; WED needs of the MT7916 |
| ASTRAL9900/zyxel-ex3501-openwrt, patches by Mehmet Salih | `58776f6b` | GPL-2.0 | Zyxel EX3501-T0, EN7523 family | downloads to Wi-Fi through the CPU port (idea, new code) |
| laserbirdx/tplink-ex530v-openwrt | `55318b2c` | GPL-2.0 | TP-Link EX530v, EN7523 family | access point found by the source address (idea, new code) |
| Benjamin Larsson, EN7523 patches | | GPL-2.0 | Genexis E650 | PSE flow control, LAN pacing |
| hurryman2212/airoha-npu-fdk | `2d13e291` | none stated | AN7581 | nothing, other chip |
| hd929/vgp-42x6v1-openwrt-gpon | `034b5e1b` | none stated | vGP-42X6V1 | nothing, read only |

The bill of materials is `gw040ns-v1.3.0-dp4-sbom.spdx.json` in the release (SPDX 2.3, made by
`scripts/sbom.py`); the hashes of every source archive are in `sources.sha256` of the build evidence.
