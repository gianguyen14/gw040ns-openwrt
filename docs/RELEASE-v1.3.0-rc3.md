# v1.3.0-rc3

Prerelease, **not run on hardware**. HW NAT, WED and NPU are off by default and after every
boot. The latest stable version is v1.2.0. If the hardware run below passes, these files become
v1.3.0 without a new build.

## What is new since v1.2.0

- Settings survive reboots, power cuts and upgrades on the W25N01KV flash (v1.2.0 can lose
  them, seen on a real unit as `jffs2: cannot read OOB ... error -74`).
- GPON comes back to O5 after a short signal loss, and after the driver was loaded again.
- An upgrade no longer resets the OLT profile and other settings, and is refused while the
  settings are only in RAM.
- Experimental, off, only for tests with a serial console: HW NAT for IPv4 LAN to GPON, Wi-Fi
  transmit through the WED, Wi-Fi receive through the NPU (needs the vendor firmware of your
  own unit, which is not included).

## Changes since rc2

rc2 (commit `d11b870`) passed an independent run on the twin side: three cold boots with a
changed setting, GPON, OMCI, PPPoE, emergency stop, RAM boot. No firmware defect was found.
rc3 is rc2 with these fixes, all found by tests and debug kernels after rc2:

| Fix | Who is affected |
|---|---|
| `963` A block marked bad while the system runs counts as good until the next boot | every NAND user, one block in sixteen |
| `950-50` No GPON until a reboot after the driver was unloaded and loaded | only who does that |
| `950-51` GPON stuck in O2 after a burst of PLOAM messages during a restart | not known if the hardware can get there |
| Image check before an upgrade with `crc32` instead of `gzip` | faster, same check |
| NPU driver: command numbers of the firmware instead of the GPL enum, TX ring 6 left to the NPU | only with the NPU enabled by hand |
| WED: MT7916 setup and station numbers for a WED version 1 | only with the WED enabled by hand |
| `gw040ns-omci-autoseed`, opt-in helper from the main branch | who calls it |
| `gw040ns-validate` in the image was the one of v1.2.0; now it also checks that settings are on flash and the kernel log | everyone |
| One hostapd variant in the build | `hostapd_cli` was from either |

What changed since v1.2.0, and why rc1 must not be used: `CHANGELOG.md` and
`docs/RELEASE-v1.3.0-rc2.md`.

## Images

Built from commit `5b3cf5d2e7fa` (OpenWrt `9b95be917b28`, Linux 6.18.54), clean, with
`scripts/build-private.sh`. `BUILDINFO`, the configurations, the patches and the licence of the Wi-Fi
firmware are next to the images.

| File | SHA-256 |
|---|---|
| `...-squashfs-sysupgrade.bin` (15,728,924 B) | `84b55093ec9e851bbe2f96dd3c9b667b5e052eeb68d133dba8452fe2dde7e371` |
| `...-initramfs-kernel.bin`, RAM boot (9,915,379 B) | `ddba76284b88e2f36eb19d16bdb49795c9223923224c7ef4189eff3650bd8d81` |
| `....manifest` | `0c03ae9fa5a0310283c5369e004afb7ea810b6726c82037aad223b7c03b5e7b6` |

## Offline results

No row here is a hardware result. "Twin" is the QEMU model of the board.

| Test | On | Result |
|---|---|---|
| HDR2, CRC, FIT hashes, stock partitions read-only (RAM boot: all ten) | both images | pass |
| Kernel end below the loader at 0x81800000 | sysupgrade / RAM boot | 9.42 / 3.42 MiB to spare |
| Kernel modules and their dependencies | sysupgrade | 115 modules, none missing; same packages as rc2 |
| `hil_validate.py`: `gw040ns-validate` in O5, everything at its default | sysupgrade | PASS=12 WARN=1 FAIL=0. The warning is the optics, which the twin has no values for |
| `hil_overlay.py`: reboot, erased block, lost state, ECC error | sysupgrade | settings kept |
| `hil_sysupgrade.py`: from v1.2.0, the v1.2.1 candidate, rc2 and rc3 | sysupgrade | settings kept over two boots, nothing written outside slot B |
| `hil_sysupgrade.py`: with `-n`; back to v1.2.0 | sysupgrade | defaults back; v1.2.0 comes up (it resets some settings, see the changelog) |
| `hil_lifecycle.py`: short signal loss, GPON and Wi-Fi drivers loaded again, WAN down and up, network restarted | sysupgrade | back in O5 each time |
| `hil_omci_fuzz.py`: 3,000 OMCI and 500 PLOAM messages, broken or hostile | sysupgrade | back in O5, kernel log clean |
| `hil_flow.py`, `hil_gpon_flow.py`, `hil_late_wb.py` (HW NAT, switched on for the test) | both images | pass |
| `hil_wed.py`, 200 rounds, stand-in for mt7915e | sysupgrade | pass, no memory lost |
| Controls that have to fail | rc1: HW NAT, settings on NAND; rc2: PLOAM, GPON driver loaded again | all fail |
| Independent run of the same files on the twin side: three cold boots, upgrades, a damaged image, GPON, OMCI, PPPoE, emergency stop, Popup, controls | both images | 7 of 7 points pass, no defect found |
| Source tests, fuzzers, patch round trip | commit | pass |

## Reproducibility

The same commit was built on a second machine, a GitHub runner, in a directory of the same name. The result
came after the release.

| | Identical |
|---|---|
| Root file system of the sysupgrade image | 1170 of 1175 files, all kernel modules included |
| Root file system of the RAM-boot image | 963 of 966 files |
| OpenWrt and feed revisions, build configuration, manifest | yes |
| Kernel configuration | all but the entries for the Rust compiler found on the host (not used) and the user ID of the builder |

The files that differ are `public-key.pem` and the two files of the package database (OpenWrt makes a new
signing key for each build tree, so the image hashes always differ), and `libtlvf` and `libbtlvf`, see
`docs/RELEASE-v1.3.0-rc2.md`. To compare a build of your own:
`scripts/build-private.sh -c`, with the lists of file hashes in the `build-evidence` archive of the release.

## Before anyone calls this stable

The run C1 to C7 in `docs/V1.3.0-CHECKLIST.md` (about half an hour, no lab equipment). HW NAT, WED and
NPU are not part of it: they stay experimental and off, `docs/SILICON-SESSION-RUNBOOK.md` is for them.

Known limits: H-01 (what the PPE does after a stop is not known, only
contained), GPON to LAN and IPv6 stay on the CPU, WED and NPU have never run on a board.

Installing and going back: `docs/installation-and-rollback.md`. Licences: `docs/LICENSING.md`.
