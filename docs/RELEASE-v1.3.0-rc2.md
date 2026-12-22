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

Built from commit `d11b87037ae7` (OpenWrt `9b95be917b28`, Linux 6.18.54), clean, with
`scripts/build-private.sh`. Not in the repository and not published; `BUILDINFO`, the
configurations and the patches are in the package next to the images.

| File | SHA-256 |
|---|---|
| `...-squashfs-sysupgrade.bin` (15,728,924 B) | `507512519d3078dd74d8a951ecc2e2776969e5f5e6a49bf16d10299b1e06e9b8` |
| `...-initramfs-kernel.bin`, RAM boot (9,914,523 B) | `2aa7cc65ca7db55296edad6da2431f41daf7f46497218df5646b43204a126c11` |
| `....manifest` | `0c03ae9fa5a0310283c5369e004afb7ea810b6726c82037aad223b7c03b5e7b6` |

Two builds of the same commit never have the same hash: OpenWrt makes a new signing key
for each build tree and puts it into the image. See "Reproducibility".

## Offline results

No row here is a hardware result.

| Test | On | Result |
|---|---|---|
| HDR2, CRC, FIT hashes, stock partitions read-only (RAM boot: all ten) | both images | pass |
| Kernel end below the loader at 0x81800000 | sysupgrade / RAM boot | 9.42 / 3.42 MiB to spare |
| `hil_flow.py`: NAT, churn, late writes | both images; NAT with one port on RAM boot | pass |
| `hil_gpon_flow.py`: VLAN and PPPoE upload in the PPE, leaving O5, coming back | sysupgrade | pass |
| `hil_late_wb.py --expect new`, nine engine profiles (busy, silent, timeout) | RAM boot | pass |
| `hil_overlay.py`: reboot, erased block, lost state, ECC error | sysupgrade | settings kept |
| `hil_sysupgrade.py`: v1.2.0 to rc2, rc2 to rc2 | sysupgrade | settings kept over two boots, nothing written outside slot B |
| `hil_sysupgrade.py`: rc2 to rc2 with `-n`; rc2 back to v1.2.0 | sysupgrade | defaults back; v1.2.0 comes up (it resets some settings, see the changelog) |
| `hil_wed.py`: 200 rounds of the WED driver in the kernel, stand-in for mt7915e | sysupgrade | pass, no memory lost |
| `hil_lifecycle.py` as of that commit: Wi-Fi driver unloaded and loaded, network restarted | sysupgrade | pass. With the ONU in O5 the GPON driver does not come back after it was unloaded (fixed after rc2, `950-50`); nothing unloads it in normal use |
| `hil_flow.py`, GPON, overlay, rc2 to rc2, WED and life cycle with lockdep, DMA and object debugging | debug build of the same source | no report about a driver of this port (`EVIDENCE.md`) |
| Source tests, fuzzers, patch round trip | commit | pass |

## Reproducibility

The same source was built on a second machine, a GitHub runner, in a directory of the same
name (commit `0c35dfc`, which differs from rc2 in tests and the workflow only).

| | Identical |
|---|---|
| Root file system of the sysupgrade image | 1168 of 1174 files, all kernel modules included |
| Root file system of the RAM-boot image | 962 of 965 files |
| OpenWrt and feed revisions, build configuration, manifest | yes |
| Kernel configuration | all but the version of the Rust compiler found on the host (not used) and the user ID of the builder |

The files that differ:

- `public-key.pem` and the two files of the package database: OpenWrt makes a signing key for
  each build tree.
- `hostapd_cli`: two variants of hostapd made the same package, and the last one won. The
  configuration after rc2 builds only one.
- `libtlvf`, `libbtlvf` (prplMesh): the same in every build on one machine. Their
  generator reads its input in the order of the host's file system, which is the likely
  reason.

`iperf3`, `libiperf` and `libelf` also depend on the name of the build directory.

## Before anyone calls this stable

`docs/SILICON-SESSION-RUNBOOK.md` S0 to S3, the HW rows of `docs/V1.3.0-CHECKLIST.md`,
and the approval of the owner. Known limits: H-01 (what the PPE does after a stop is
not known, only contained), GPON to LAN and IPv6 stay on the CPU, WED and NPU have
never run on a board.

Installing, going back to v1.2.0 or stock: `docs/installation-and-rollback.md`. An
upgrade is refused while the overlay is in RAM; `/etc/config` is kept otherwise.
