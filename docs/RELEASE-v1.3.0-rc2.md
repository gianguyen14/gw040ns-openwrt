# v1.3.0-rc2

Release candidate, **not released and not run on hardware**. Everything new is off by
default; with the defaults the data path is the one of v1.2.0. Do not use the HW NAT
of rc1: see "Why rc2".

## Why rc2

The QEMU twin learned to offer FOE slots to the driver, so real connections could be
bound for the first time. That showed two defects of rc1 that no earlier test could
reach, and both only matter with HW NAT switched on:

1. After a firewall reload the PPE went on forwarding connections the new rules
   forbid. nftables unbinds the driver before it removes its flows.
2. No flow towards GPON was ever bound. The driver looked its GPON port up with the
   wrong index.

The rest is in `CHANGELOG.md`.

## Images

IMAGES

## Offline results

RESULTS

## Before anyone calls this stable

`docs/SILICON-SESSION-RUNBOOK.md` S0 to S3, the HW rows of `docs/V1.3.0-CHECKLIST.md`,
and the approval of the owner. Known limits: H-01 (what the PPE does after a stop is
not known, only contained), GPON to LAN and IPv6 stay on the CPU, WED and NPU have
never run on a board.

Installing, going back to v1.2.0 or stock: `docs/installation-and-rollback.md`. An
upgrade is refused while the overlay is in RAM; `/etc/config` is kept otherwise.
