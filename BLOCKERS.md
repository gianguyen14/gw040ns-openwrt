# Blockers

Only what cannot move without something from outside. Everything else is in
`BACKLOG.md`.

| | Blocked | Needs | Prepared |
|---|---|---|---|
| B1 | H-01: does a stopped PPE still write? How late? | a GW040-NS, RAM boot, one cable, serial console | `gw040ns-silicon run`, `tests/twin/hil_flow.py --tty` |
| B2 | Do flows bind with the SRAM table off, which slots does the engine offer? | same session | counters `sram_slot_skipped`, `bound`; `en7523_sram=1` as fallback |
| B3 | WED: registers answer, TX rings run | same session, then a Wi-Fi client | `gw040ns-silicon run wed`, runbook W1 to W5 |
| B4 | NPU: boot, commands, ring format | the vendor firmware files of the owner's own unit, a device tree with the NPU enabled, a Wi-Fi client | driver and mt76 patch, tested against a stand-in only; three steps in `docs/NPU-EXTERNAL-SOURCES.md` section 5 |
| B5 | GPON regression, throughput, 8 h run | the lab line or the owner's line, with the owner's consent | `RELEASE` checklist |
| B6 | NPU firmware in the twin | an emulator for the vendor's RISC-V opcodes | none planned |
| B8 | A free NPU firmware | a decision of the owner, and an implementer who has not seen the vendor firmware | `docs/OPENNPU-PLAN.md` |
| B7 | v1.3.0 as a stable release, merge to main | the hardware run C1 to C7 of the stable core: `docs/V1.3.0-CHECKLIST.md`. About half an hour with a GW040-NS on a line. No approval is missing | the prerelease; the same files are used |
