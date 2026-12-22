# Evidence

`MODEL-TESTED`: real driver or image on the QEMU twin, or real source in a test
harness. `SRC`: read in the source. `HW`: measured on a GW040-NS; so far nothing in
v1.3.0 has this label.

## Defects found by running the real driver end to end (2026-12-22)

| Defect | Shown by | Control | Fix |
|---|---|---|---|
| Hardware flows survive a firewall reload and pass forbidden traffic | `hil_flow.py --case nat` | rc1 image fails | 950-46 |
| No flow towards GPON is ever bound; the diagnostics did not see GPON | `hil_gpon_flow.py` (`gpon_revalidate_drop` 24 of 24) | rc1 source fails `flow towards GPON` | 950-46 |
| Each closed or idle connection costs a table wipe | `hil_flow.py`, `test_ppe_gate_source.sh` | rc1 fails | 950-46 |
| Settle check misses older tables (C4), table switched on error (C3) | `test_ppe_gate_source.sh` | rc1 source fails | 950-46 |
| Late write into a reused table or the SRAM stays unnoticed (C1, C5) | same, and `hil_flow.py --case late-*` | rc1 source fails | 950-46: audit, SRAM off |
| Up to 950 ms sleep under a mutex that RTNL paths take (C2) | `switching off` | rc1 source fails | 950-46 |
| Overlay taken for empty after a power cut, defaults written over the settings | `scripts/test-overlay-recovery.sh` | source without 901 fails | fstools 901 |
| The first boot's settings are lost: the guard stacks a second RAM overlay | `hil_overlay.py` on the image; found by the twin side as well | rc1 image loses them | overlay guard |
| JFFS2 clean marker breaks the ECC of the first page: `-74` at the next mount | `hil_overlay.py`; seen on a GW040-NS with v1.2.0 (`HW`); datasheet W25N01KVxxxE rev. A, 7.2.4 | rc1 image loses the settings | kernel 960, 961 |
| The diagnostics of the silicon session refused to run, once they could see the GPON port | `hil_late_wb.py` on a first rc2 build (not handed out) | that build fails | 950-46 |

## Experimental drivers

| Driver | Shown by |
|---|---|
| WED | `tests/test_wed_driver.sh` (user space, error paths); `hil_wed.py`: 52 rounds of attach, rings, start, station flush, chip reset, detach in the real kernel, no warning, memory constant |
| NPU host side | `tests/test_npu_driver.sh` only: a stand-in NPU, not the vendor firmware |

## Runs on hardware that explain a defect

| Seen | On | Explained by |
|---|---|---|
| `jffs2: cannot read OOB for EB at 00ac0000 ... error -74`, overlay not mounted | v1.2.0, after a power cut | kernel 960, 961. The fix itself has not run on hardware |

## Regression runs

See `docs/RELEASE-v1.3.0-rc2.md` for the images they were made with.
