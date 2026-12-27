# Benchmark

## On the twin: work per packet

`tests/twin/pathcost.py` sends UDP from the LAN through NAT to the WAN and counts
what the kernel executes for it. This is **not throughput**: QEMU has no caches, no
bus delays and no DMA time. It is good for comparing two kernels, for finding work
that need not be done, and for nothing else.

- old: PPE test4 (045e3c7). new: this branch. Same QEMU for both, 2304 packets per line.
- each line is the median of 9 pieces, the table the median of 3 runs. None was lost.
- instructions are without spin locks, whose waiting depends on the load of the host.

| Path, UDP payload + 42 bytes | Instructions | Register reads | Register writes |
|---|---|---|---|
| NAT, 64, single | 23900 -> 23720 (-1 %) | 19.0 -> 9.2 | 17.9 -> 9.0 |
| NAT, 64, bursts of 32 | 7874 -> 7208 (-8 %) | 5.6 -> 1.4 | 5.2 -> 1.9 |
| NAT, 1042, single | 24520 -> 23720 (-3 %) | 18.1 -> 9.2 | 17.0 -> 9.0 |
| NAT, 1042, bursts of 32 | 8957 -> 7651 (-15 %) | 7.6 -> 1.0 | 7.0 -> 1.7 |
| flowtable, 64, single | 21040 -> 20100 (-4 %) | 18.5 -> 8.8 | 17.4 -> 9.0 |
| flowtable, 64, bursts of 32 | 7460 -> 6959 (-7 %) | 2.2 -> 1.0 | 2.1 -> 1.7 |
| flowtable, 1042, single | 21440 -> 20360 (-5 %) | 19.4 -> 9.2 | 18.3 -> 9.0 |
| flowtable, 1042, bursts of 32 | 8346 -> 7507 (-10 %) | 2.2 -> 1.5 | 2.1 -> 2.0 |

How far to trust it: instructions of single packets move by 1 to 3 % from run to run,
so the -1 % is nothing. In run 6 the flowtable lines with 1042 bytes were disturbed
in both kernels (52259 single for the old one, 39848 single and 11738 in bursts for the
new one); they are in the median. Register accesses in bursts depend on
how many packets fall into one interrupt (old, NAT 1042: 4.5 to 7.9), for single packets
they are steady. The copy of each packet is gone: `pskb_expand_head` and its `kmalloc`
do not appear any more, `memcpy` went from 309 to 64 instructions per packet of 1042 bytes.

What a register read costs on the EN7523 is not known here, which is why no speed-up is claimed.

## On the modem: dp2, 27.12.2026

Downloads started on the modem itself over GPON, HW NAT off. Not an A/B run, and no forwarding was measured.

| | |
|---|---|
| Received on eth1 | 455.6 MB in about 41 s, everything on the line, mean 89 Mbit/s |
| CPU, both cores, whole window | 42 % busy, the downloading processes included |
| Sent to the QDMA / dropped / ring full | 69 998 more packets than before the run / 0 / 0 |
| Interface errors, new drops | 0, 0 (7 drops from before the run) |
| Ping | 40 of 40, 28 ms mean |
| Kernel log, `gw040ns-validate` | clean, 13 PASS |

The mean is no maximum: the window is that of the ping, the downloads may have ended before.
Counters 63 minutes after boot: 333 955 packets and 400 OMCI frames were queued, 334 355
completed, so none was outstanding or lost. There were 333 866 doorbells, 489 fewer than frames:
bursts with one doorbell do occur on the modem, and all of their packets completed. The 7
drops are 7 packets without a GPON service (`tx_cls_miss`).

### One minute of load, 74 minutes after boot

Six downloads at once, again started on the modem itself, HW NAT off. One run, not an A/B run.

| | |
|---|---|
| Received on eth1, twelve windows of about 5 s | mean 231, highest 256, lowest 173 Mbit/s |
| CPU0 | 85 % busy, 52 % of its time in softirq |
| CPU1 | 89 % busy, 0 % softirq |
| Sent / outstanding / dropped / ring full | 282 893 / 0 / 0 / 0 |
| Doorbells | 282 281, 612 fewer than packets |
| Lowest available memory | 257.9 MB (272.7 MB before) |
| Ping under load | 60 of 60, 27.0 / 30.5 / 49.5 ms |
| Receive errors and drops, kernel log, `gw040ns-validate` | 0, clean, 13 PASS |

Both cores were nearly busy, so the CPU may have set the rate; the server and the line are
not excluded. All softirq work was on CPU0. Forwarded traffic has no TCP endpoint on the
modem and must be measured by itself before anything is moved to CPU1.

### Forwarding during a speed test of a client

HW NAT off, one window of 15 s, the client on Wi-Fi.

| | Idle | During the test |
|---|---|---|
| eth1 down / up | 0 / 0 Mbit/s | 312 / 57 Mbit/s |
| CPU0 busy, softirq | 4 %, 1 % | 60 %, 35 % |
| CPU1 busy, softirq | 5 %, 0 % | 61 %, 2 % |

The speed test of the client itself showed 434 Mbit/s down and 359 Mbit/s up. The line is
sold as 300 Mbit/s, so it is no measure of the most the modem can do. The radio band was not
noted, and it is assumed to be the same test as the window.

The window holds both the download and the upload phase, so the peaks of rate and load were
higher than these means. On average neither core was full and the load was even, although
the softirq work was not. This gives no reason to move work to CPU1; a sample per second
during the download phase would be needed to rule out a short peak on CPU0.

## On the modem: still to do

Needs a PC on LAN1, a server behind the WAN, and the permission of the owner to flash.
A is PPE test4, B is this branch, HW NAT off in both. Three runs of 60 s each, in the order A B B A.

| Measure | How |
|---|---|
| TCP throughput, both directions | `iperf3 -c SERVER -t 60 [-R] -P 4` |
| packets per second, loss, jitter | `iperf3 -u -b RATE -l 64`, highest rate with less than 0.1 % loss |
| latency idle and under load | `ping -i 0.05` during the runs, median and 99th percentile |
| CPU and interrupts | `/proc/stat`, `/proc/interrupts`, `/proc/softirqs` before and after |
| memory | `/proc/meminfo` before, during, after |
| stability | 24 h of mixed load, then `dmesg`, counters, GPON state O5 throughout |

Keep a patch only if B is better in one of them by more than the spread of A, and worse in none.

### Storm meter, on a PC that is connected to nothing but the modem

Never on a network in use. Three questions, each a few seconds:

1. `ethtool -d lan1`, the value at `0x7ffc`: which switch is it.
2. `STORM_TRIAL=1 gw040ns-storm set lan1 bc 1mbit`, then 2000 broadcast frames and 2000 to an unknown unicast
   address. Which of them is cut tells the bit order.
3. `ethtool -S lan1` before and after: which counter has the drops, if any.

## Bursts and memory pressure on the twin

| Test | Old driver (test4) | This branch | This branch, KASAN + lockdep |
|---|---|---|---|
| GPON: 18 burst patterns, full ring, 6 threads | packets left behind in 11 of 20 | none of 3.5 million | none, log clean |
| LAN: 7 patterns, full ring, 6 threads | left behind in 2 of 9 | none of 3.0 million | none, log clean |
| 25 rounds without memory for RX | ring dead, 1 of 1024 descriptors | whole again, no buffer twice | same, log clean |

"Left behind" means until somebody sends the next packet on that ring: a delay, or a loss for
whoever waits for that packet.

## Regressions on the twin

| What | Result |
|---|---|
| source tests | 27 of 27 |
| image tests: GPON, lifecycle, upgrades from 1.2.0, 1.2.1, rc2, rc3 and back, overlay, NAT flows, OMCI and PLOAM fuzzing, late write-back, wipe, WED module | 18 of 18 |
| HW NAT on a PPE port that works, does not answer reads, answers late or not at all, engine on at boot, mixed ports | 5 of 5 |
| HW NAT stays off after a reboot and after a power cut | 2 of 2 on the twin with patches 0001 to 0013; the test cannot run with 0014, where it waits for ever, with the old image too |
| empty RX ring | recovers; the old kernel does not |
| storm meter, 1000M and 100M | pass; with the class bits turned round it fails, as it must |

`late_wb` failed now and then with PPE test4 (safely, HW NAT stayed off). It passed here twice,
which does not show that it is fixed: nothing in this branch touches it.
