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
