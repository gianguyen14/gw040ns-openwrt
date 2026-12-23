# Backlog

Open work that needs no hardware, most important first. Done items move to
`EVIDENCE.md`, blocked ones are in `BLOCKERS.md`.

| Pri | Task | Done when |
|---|---|---|
| 1 | Read the twin side's answers to rc3 and to the v1.2.1 candidate (twin issues 12 and 13), fix what they find | issues closed |
| 2 | Split `docs/NPU-PROTOCOL-SPEC.md` into analysis notes and a functional part without firmware addresses, names and strings | the second part passes the check in `docs/OPENNPU-PLAN.md` section 3 |

Waiting for a result from hardware or for the owner, not for work here:

| Task | Waits for |
|---|---|
| Fewer wipes when many bound flows are removed at once | what the PPE does with a FIN: `destroy_not_bound` against `flush_runs` in step S1f. The twin's answer is a choice of the model |
| Boot time: NAND read, probe order, services | a boot log of the board, times in the emulator mean nothing |
| v1.2.1 with the fixes for lost settings and upgrades | the owner's decision to push and publish; the backport is built from a clean checkout and passes the overlay and upgrade tests in the twin |
| GPON to LAN in the PPE (H-08): ingress GEM check | upload working on hardware |
| Hardware LRO on EN7523 | the baseline measurement |
| UBI for the settings | `docs/NAND-LAYOUT-DECISION.md` |
