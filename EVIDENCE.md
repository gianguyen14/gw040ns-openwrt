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
| Every upgrade resets the OLT profile and other settings | `hil_sysupgrade.py`, `tests/test_first_boot_defaults.sh` | v1.2.0 to rc2 commit `6ce260d` loses the host name; the old script fails the test | first-boot script |
| GPON driver changes the QDMA user count and the egress meters without the locks `ndo_open` and tc use; flow lookup without RCU | debug kernel, lockdep: `hil_gpon_flow.py`, `hil_flow.py` | the kernel before the fix reports them (the meter window was found next to one of the reports, by reading) | 950-49, 950-48 |
| `VFS: Busy inodes after unmount of jffs2` at the end of a sysupgrade | console of a sysupgrade in the twin | v1.2.0 and rc2 commit `6ce260d` show it | kernel 962 |
| NPU receive: a buffer kept after an error or a part goes back without a DMA sync | found by the twin side for the case without memory; `tests/test_npu_driver.sh` checks the ownership of every buffer | driver before the fix fails 4 tests | NPU driver |
| A block marked bad at run time reads back as reserved, which counts as good, until the next boot (64 of 1024 blocks, 32-bit only) | UBSAN at boot; `tests/test_nand_bbt.sh` | the kernel's own mask gives 192 wrong entries of 5120 | kernel 963, rc3 |
| After the GPON driver is loaded again the ONU is device 1, user space asks for 0: no identity, no O5 | `hil_lifecycle.py`, from O5 | rc2 fails the first step | 950-50, rc3 |
| A PLOAM FIFO that fills up during a restart is never read again (its interrupt status is cleared), or leaves a part of a message that shifts all later ones: O2 for good | `hil_omci_fuzz.py --ploam`, on the old and the new FIFO model of the twin | rc2 does not come back on either. A first version of the fix only looked for parts of messages; the new model leaves 63 words, whole messages | 950-51, rc3. The depth and the overflow of the real FIFO are not known |

## Experimental drivers

| Driver | Shown by |
|---|---|
| WED | `tests/test_wed_driver.sh` (user space, error paths); `hil_wed.py`: 52 rounds of attach, rings, start, station flush, chip reset, detach in the real kernel, no warning, memory constant; with lockdep, DMA and object debugging as well |
| NPU host side | `tests/test_npu_driver.sh` only: a stand-in NPU, not the vendor firmware. Command numbers and port type read from the firmware of the owner's unit (`docs/NPU-PROTOCOL-SPEC.md` 2.3) |
| Default data path since v1.2.0 | the patches 950-40 to 950-53 and 960 to 963 taken off and the rest compared: outside `airoha_ppe.c`, WED and NPU only the changes named in `CHANGELOG.md` remain |
| TX ring 6 left to the NPU (950-52) | twin, node off: ring 6 at 22 and ring 7 at 14 after the same boot; node on: 0 and 36. `hil_flow.py --case nat` passes with both device trees |
| MT7916 behind a WED version 1 (mt76 105, 950-53) | built, compared with the stock driver; the CTXD part has no model and has not run |

## Runs on hardware that explain a defect

| Seen | On | Explained by |
|---|---|---|
| `jffs2: cannot read OOB for EB at 00ac0000 ... error -74`, overlay not mounted | v1.2.0, after a power cut | kernel 960, 961. The fix itself has not run on hardware |

## Debug kernel

PROVE_LOCKING, DEBUG_ATOMIC_SLEEP, DMA_API_DEBUG, DEBUG_OBJECTS, SLUB_DEBUG_ON and
DEBUG_LIST on the full image. `hil_flow.py`, `hil_gpon_flow.py`, `hil_wed.py`,
`hil_overlay.py`, `hil_sysupgrade.py` and `hil_lifecycle.py` (drivers unloaded and
loaded while the WAN interface goes up and down) end without a report about a driver of
this port. Two reports about unmodified code are left (`hil_lifecycle.py` was run again after rc2, with the ONU in O5):

- JFFS2: the mutex of a directory and of a file share a lockdep class, so `readdir` and
  a page fault look like a cycle. A directory is never mapped, so it cannot happen, but
  lockdep is silent after it.
- `sch_htb` warns about its statistics when `tc class show` meets an offloaded HTB on a
  32-bit kernel. Nothing here offloads HTB by default.

KASAN and UBSAN (bounds, shift, bool, enum) on the full image, after rc2: the same tests
with `hil_lifecycle.py` starting from O5, and `hil_omci_fuzz.py` with 20,000 broken or hostile OMCI messages, of which 19,671 reached
the driver. The ONU goes on answering, the kernel reports nothing. The same with random PLOAM
(`--ploam`), on this kernel and on the lockdep one: after every 50 messages the ONU gets back to O5 and
answers OMCI, also after the 60 s it stays dark when it is deactivated repeatedly. The first run found
the bad block table (963). (`hil_lifecycle.py` on rc2 and on the lockdep kernel above
still ran without optics data: there the GPON driver was loaded but did not find its device.)

## Defaults

`hil_validate.py`: `gw040ns-validate` in the guest with the ONU in O5 and the settings of the image.
On rc2 with the script of rc3: PASS=12 WARN=1 FAIL=0; the warning is the optics, which the twin has no
values for. PPE `ready 0`, `engine 0`, no flow offered to it, `en7523_wed` 0, NPU node disabled. An
overlay in RAM and a kernel warning, both made on purpose, are a FAIL.

## Regression runs

See `docs/RELEASE-v1.3.0-rc2.md` and `docs/RELEASE-v1.3.0-rc3.md` for the images they were made
with.
