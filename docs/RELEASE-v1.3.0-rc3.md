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

IMAGES

## Offline results

RESULTS

## Reproducibility

REPRO

## Before anyone calls this stable

The run C1 to C7 in `docs/V1.3.0-CHECKLIST.md` (about half an hour, no lab equipment). HW NAT, WED and
NPU are not part of it: they stay experimental and off, `docs/SILICON-SESSION-RUNBOOK.md` is for them.

Known limits: H-01 (what the PPE does after a stop is not known, only
contained), GPON to LAN and IPv6 stay on the CPU, WED and NPU have never run on a board.

Installing and going back: `docs/installation-and-rollback.md`. Licences: `docs/LICENSING.md`.
