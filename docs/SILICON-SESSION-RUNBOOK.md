# One short silicon session: everything that needs a real GW040-NS

Nothing in this file has been run on a device. Every row is `UNVERIFIED /
BLOCKED` until someone does. Results from the QEMU twin are `MODEL-TESTED` and
never replace any row here. HW NAT stays default OFF; the images are RAM-boot
only and nothing is written to NAND, GPON/optics, OMCI or the boot flags.

Order matters: read-only first, then the RAM-boot diagnostics (no GPON, no
flow), then the lab measurement (GPON + OLT test VLAN + a UDP sender). Each
later stage needs the earlier ones to pass.

## Short version

One command per stage; the script checks board, SoC, offload state, faults and
earlier oopses, stops on trouble and packs the evidence with MAC addresses and
serial numbers masked.

| Stage | Where | Command | Time |
|---|---|---|---|
| S0 | stock firmware | table below, read-only | 10 min |
| S1 | rc3 RAM-boot image, serial console | `gw040ns-silicon run` | 5 min |
| S1f | same image, a Linux PC with one cable to lan1 and the serial console | `sudo tests/twin/hil_flow.py --tty /dev/ttyUSB0 --iface eth0 --i-booted-from-ram` | 10 min |
| S1w | same, last | `gw040ns-silicon run wed` | 1 min |
| S2 | installed rc3, lab OLT/VLAN, UDP sender | `GW040NS_H01_TEST_VLAN=1 sh h01-arms.sh 'udp dport 5001' 1000` | 20 min |
| S3 | installed rc3 | `gw040ns-validate`, then the HW rows of `V1.3.0-CHECKLIST.md` | 60 min |

Copy `/tmp/gw040ns-silicon.tar.gz` off the device before a reboot. S1 cuts the
network for a while (it unbinds the Ethernet driver): use the serial console, or
start it with `nohup ... &` and read the summary later. S1w is separate because a
WED or NPU block without a clock could hang the bus; if it does, power-cycle, the
evidence of S1 is already saved.

## Stage S0 — stock unit, read-only (10 min, before any flashing)

| # | Command (BusyBox) | Settles |
|---|---|---|
| S0.1 | `dmesg \| grep -c 'get reg error'` | expect 0; confirms the p2v reading of the `sub 0x81000000` sites (RE doc §9). Non-zero = the patched constant is not what we inferred |
| S0.2 | `devmem 0x1fb50e00 32`; `...0e04`, `...0e1c`, `...0e20`, `...0e48`, `...0e50` | stock `GLO_CFG`, FOE enable, `TB_CFG`, FOE base, `DFT_CPORT0`, `TB_HASH_CFG`: the values stock actually leaves |
| S0.3 | `devmem 0x1fb50500 32`; `0x1fb51500` | GDM1/GDM2 forward config while stock HW NAT is loaded |
| S0.4 | `devmem 0x1fb50f0c 32`; `0x1fb50f10`; `0x1fb50f14`; `0x1fb50f18`; and `0x1fb50304..0x1fb50310` | MTU block, as stock programs it (H-A vs H-B in RE doc §10) |
| S0.5 | read the chip-ID word behind `GET_HIR()` (`(sysbase+0x64)>>16`, base from the stock `gpSysBase`) | HIR 12 vs 10 (GDM3 steering profile) |
| S0.6 | `/userfs/bin/hw_nat -h` flow dump while a flow is offloaded | stock FOE entry layout vs ours |
| S0.7 | `cat /proc/tc3162/sys_has_hwnat`, `lsmod \| grep -E 'hw_nat\|npu\|mt_whnat'`, `cat /proc/net/...` of `npu`/`whnat` | which of NPU/WED stock really uses on this unit |

All of S0 is read-only. Do not write these values to any public place if they
include MAC, serial or credentials (they should not).

## Stage S1 — RAM-boot diagnostic image (rc3), no GPON, no flow

Image: the rc3 RAM-boot image (SHA-256 in `RELEASE-v1.3.0-rc3.md`).
Boot from RAM only (`HDR2/FIT`, R7/R8 rules); reboot undoes everything.

| # | Command | Settles |
|---|---|---|
| S1.0 | `gw040ns-ppe-diag port` (image with 950-90) | with which of EN and the SRAM table the port answers writes and reads (H-14) |
| S1.1 | `gw040ns-ppe-diag sram` | wipe, read-back and self-test pass. With 950-90 the engine is on for this, so it says nothing about a stopped engine |
| S1.2 | `gw040ns-ppe-diag busy` | `BUSY` on an idle engine and how long it takes to clear after `EN=0` |
| S1.3 | read `ppe_mtu_regs` (debugfs) after first offload init | MTU words the driver wrote; compare with S0.4 |
| S1.4 | `devmem` readback of every register the driver writes in `hw_init` (list in `HW-NAT-OPEN-ISSUES.md`) | MMIO write-then-read for each, which register bits are read-only/ignored |
| S1.5 | unbind / bind `airoha-eth` 3 times; `dmesg` | "FOE table kept for reuse" each time, no oops; `TB_BASE` takes one of four addresses |
| S1.6 | `echo 1 > .../en7523_age_off`, repeat S1.5 | A3 does not change the stop sequence's outcome with an empty table |

### S1f: real flows without GPON

The script plays both ends of real connections over one cable, so this needs no OLT
and no second PC. It binds flows in the PPE, checks NAT and checksums of what comes
back, closes a connection, removes the ruleset, and repeats bind and wipe 25 times
under traffic. It prints the counters; copy them into the evidence.

| Seen | Meaning |
|---|---|
| `PASS nat`, `PASS churn`, all late counters 0 | flows bind with the SRAM table off; no late write in 26 wipes under traffic |
| `flow never bound`, `sram_slot_skipped` high | the engine still offers SRAM slots: note it, then `echo 1 > .../en7523_sram`, run again |
| `late_writeback` > 0, fault 0 | writes land within the 20 ms settle time: expected range |
| `retired_writeback`, `orphan_bind` > 0, fault 1 | the stop does not stop the engine. HW NAT stays locked; keep the numbers, that settles H-01 the bad way |
| wrong bytes in a translated packet | FOE field layout differs from the stock decode |

## Stage S2 — lab measurement (GPON in O5 on a test VLAN, UDP sender)

One session, one sender at a known rate (`--rate 1000`), 10 cycles per arm.
`tests/hw/h01-measure.sh` reverts everything on exit.

| Arm | Command | Question |
|---|---|---|
| A0 | `h01-measure.sh --match 'udp dport 5001' --rate 1000 --drain 0 --age-off 0` | baseline: does anything forward after the gate stops/wipes/restarts? |
| A1 | `... --drain 1` (AUTO: GDM1→CDM1, GDM2→CDM2, same as stock unload) | does stock-style steering remove the late forwards? |
| A2 | `... --drain 1` with `en7523_drain_port=5` | does the target port matter (not stock for GDM1) |
| A3 | `... --drain 0 --age-off 1` | is aging the packet-less writer? |
| A3+A1 | `... --drain 1 --age-off 1` | combined |

Per cycle record: `bound b0->b1`, `drop_pps`, `late_wb`, fault flag. Any stale
packet or `late_writeback` increase is a FAIL for that arm. Also run
`run_ppe_vectors.sh --target device --cycle` once at the end.

MTU test inside the same session (flow bound, `en7523_hw_offload=1`): set
distinct values in the five MTU words, send frames of known length with 0, 1
and 2 VLAN tags, record which word gates which frame (H-A vs H-B).

DMA quiescence/reprobe inside the same session: after A0..A3, unbind/bind with
traffic still arriving on LAN, three times; expect no oops, no `late_writeback`
increase, and the same `TB_BASE`.

## What a result means

- PASS in S2 is `VERIFIED-HW` for that stream, build and timing only.
- A late forward in A0 that disappears in A1 or A3 identifies the mechanism
  (steering or aging); it does not make 20 ms a bound.
- If no arm shows any late forward, H-01 is "not reproduced by this
  measurement", not "closed".

## Stop conditions

Stop at once and reboot on: any oops, a latched fault flag, `late_writeback`
increase in a cycle, or GPON leaving O5 (R10/R10b optical safety). Never write
NAND or boot flags in this session.

## Wi-Fi transmit through the WED (after S1w passed)

Installed rc1, a Wi-Fi client, serial console. Each step only if the one before
is clean; stop on any oops, `not proven stopped` or lost client.

| # | Do | Expect |
|---|---|---|
| W1 | `echo 1 > /sys/module/airoha_eth/parameters/en7523_wed; rmmod mt7915e; modprobe mt7915e wed_enable=1` | `wed1: attached`, both radios up |
| W2 | iperf3 to the client, 10 min; `cat /sys/kernel/debug/wed1/txinfo` | indices move, no error status, throughput not below the plain path |
| W3 | client leaves and joins 20 times during traffic | no stall, no oops |
| W4 | `rmmod mt7915e` during traffic | no `leaked on purpose`, no oops |
| W5 | `en7523_wed=2`, `en7523_hw_offload=1`, routed LAN to Wi-Fi flow | `wdma_bind_prepared` grows; after the client leaves nothing reaches a new client with the same index |

Record CPU load of W2 against the same run with `en7523_wed=0`.

## Performance runs (installed rc3, last)

Same server, cable and client for every row; 3 runs of 30 s, report the median.
Record `mpstat -P ALL`, `/proc/softirqs`, temperature and `ethtool -S` before and
after. A number without its baseline is not a result.

| # | Path | Compare |
|---|---|---|
| P1 | LAN to LAN, LAN to router (iperf3, both directions, 1 and 8 streams) | v1.2.0 and rc3 |
| P2 | PPPoE upload and download, IPv4 and IPv6 | software flow offload; then HW NAT for upload |
| P3 | Wi-Fi 5 GHz and 2.4 GHz, both directions | `en7523_wed` 0 and 1 |
| P4 | ping under full upload and full download | idle ping; bufferbloat |
| P5 | 8 h mixed traffic | no counter in `gw040ns-validate` moves to FAIL |

**LAN pacing experiment.** The `airoha_all` tree caps the frame engine towards the
switch at 1 Gbit/s on EN7523 (commit 09aa90030) and measured, on a Genexis E650, no
switch drops any more and 5 to 10 times fewer retransmits for WAN to LAN. This
board was not measured, so the default is unchanged. To try it during P2
download, on this board only:

```sh
devmem 0x1fb50548 32              # note the old value
devmem 0x1fb50548 32 0x8009c402   # 2500 bytes per 20 us
```

Write the old value back, or reboot, to undo it. Keep it only if retransmits
drop and P1 LAN throughput does not.
