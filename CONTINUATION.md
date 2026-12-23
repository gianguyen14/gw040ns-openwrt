# Where v1.3.0 stands

Branch `feat/v1.3.0-hw-accel`. Read `GOAL.md` (target), `BACKLOG.md` (what is next),
`BLOCKERS.md`, `EVIDENCE.md`, `HANDOFF.md`, `docs/V1.3.0-CHECKLIST.md` (every item).

Images are not in the repository; rc3 is a GitHub prerelease, tag `v1.3.0-rc3-gw040ns`. rc1 is commit `c9d4f96`; its HW NAT must not be used (see `EVIDENCE.md`). rc2 is
`d11b870`, confirmed by the twin side. Current: rc3, commit `5b3cf5d`,
confirmed by the twin side, `docs/RELEASE-v1.3.0-rc3.md`. If the run C1 to C7 (checklist, "Stable gate")
passes on a board, the same files become v1.3.0, without a new build. Next to it the
v1.2.1 candidate, branch `fix/v1.2-overlay-persistence`: only the fixes for lost settings.

## Reproduce

```sh
for t in tests/test_*.sh; do bash $t || echo "FAILED $t"; done
python3 tests/fuzz_ppe_gate.py; python3 tests/model_ppe_gate.py
scripts/build-private.sh -d DL -w DIR_A                     # clean build; -c OUT_A compares a second one
LINUX_SRC=.../linux-6.18.54 bash tests/test_patch_series.sh  # patches on the built tree
python3 tests/twin/hil_late_wb.py --qemu QEMU --kernel Image --dtb DTB --expect new
python3 tests/twin/hil_flow.py --qemu QEMU --kernel Image --dtb DTB          # needs qemu-ppe-learn.patch
python3 tests/twin/hil_gpon_flow.py ... --olt olt_sim.py --nand NAND          # full image in slot B
python3 tests/twin/hil_sysupgrade.py --qemu QEMU --nand NAND --old A.bin --new B.bin
python3 tests/twin/hil_lifecycle.py, hil_omci_fuzz.py [--ploam]                # best on a KASAN or lockdep kernel
python3 -I scripts/re/emu-whnat.py mt_whnat.ko             # own stock firmware
```

`Image` and `DTB` are the `kernel@1` (LZMA) and `fdt@1` parts of the RAM-boot FIT.

## Blocked on hardware

v1.3.0 as a stable release: C1 to C7 in `docs/V1.3.0-CHECKLIST.md`. HW NAT, WED and NPU, which do not
block it: `docs/SILICON-SESSION-RUNBOOK.md`.

## Next without hardware

`BACKLOG.md`, from the top.

## Rules that do not change

HW NAT and WED off by default and after every boot; no merge to main and
no stable label before C1 to C7 passed on a board (then without asking again); vendor
binaries, dumps, serial numbers and calibration never enter the repository.
