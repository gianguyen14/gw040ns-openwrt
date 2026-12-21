# Upstream PR status: sirherobrine23.com.br/airoha/linux

Last checked: 2026-12-21. Base: `airoha_all` @ `553718a4a0479934bf631941684ea4007f6f2f6a`.
Fork: `gianguyen14/linux`. All four PRs are open and unmerged.

## Pull requests

| PR | URL | Branch (fork) | Head commit | State |
|---|---|---|---|---|
| PR1 trTCM bucket shift | https://sirherobrine23.com.br/airoha/linux/pulls/147 | `pr1-en7523-trtcm-bucket-shift` | `326376e4064e95c87bf1cbdd6777642e918d555c` | open, mergeable |
| PR2 xPON wake / OAM-BQL / BQL min (3 patches) | https://sirherobrine23.com.br/airoha/linux/pulls/148 | `pr2-en7523-xpon-bql-and-oam` | `ff0789bf1f8d5eb52a2472703a885a1d78c55899` | open, mergeable |
| PR4 EN7571 TX safety / rogue accounting (2 patches) | https://sirherobrine23.com.br/airoha/linux/pulls/149 | `pr4-en7571-tx-safety-and-rogue` | `2f8d93f53d3ed7c62ffd5cfee130f35acdd5299a` | open, mergeable |
| PR5 GPON S1 sleep (RFC) | https://sirherobrine23.com.br/airoha/linux/pulls/150 | `pr5-en7523-gpon-s1-sleep` | `e3daebd58ed400afe4156aa1bc042f03d760391d` | open, `WIP:` draft, RFC in title and body |

Server check (API): head branch and SHA match the fork for all four; base is `airoha_all`
@ `553718a4a`; descriptions carry no tool-promotion text. PR5's "not mergeable" flag comes from
the draft state: `git merge-tree` against `553718a4a` merges it cleanly.

PR3 (Class171 cross-GEM VLAN isolation) is not sent. Upstream already has `70750c7a0`
("fix multi-GEM VLAN rule mapping and TX service selection"). Checked by reading the code only;
not run against a Nokia ISAM MIB. The experimental HW NAT patches are not sent.

## History

- The first push of PR1/PR2/PR4/PR5 was prepared on `264e02997`. Upstream then gained
  `553718a4a` (an unrelated one-line fix in `airoha_ppe.c`), so the branches were rebased
  before pushing.
- `git range-diff 264e02997..<old> 553718a4a..<new>` reports every commit as `=` (identical
  patch) for PR1, PR2 and PR5, and for PR4 patch 1.
- After opening, PR4 patch 2 was amended once (the only post-rebase content change):
  the subject said "keep TX dark at probe", and the probe log said "TX dark until enabled".
  That overstates what the code does, so the subject, a code comment and the log string now say the
  loop is not started. No logic changed. Old tip `af2ca03a8abb`, new tip `2f8d93f53d3e`
  (the fork branch of an open PR, not a merged history).

## PR4: laser state around probe (limits)

PR4 is not fully fail-closed, and the PR text does not claim it is.

- At probe the driver does not start the dual-closed loop, and it does not clear an existing
  rogue-ONU latch. It does **not** force the loop off. If the bootloader or a previous
  kernel left the laser lit, probe leaves it in that state until `.tx_enable(false)`,
  an optical alarm, `.remove()` or `.shutdown()` runs the quiesce path.
- If the quiesce DCL stop fails over I2C, the driver latches `tx_fault_latched` instead of
  reporting TX off. This is the only fail-closed behaviour the patch claims.
- `rogue_rearm_count` is not reset; `en7571_link_reg` still ignores some I2C errors.
- Evidence: logic validated on hardware in the GW040-NS R9/R10 series on the 6.18.54 tree.
  On `airoha_all` it is build-checked only.

## Checks (after rebase, run on the final heads)

| Check | PR1 | PR2 | PR4 | PR5 |
|---|---|---|---|---|
| `checkpatch.pl --strict` per commit | 0/0/0 | 0/0/0 (x3) | 0/0/0 (x2) | 0/0/0 |
| ARM build `W=1`, `CONFIG_BQL=y` | rc 0 | rc 0 | rc 0 | rc 0 |
| ARM build `W=1`, `CONFIG_BQL=n` | rc 0 | rc 0 | rc 0 | rc 0 |

The PR4 build and checkpatch entries cover the pre-amend heads; after the amend, patch 2 was
rechecked: checkpatch 0/0/0 and a `drivers/net/bob` build with no warnings.
Each build shows the same 3 warnings, all in `net/xpon/config.c` and `diag.c`
(files these PRs do not touch). Compiler: `arm-linux-gnueabi-gcc` 14.2, `multi_v7_defconfig`
plus `NET_AIROHA`, `AIROHA_XPON`, `BOB_AIROHA_EN7571`, `BOB_AIROHA_LDDLA`.
Logs (gzip) and checksums: `build-logs/`.

## Evidence

| PR | Hardware | Stock RE | Source read | Not verified |
|---|---|---|---|---|
| PR1 | no isolated A/B | `qdma_wan.ko` trTCM init | yes (shift 5 / 6 by hand) | hardware A/B |
| PR2 | logic from R9/R10 on 6.18.54 | n/a | yes | runtime on `airoha_all` |
| PR4 | R9/R10 on 6.18.54 | n/a | yes, locking reviewed | runtime on `airoha_all`; probe with a lit laser |
| PR5 | none | stock GPON sleep registers | yes | any A/B on hardware (so RFC) |

## Attribution

Each commit keeps the author's `Signed-off-by`. Code is GPL-2.0, matching the files it modifies.
No credentials or tokens are stored in this repository or in the logs above.

## Next

Review feedback from the maintainer comes before new features. Do not merge from this side.
