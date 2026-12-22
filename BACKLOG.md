# Backlog

Open work that needs no hardware, most important first. Done items move to
`EVIDENCE.md`, blocked ones are in `BLOCKERS.md`.

| Pri | Task | Done when |
|---|---|---|
| 1 | Run the firmware workflow on GitHub without image upload, compare the hashes | same SHA-256 as the local builds, or every difference explained |
| 1 | Read the twin side's answer to rc2, fix what it finds | issues closed |
| 3 | Fewer wipes when many bound flows are removed at once | measured in the source harness, invariants still hold |
| 3 | Boot time: NAND read, probe order, services | table before and after |
| 2 | Backport of the overlay and upgrade fixes (960 to 962, guard, first-boot script, fstools 901) to a v1.2.x branch for the owner to approve | branch builds, `hil_overlay.py` passes |
| 3 | UBI/UBIFS for `rootfs_data` (the twin side has a prototype) | decision with numbers; needs a migration path |
| 3 | GPON to LAN in the PPE (H-08): ingress GEM check | only after upload works on hardware |
| 3 | Hardware LRO on EN7523 | after the baseline measurement |
