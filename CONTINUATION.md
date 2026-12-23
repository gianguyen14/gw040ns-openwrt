# Where v1.3.0 stands

Branch `feat/v1.3.0-hw-accel`. Read `GOAL.md` (target), `BACKLOG.md` (what is next),
`BLOCKERS.md`, `EVIDENCE.md`, `HANDOFF.md`, `docs/V1.3.0-CHECKLIST.md` (every item).

Images are not in the repository: `releases/gw040-ns-v1.3.0-rc*-UNPUBLISHED` next to
it. rc1 is commit `c9d4f96`; its HW NAT must not be used (see `EVIDENCE.md`). rc2 is
`d11b870`, confirmed by the twin side. Current: rc3, `docs/RELEASE-v1.3.0-rc3.md`. If the hardware run
passes, the same files become v1.3.0, without a new build. Next to it the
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

Everything marked HW in the checklist. One session: `docs/SILICON-SESSION-RUNBOOK.md`.

## Next without hardware

`BACKLOG.md`, from the top.

## Rules that do not change

HW NAT and WED off by default and after every boot; no publishing, no merge to
main, no stable label before the hardware runs and the owner's approval; vendor
binaries, dumps, serial numbers and calibration never enter the repository.
