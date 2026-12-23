# Goal

OpenWrt v1.3.0 for the VNPT iGate GW040-NS (EN7523, MT7916, EN7571) that can be
called stable: GPON, Ethernet, Wi-Fi and NAND at least as good as v1.2.0, plus
hardware NAT and Wi-Fi offload, each of them only where it is proven safe.

It is reached when

1. every row of `docs/V1.3.0-CHECKLIST.md` is done, or marked "later" with a reason;
2. the stable core passed its short run on a real unit (checklist, "Stable gate"), with the evidence kept; HW NAT, WED and NPU may stay experimental and off;
3. two independent clean builds give the same images;
4. the owner of the repository has approved the release (given in advance on 2026-12-23).

Fixed limits: offloads are off by default and after every boot until they pass on
hardware; anything unproven stops the engine instead of going on; no write to the
bootloader, slot A, calibration or GPON identity; no vendor binaries or private data
in the repository; simulation is never presented as a hardware result.

Not a goal for v1.3.0: GPON to LAN in hardware, IPv6 in the PPE, overclocking.
