# DP5: what an outside review proposed, checked against v1.3.0

Compared with the driver sources of v1.3.0 and the named commits of
[airoha_kernel](https://github.com/Sirherobrine23/airoha_kernel). Nothing here has run on a modem.

| Proposal | Found in v1.3.0 | Decision |
|---|---|---|
| PSE reservations (`2e451b23`) | **true.** 36 queues get 64 pages each, 2304 of a pool of 1280, and the low shared threshold is written as 0 | `954-01`, needs a comparison on a modem |
| QDMA1 flow control (`05678ca8`) | **only with the test switch `txfc`**, which is off and which the firewall option does not use. The mapping after reset is left alone otherwise | `954-02`: `txfc` no longer touches the WAN side |
| Drop bits not put back exactly | no effect: the driver sets both at the start, so both on is what was found | put back what was read, in `954-02` |
| Congestion thresholds of the WAN | the chip already has the dynamic drop on, with the same triggers and 250 us as the commit sets (`0xe00700fa` in the log of a modem). Only the limits differ | compare later, small |
| Forward descriptors in DRAM (`ee7da07c`) | true, v1.3.0 sets the SRAM mode. HW NAT ran with it on a modem | read first, then a comparison of its own |
| Multicast only on the LAN side (`ee7da07c`) | true, set on both | with the descriptors |
| Accounting bits (`5ba3edf2`) | true, packets of the CPU count in group 0 | counters only, no speed |
| CPU frequency (`1551e953`) | no driver. The package number of one modem (`0x0203e80e`, 14) is EN7529CT in the table of that commit, limit 1.0 GHz. So nothing above 1.0 GHz; whether it runs at that is not known | read first |
| Thermal calibration (`8649e407`) | the driver of v1.3.0 already reads the revision, the package and the eFuse, and falls back when it is not valid | nothing to do |
| RPS and IRQ placement | measured before on this board | not again |
| Wi-Fi uploads past the CPU | the CPU still forwards them: with all three on, 63 downloads were bound and 0 uploads. The code named in the review refuses to run together with the WED. The EX530v does it with both, see below | DP5.3, the largest gain left for Wi-Fi |
| 512 flows in SRAM | off on purpose, the access port failed on a modem | not now |

`scripts/fe-read` reads the values marked "read first" on a running v1.3.0, without a new image.
It writes no register. It does load a kernel module for a moment, which always has some risk.

## Order

1. Measure with `fe-read`, then `954-01` in an image of its own against v1.3.0, same test, same place.
2. Wi-Fi uploads: NPU, ring 6 of QDMA0, PPE, GPON, with GEM port, T-CONT, VLAN and PPPoE. O5 must not suffer.
3. IPv6 in hardware, tried on a modem.
4. Mesh with the NPU on and off.
5. CPU frequency, only if the CPU runs below 1.0 GHz.
6. Quick setup, UPnP, DDNS.

None of the patches counts as an improvement before a comparison on a modem shows one.

## From a second review: NPU receive and mesh

- AlphaWRT switched NPU receive off on the GN630V: 2300 frames a second at most, a mesh link at 25 to
  30 Mbit/s instead of 380 to 510. Their release of that day (0.7.0) had also changed to the open
  firmware (OpenNPU). Whether that firmware is the reason is not stated.
- The GW040-NS runs the vendor's firmware. One modem received 39894 frames in 3 s, 13300 a second, so
  that limit is not there. **Mesh over the NPU was never measured.** Measure it with the NPU on and off
  before the NPU is called safe for mesh nodes.
- [EX530v](https://github.com/laserbirdx/tplink-ex530v-openwrt) (EN7523, MT7916): the NPU sends received frames through TX ring 6 of QDMA0 into the PPE,
  with the WED on for the other direction. About 58 MB/s up at 6 % CPU, by its author, with OpenNPU
  and an Ethernet WAN. GPON needs the GEM port and T-CONT in the entry as well. v1.3.0 already keeps ring 6 free for the NPU.

## Measured on a modem, 2027-01-01

v1.3.0 in software (HW NAT, WED and NPU off), `fe-read` around one speed test over 5 GHz Wi-Fi,
530 MB down and 228 MB up in a window of 45 s.

| Question | Answer |
|---|---|
| Does anything drop? | No. No drop counter of eth0, eth1, the Wi-Fi or the softnet moved. The interrupt bit for an empty PSE pool was not set |
| QDMA1 flow control | 1:1 already (`0x40` to `0x47`). Nothing to restore in the normal setup |
| Congestion control of both QDMAs | dynamic drop is on, set by the chip |
| Forward descriptors | the SRAM bit reads 0 although the driver writes 1, so the chip does not keep it. That part of `ee7da07c` would most likely change nothing |
| CPU | 950 MHz by the PLL, 949 MHz by a timed loop, limit 1000 MHz. At most 5 % to gain |
| Load | 55 % over both cores, 6.4 ticks for each MB |

So `954-01` corrects a wrong setting, but there is no drop it could take away in this test. No image of its
own; it goes into the next one. CPU frequency is off the list for speed. Next: the same test with
the three engines on. Ticks for each MB is the number to compare, and the upload speed.

Same test a little later with the firewall option on. The NPU had already been used since the last boot,
so it was HW NAT only, as designed: 57 downloads bound, 0 uploads, no fault, no drops. PPPoE saw 58 kB of
the 515 MB that came down, so the PPE did forward them. The load stayed: 54 %, 6.7 ticks for each MB.
**HW NAT alone saves nothing for Wi-Fi clients here**; the time goes into handing the frames to the Wi-Fi chip.
One run each. With WED and NPU: not measured yet, needs a restart.

## The tick of the firewall page, and the NPU that starts once

Taking the tick away used to load the Wi-Fi driver again without WED and NPU. The driver starts the NPU
only once after a boot, so a second tick gave HW NAT only. Now WED and NPU stay with the Wi-Fi when the tick
goes, if both bands were heard through the NPU, and only HW NAT stops. `gw040ns-accel disable`
still takes everything out. A missing line of the optical alarms is read again before HW NAT is refused.

MODEL-TESTED: tick, away, tick, away with a stand-in for the status of the NPU. Not tried on a modem.

Open:
- The option changed several times within seconds can end in software although the tick was set last
  (seen on the twin in 2 of 3 runs, "firewall reload failed" in the log). The reason is not known. The test that should
  have caught it had switched the service off before, so it proved nothing for v1.3.0.
- On the twin HW NAT did not come back in time after `disable` with an NPU firmware that does not start.
- After `disable`, a crash of the NPU or a reload of the Wi-Fi driver a restart is still needed. To lift that the driver has to
  reset the NPU for real; EN7523 has a reset line for it, not tried.

### v1.3.0: the tick does not start HW NAT when the NPU firmware is there

Seen on a modem on 2027-01-01. WED and NPU started, the next step waited for a lock that the writer of the
NPU log kept for almost five minutes, and gave up after four: everything goes back to software, and
the NPU is used up for that boot. Without the NPU firmware nothing of this happens. Fixed in the branch and in the live patch;
`tests/test_accel_preflight.sh` fails with the old script. Confirmed on the modem: with the patch the tick started all three.

### All three on, same modem, one run

| Best 3 s | Software | HW NAT, WED, NPU |
|---|---|---|
| Down | 494 Mbit/s, 80 % CPU | 582 Mbit/s, 71 % CPU |
| Up | 219 Mbit/s, 63 % CPU | 281 Mbit/s, 85 % CPU |
| Nothing going on | 8 to 10 % CPU | 24 to 31 % CPU |

9 % of the bytes that came down went through PPPoE in Linux, the rest was forwarded by the PPE. Uploads are not: they
cost as much CPU for each Mbit/s as before. No drops, no fault. The run began within the five minutes in which the NPU log is
written every second, so the CPU numbers of the right column are probably too high. To be repeated after that.

Second run, 7 minutes at most after the first: 600 Mbit/s down at 58 %, 266 up at 83 %, 21 to 29 % with
nothing going on. 3.0 ticks of CPU for each MB against 6.4 in software, 3 % of the bytes that came down went through PPPoE in Linux.
One upload was bound. What keeps the CPU at 21 to 29 % is not known yet.

Found with `top` on the modem: nothing big runs, but 14 to 20 processes start each second. The watcher of HW NAT started 30
for each look, every 2 s, and `loop-guard.sh` about 18 each second. Both now read the files in the shell (0 for the watcher).
Something also asks for `phy0-ap0`, a name that is gone after the Wi-Fi driver was loaded again; usteer is suspected.
Effect on the CPU: to be measured on the modem.
