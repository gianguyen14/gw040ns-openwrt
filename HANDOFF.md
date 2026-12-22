# Handoff to the QEMU twin

Exchange happens in the issues of the twin's repository; this file says what is
current on the firmware side. Details of the interfaces: `docs/twin-handoff.md`.

## What to test

| | |
|---|---|
| Branch | `feat/v1.3.0-hw-accel` |
| Images | rc2, see `docs/RELEASE-v1.3.0-rc2.md` (commit, SHA-256, configuration, changes) |
| Tests to run against them | `tests/twin/hil_flow.py`, `hil_gpon_flow.py`, `hil_overlay.py`, `hil_late_wb.py --expect new`, and the twin's own |

## What the firmware side asks for

1. FOE word 13 the right way round (twin issue 5).
2. Slot learning in the PPE model (twin issue 6, patch attached there).
3. A second look at C1 to C6 on rc2 (twin issue 7).
4. User Data I of the W25N01KV starts at 804h (twin issue 9).
5. The Popup test must reach O6 (twin issue 8).

## A report needs

commit and SHA-256 of the image, twin commit, command, expected and seen, severity,
and what has to pass for the issue to be closed.
