# GW040-NS: stock firmware and OpenWrt side by side

**No line here says that OpenWrt is faster than the stock firmware.** Nobody has measured both on the
same modem, line and client. The label STOCK-OUTPERFORMED is for a line with such a measurement, and no
line has it yet. `gw040ns-bench` is there to change that.

Labels: **SILICON** seen on a modem, **MODEL** only in the emulator, **SOURCE** read in a driver or in the
vendor's files, **HYPOTHESIS** fits but is not shown, **BLOCKED** needs something from outside.

Stock: G040E5 image, kernel 4.4.115. Its start script is `/usr/etc/init.d/rcS`, its modules are in
`/lib/modules`. Nothing of it is in this repository.

## Forwarding

| | Stock | OpenWrt DP6 | Evidence, limits |
|---|---|---|---|
| NAT in hardware (PPE) | on, `hw_nat.ko`, timeouts 60 and 300 s | option on the firewall page, off in a new firmware | SILICON: LAN and Wi-Fi flows bound in both directions |
| PPE0 and PPE1 | both | both | SILICON, DP5-PLAN.md |
| Downloads GPON to Wi-Fi | PPE, WDMA, WED | the same, `set wdma on` | SILICON: bound, 540 Mbit/s in one speed test |
| Uploads Wi-Fi to GPON | NPU, QDMA, PPE | the same, new option `wifi_up`, off by default | SILICON: 98.4 and 98.6 % of the packets passed the CPU in two tests, 94.3 % in 18 minutes of normal use |
| NPU firmware | the vendor's | the same file, taken from your own modem | BLOCKED: may not be handed out. OpenNPU is no replacement yet on this board |
| IPv6, PPPoE, VLAN | yes | yes, IPv6 UDP is an extra option | MODEL for most, SILICON for PPPoE with VLAN |
| A Wi-Fi client leaves | not studied | only its own flows go (955-02) | MODEL. Before, all flows of the house were wiped each time |
| Roaming, mesh | vendor mesh | 802.11s, flows are cut when a client moves | MODEL. AlphaWRT reports slow NPU reception with a mesh: not reproduced, needs two nodes |
| LRO, TSO on the LAN side | modules `lro_lan`, `lro_wan`, TSO | TSO, checksum, scatter/gather on; LRO an option | SOURCE. They help traffic that ends on the modem, not routed traffic |
| IPsec, GRE, L2TP, VXLAN in hardware | modules exist | no | SOURCE, not planned |
| Interrupts and steering | `qdma_wan_int1` and crypto bound to one core, per build flags | packet steering of OpenWrt | SOURCE. RPS runs are done and are not repeated |
| CPU clock | fixed | fixed, as the bootloader leaves it | SOURCE. Another port of this chip scales 500 to 1000 MHz to save power; that gives no speed |

## Switch

| | Stock | OpenWrt DP6 | Evidence, limits |
|---|---|---|---|
| Cable loop | no protection: `brctl stp br0 off`, the loop functions of the switch driver return an error | STP of the bridge, with patch 955-01 | MODEL: the looped port is blocked. HYPOTHESIS on the chip |
| Storm limit | meter at `0x201c+p*0x100` | `gw040ns-storm`, same meter | SILICON: the register takes the value, the storm goes on. Cause unknown |
| Limit per port | yes | ingress policer, egress tbf | MODEL |
| ACL | 64 rules, 32 rates | no | SOURCE: command numbers known, table layout not |
| IGMP and MLD | `igmpsnoop.ko`, `mldsnooping.ko` | bridge snooping, groups go to the switch | SOURCE |
| Isolation of ports | yes | `bridge link set dev lanN isolated on` | SOURCE |
| Flow control counters | driver command | `ethtool -S lanN` | SOURCE |

## GPON, storage, upkeep

| | Stock | OpenWrt DP6 | Evidence, limits |
|---|---|---|---|
| GPON | yes | O5, PPPoE | SILICON |
| NAND | one layout, vendor bad block table | two slots, the stock one stays; optional `/mnt/ext` | SILICON |
| Programs of your own | no | packages; large ones on `/mnt/ext`, started after it is mounted | SILICON for the mount, MODEL for the start |
| Kernel | 4.4.115, panics when memory runs out | 6.18, updates | SOURCE |

## What could not be finished

- **Stock numbers.** Somebody has to boot the stock slot and run the script below.
- **A wired PC.** 940 Mbit/s and packets per second need one on a LAN port, and a server behind the WAN
  that is faster than the line. The line of the test modem is sold as 300 Mbit/s.
- **168 hours.** The longest run written down is about 20 minutes.
- **`L2B ^ 0x0294`**: uploads missed the table in DP5.3 and never since. 954-10 refuses the entry that
  would do harm, `type_mismatch` counts it. Why the chip made it is not known.
- **The storm meter**: needs the three short tests in [BENCHMARK.md](BENCHMARK.md).
- **CPU at rest with everything on**: 17 to 19 %, in software 8 to 10 %. Cause unknown; the lines
  `rest.*` of `gw040ns-bench` name the interrupts.

## Measuring both

    sh gw040ns-bench run stock1 60 1.1.1.1        # on the stock firmware, file copied to /tmp
    gw040ns-bench run owrt1 60 1.1.1.1            # on OpenWrt
    gw040ns-bench compare stock1 owrt1            # both result files in /tmp

Same client, same place and band, same server, no other load, three runs of each in the order A B B A.
The modem counts bytes at the ports, so the rate includes what the PPE forwards.

## Other work on this chip

| Project | What it has | Used here |
|---|---|---|
| [laserbirdx/tplink-ex530v-openwrt](https://github.com/laserbirdx/tplink-ex530v-openwrt) | PPE, WED, NPU with OpenNPU; its page says about 890 Mbit/s wired | compared; other board, other Wi-Fi setup, numbers not checked by us |
| [Kiwironic/openwrt-en7523](https://github.com/Kiwironic/openwrt-en7523) | board port | compared |
| realldz, AlphaWRT, ResearcherPT, ASTRAL9900, OpenNPU | see [NPU-EXTERNAL-SOURCES.md](NPU-EXTERNAL-SOURCES.md) and [v130-exp3-upstream-review.md](v130-exp3-upstream-review.md) | as said there |
| Linux, mt76 | `airoha_eth`, `airoha_ppe`, `mt7530` | base of the drivers |
