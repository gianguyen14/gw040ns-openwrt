# Where v1.3.0 stands

Branch `feat/v1.3.0-hw-accel`. RC images: `releases/gw040-ns-v1.3.0-rc1-UNPUBLISHED`
next to the repository (not in it), built from commit `c9d4f96`. Hashes and results:
`docs/RELEASE-v1.3.0-rc1.md`. State of every item: `docs/V1.3.0-CHECKLIST.md`.

## Reproduce

```sh
for t in tests/test_*.sh; do bash $t || echo "FAILED $t"; done
python3 tests/fuzz_ppe_gate.py; python3 tests/model_ppe_gate.py
FORCE_UNSAFE_CONFIGURE=1 scripts/build.sh OPENWRT OUT      # as root; after apply-overlay.sh
LINUX_SRC=.../linux-6.18.54 bash tests/test_patch_series.sh  # patches on the built tree
python3 tests/twin/hil_late_wb.py --qemu QEMU --kernel Image --dtb DTB --expect new
python3 -I scripts/re/emu-whnat.py mt_whnat.ko             # own stock firmware
```

`Image` and `DTB` are the `kernel@1` (LZMA) and `fdt@1` parts of the RAM-boot FIT.

## Blocked on hardware

Everything marked HW in the checklist. One session: `docs/SILICON-SESSION-RUNBOOK.md`.

## Next without hardware

1. Twin: a flow that really binds (learned UNBIND slot, hash in the RX descriptor),
   to run 950-42 with the real driver. Asked for in `docs/twin-handoff.md` §12.
2. Twin: boot the rc1 sysupgrade image from NAND with the overlay and an ECC error.
3. GPON to LAN in hardware (H-08): needs the ingress GEM check that the
   `airoha_all` tree added (5efc3e03b); do not start before upload works on silicon.
4. NPU command payloads: the firmware uses vendor opcodes, a disassembler that knows
   them is needed first.
5. Hardware LRO on EN7523 (`airoha_all` d13713037, 9f9af74f8): after the baseline run.

## Rules that do not change

HW NAT and WED off by default and after every boot; no publishing, no merge to
main, no stable label before the hardware runs and the owner's approval; vendor
binaries, dumps, serial numbers and calibration never enter the repository.
