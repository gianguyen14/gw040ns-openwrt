# Handoff to the QEMU twin

Exchange happens in the issues of the twin's repository; this file says what is
current on the firmware side. Details of the interfaces: `docs/twin-handoff.md`.

## What to test

| | |
|---|---|
| Branch | `feat/v1.3.0-hw-accel` |
| Images | rc3, see `docs/RELEASE-v1.3.0-rc3.md` (commit, SHA-256, configuration, changes); the v1.2.1 candidate of `fix/v1.2-overlay-persistence` (twin issue 12) |
| Not to be used | the first rc3 commit `5ffeb6d`: never handed out, replaced before its images were tested |
| Tests to run against them | `tests/twin/hil_flow.py`, `hil_gpon_flow.py`, `hil_overlay.py`, `hil_sysupgrade.py`, `hil_wed.py`, `hil_lifecycle.py`, `hil_omci_fuzz.py`, `hil_late_wb.py --expect new`, and the twin's own |

## What the firmware side asks for

1. Slot learning in the PPE model (twin issue 6). `tests/twin/qemu-ppe-learn.patch` applies to
   twin `2264219`; without it no real flow can bind.
2. A second look at C1 to C6 with real flows (twin issue 7).
3. The Popup test must reach O6 (twin issue 8).

Done on the twin side and used here since rc3: FOE word 13 (5), User Data I of the W25N01KV
(9), the PLOAM FIFO (11).

## Answers to the audit of c1ed0cf, b184638 and 7ff2c80

| Finding | Answer |
|---|---|
| AUDIT-FS-01 | No change in behaviour: on an error the word stays `ffffffff`, which is "not JFFS2", and MTD returns the OOB data with an ECC error anyway |
| AUDIT-FS-02 | Fixed in `a032cea`, after the audited commit. The guard returns if `/` is already an overlay; no reading of log texts. `hil_overlay.py` checks the first boot |
| AUDIT-SYSUP-01 | The message without a `rootfs_data` partition is fixed |
| AUDIT-SYSUP-02 | Taken in rc3, with the `crc32` applet of busybox instead of a program of its own: the same speed as `hdr2_verify` in user-mode emulation (0.05 s against 1.8 s with gzip), 245 bytes instead of 4.1 KB, nothing more to maintain |
| AUDIT-SYSUP-03 | Not a defect: with the overlay in RAM `-n` wipes the copy in RAM, and the write replaces the one on flash |
| AUDIT-NPU-01 | Right, and it was not only the case without memory: parts of large packets had it too. Fixed, with a test for the ownership of each buffer |
| AUDIT-NPU-02 | Not taken: the vendor driver writes the index after every descriptor as well (`hostadpt_rx_handler` in `hostadpt.ko`: clear done, barrier, index, next one). Batching could be tried once the vendor firmware has run with this driver |

## A report needs

commit and SHA-256 of the image, twin commit, command, expected and seen, severity,
and what has to pass for the issue to be closed.
