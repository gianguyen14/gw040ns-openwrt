# v1.3.0-rc4

Prerelease. This image has **not run on a modem** yet. Its kernel sources are those of dp4.5.1, which
did, with Wi-Fi clients only. The latest stable version is v1.2.0. If C1 to C7 of
`V1.3.0-CHECKLIST.md` pass, these files become v1.3.0 without a new build.

Built from `0aa25daab47c4c004423ed12fc65357112ba67ebfb78f76c6e6c5b9c85ebd889`.
Sysupgrade image, 15728924 bytes, SHA-256 `6d51123e1591f9fc5fc7f233781fc9902437ab0b0f1d16f9b5c65812befadf55`.

## Changes since dp4.5.1

- "Hardware flow offloading" on the firewall page switches HW NAT, WED and NPU on and off, and they
  come back after a boot. Off in a new firmware. WED and NPU need the vendor's two firmware files,
  which are not included.
- GPON could stay off after a boot: the guard asked for the laser state a second time, and the file reads
  as empty while the sensors are being read. In every release since v1.2.0, seen in the source, not on a modem.
- `gw040ns-accel` makes one change at a time. A "disable" could be overtaken by an "enable" that
  had begun before it.
- All security fixes of v1.2.1-security1 are in, as in dp4.5.1.

## Tests, none of them on hardware

- 34 source tests.
- 41 tests of this image on the QEMU twin. 39 passed in the first run. `switch` passed when it ran
  again with less load. `laser` counted a request that was granted just before the shutdown; the
  pin itself was never released. The test now looks in the right order, passed 10 of 10 shutdowns, and a
  pin released on purpose is caught.
- Ten tests on a kernel with KASAN, UBSAN, lockdep and DMA checks (an image two script fixes older): no
  report of the kernel. Two of them did not pass there: that kernel has no MT7916 driver to load again, and
  `hil_ppe_fault.py` missed 2 of 30 answers twice before the fault was made, both times next to other
  work on the same computer. Alone it had 90 of 90. The cause is not proven.
- shellcheck on 51 scripts; sparse and `gcc -fanalyzer` on the Ethernet, WED, NPU and GPON drivers, sparse also
  on switch, SPI NAND and JFFS2. No defect found in the C code.

## Known limits

- STP and `gw040ns-storm` do not stop a cable loop between LAN ports on the chip.
  `scripts/loop-guard.sh` does, in software.
- The twin has no MT7916 and no NPU firmware. WED and NPU together ran on one modem only.
- HW NAT for wired clients, IPv6 in hardware and a power cut during an upgrade have not been tried on a modem.
