# v1.3.0

The files of v1.3.0-rc4, not built again. Built from `0aa25daab47c4c004423ed12fc65357112ba67ebfb78f76c6e6c5b9c85ebd889`.
Sysupgrade image, 15728924 bytes, SHA-256 `6d51123e1591f9fc5fc7f233781fc9902437ab0b0f1d16f9b5c65812befadf55`.

## Since v1.2.0

- Security fixes of OpenWrt, among them `uhttpd` (CVSS 9.8). v1.2.0 does not have them.
- Settings could be lost on the W25N01KV flash (`jffs2: cannot read OOB ... error -74`). Fixed.
- GPON comes back to O5 after a short loss of signal, and no longer stays off when the laser state is busy
  at the moment it is asked for.
- An upgrade keeps the OLT profile, and is refused while the settings are only in RAM.
- "Hardware flow offloading" on the firewall page switches HW NAT, WED and NPU on. Off by default,
  off again after an upgrade, experimental. WED and NPU need two firmware files of the vendor, which are not included.

## Seen on a modem

One GW040-NS, one OLT, upgraded from dp4.5.1 with its settings: O5, OMCI, no dropped frames, settings on
flash, clean kernel log, `gw040ns-validate` PASS=13 WARN=0 FAIL=0. Hardware acceleration was off.
HW NAT, WED and NPU ran together on the same modem with dp4.5.1, switched on by a script.

## Nobody has tried on a modem

- the upgrade from v1.2.0 to this image, and the way back to the stock firmware from it
- the plug pulled while it runs, or during an upgrade
- the fibre pulled and plugged in again
- a speed test of this image, and a long run
- the firewall option switching the acceleration on
- HW NAT for wired clients, IPv6 in hardware

Most of this passed on the QEMU model of the board. That says nothing about the real flash, optics or Wi-Fi.
Tests and their failures: `RELEASE-v1.3.0-rc4.md`.

## Known limits

- STP and `gw040ns-storm` do not stop a cable loop between LAN ports. `scripts/loop-guard.sh` does, in software.
- Once stopped, the NPU starts again only after a reboot. Until then it is HW NAT only.
