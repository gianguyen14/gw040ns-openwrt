# Backlog

Open work that needs no hardware, most important first. Done items move to
`EVIDENCE.md`, blocked ones are in `BLOCKERS.md`.

| Pri | Task | Done when |
|---|---|---|
| 1 | rc2: two clean builds, compare, provenance, full regression on the images | hashes equal, `docs/RELEASE-v1.3.0-rc2.md` |
| 1 | Run the firmware workflow on GitHub without image upload, compare the hashes | same SHA-256 as the local builds, or every difference explained |
| 1 | Hand rc2 to the twin side, read the answer | issue with commit and hashes |
| 2 | Sysupgrade from v1.2.0 to rc2 and back in the twin, settings kept | both directions boot |
| 2 | WED with the real kernel in the twin: a test module that attaches, sets up rings, detaches | runs with lockdep and DMA debugging |
| 2 | BAR frames to the NPU; what to do after a chip reset with the NPU active | host driver and mt76 patch, tests |
| 3 | Fewer wipes when many bound flows are removed at once | measured in the source harness, invariants still hold |
| 3 | Boot time: NAND read, probe order, services | table before and after |
| 2 | Backport of the overlay fixes (960, 961, guard, fstools 901) to a v1.2.x branch for the owner to approve | branch builds, `hil_overlay.py` passes |
| 3 | UBI/UBIFS for `rootfs_data` (the twin side has a prototype) | decision with numbers; needs a migration path |
| 3 | GPON to LAN in the PPE (H-08): ingress GEM check | only after upload works on hardware |
| 3 | Hardware LRO on EN7523 | after the baseline measurement |
