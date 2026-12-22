# JFFS2 or UBI for the settings

Decision for v1.3.0: **stay with JFFS2** in the OpenWrt slot. Look at UBI again for the
release after it.

| | JFFS2 now | UBI in the 30 MiB slot | One 44 MiB UBI, smaller recovery slot |
|---|---|---|---|
| Room for settings and packages | 15 MiB raw, compressed | 8.5 MiB (UBIFS, `df`) | 21 MiB (UBIFS, `df`) |
| Boot loader and slot A | unchanged | kernel at the same place, slot A unchanged | the two equal slots of the stock layout are gone |
| Bad blocks, wear | JFFS2 in its partition only; kernel and root file system have no spare blocks | UBI for root file system and settings | same |
| Upgrade from v1.2.0 | keeps the settings, tested in the twin (`hil_sysupgrade.py`) | needs a new image layout, a converting upgrade and a way back | same, and a change of the partition table |
| Evidence | rc2 in the twin: reboot, power cut, ECC error, upgrade | prototype in the twin: power cut, reboot | prototype in the twin |

Sizes of the UBI variants were measured with Linux 6.18.54 on the twin, 11 MiB root file
system, 20 blocks kept for bad ones.

Why not now:

- The loss of settings had causes that are found and fixed (`EVIDENCE.md`): the clean
  marker in ECC-protected spare bytes, the overlay guard, an overlay taken for empty and
  the first-boot script. None of them is an argument against JFFS2 as such.
- In the same slot UBI costs almost half of the space. The third variant gives up
  the stock layout and with it the way back to the stock firmware that every unit has.
- A converting upgrade can lose the settings itself. It has to prove more than
  the format it replaces, and on hardware.

What would change this: read errors or worn blocks in the kernel or root file system
partition of a real unit (the ECC counters `gw040ns-silicon` records), or settings lost
with rc2 on hardware.
