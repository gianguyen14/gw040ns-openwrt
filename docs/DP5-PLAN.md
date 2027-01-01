# DP5: what an outside review proposed, checked against v1.3.0

Compared with the driver sources of v1.3.0 and the named commits of
[airoha_kernel](https://github.com/Sirherobrine23/airoha_kernel). Nothing here has run on a modem.

| Proposal | Found in v1.3.0 | Decision |
|---|---|---|
| PSE reservations (`2e451b23`) | **true.** 36 queues get 64 pages each, 2304 of a pool of 1280, and the low shared threshold is written as 0 | `954-01`, needs a comparison on a modem |
| QDMA1 flow control (`05678ca8`) | **only with the test switch `txfc`**, which is off and which the firewall option does not use. The mapping after reset is left alone otherwise | `954-02`: `txfc` no longer touches the WAN side |
| Drop bits not put back exactly | no effect: the driver sets both at the start, so both on is what was found | put back what was read, in `954-02` |
| Congestion thresholds of the WAN | not set by the driver, values of the chip not known | read first |
| Forward descriptors in DRAM (`ee7da07c`) | true, v1.3.0 sets the SRAM mode. HW NAT ran with it on a modem | read first, then a comparison of its own |
| Multicast only on the LAN side (`ee7da07c`) | true, set on both | with the descriptors |
| Accounting bits (`5ba3edf2`) | true, packets of the CPU count in group 0 | counters only, no speed |
| CPU frequency (`1551e953`) | no driver. Whether the chip runs below its limit is not known | read first |
| Thermal calibration (`8649e407`) | the driver of v1.3.0 already reads the revision, the package and the eFuse, and falls back when it is not valid | nothing to do |
| RPS and IRQ placement | measured before on this board | not again |
| Wi-Fi uploads past the CPU | the CPU still forwards them. The code named in the review refuses to run together with the WED | later, separate work |
| 512 flows in SRAM | off on purpose, the access port failed on a modem | not now |

`scripts/fe-read` reads the values marked "read first" on a running v1.3.0, without a new image.
It changes no setting.
