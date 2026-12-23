# v1.3.0-rc3

Release candidate, **not released and not run on hardware**. Everything new is off by
default (HW NAT, WED, NPU); with the defaults the data path is the one of v1.2.0.

rc2 (commit `d11b870`) passed an independent run on the twin side: three cold boots with a
changed setting, GPON, OMCI, PPPoE, emergency stop, RAM boot. No firmware defect was found.
rc3 is rc2 with these fixes, all found by tests and debug kernels after rc2:

| Fix | Who is affected |
|---|---|
| `963` A block marked bad while the system runs counts as good until the next boot | every NAND user, one block in sixteen |
| `950-50` No GPON until a reboot after the driver was unloaded and loaded | only who does that |
| `950-51` GPON stuck in O2 after a burst of PLOAM messages during a restart | not known if the hardware can get there |
| Image check before an upgrade with `crc32` instead of `gzip` | faster, same check |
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

`docs/SILICON-SESSION-RUNBOOK.md` S0 to S3, the HW rows of `docs/V1.3.0-CHECKLIST.md`, and the
approval of the owner. Known limits: H-01 (what the PPE does after a stop is not known, only
contained), GPON to LAN and IPv6 stay on the CPU, WED and NPU have never run on a board.

Installing and going back: `docs/installation-and-rollback.md`.
