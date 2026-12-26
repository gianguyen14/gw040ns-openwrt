# HW NAT: what the device-side scripts do

For whoever runs them on a GW040-NS. Nothing here is required for a normal
install: HW NAT is off after every boot.

Labels: **RO** read-only; **ENGINE** changes `PPE_GLO_CFG.EN` or the FOE
table; **NET** affects forwarding or the firewall; **FLASH** writes the
persistent config.

## `sh tests/twin/run_ppe_vectors.sh --target device`

| Step | What it does | Class |
|---|---|---|
| D1 | reads `/sys/kernel/debug/ppe/en7523_accel` and the module parameter; fails when the debugfs, or any counter, is missing | RO |
| D2 | greps `dmesg` for the probe-time SRAM flush line and port errors | RO |
| D3 | `devmem` reads of `PPE_GLO_CFG`, `PPE_TB_CFG`, `PPE_TB_HASH_CFG` (needs `devmem`) | RO. Reading these registers has no known side effect (INFERRED; the BUSY bit is a status bit) |

No network impact, nothing to roll back. Exit status 0 only when nothing
failed; a missing debugfs is a FAIL, not a skipped check.

## `... --target device --cycle`

Does nothing unless offload is **already on** (it never turns it on). Then:

| Step | What it does | Class |
|---|---|---|
| D4a | `gw040ns-accel disable` | ENGINE (stop + wipe + verify), NET (HW flows go back to the CPU path for the rest of the boot), FLASH (`uci commit firewall` sets `flow_offloading_hw=0`), `firewall reload` |
| D4b | `gw040ns-accel enable`, which re-runs the GPON preflight, sets the kernel switch, stages `flow_offloading_hw=1` in `/tmp`, `firewall reload`. It is a trial: off again after 180 s without `gw040ns-accel keep` | ENGINE, NET |

Network effect: a firewall reload twice, plus the engine stopped for roughly
the wipe time (tens of ms) at each step. Established connections survive (the
kernel conntrack is not flushed), but offloaded flows return to the CPU path
and re-offload after a few packets. Expect a short throughput dip, not a
disconnect. **GPON is not touched**: no OMCI, PLOAM, optics or laser state is
written. `enable` refuses (and leaves offload off) when the GPON is not in O5,
OMCI is not operational, the EN7571 is not ready, or any shaping is active.

Failure and rollback:

| Outcome | State left | Rollback |
|---|---|---|
| `disable` fails (kernel could not verify the wipe) | engine latched off, fault set, firewall hw offload reset | reboot |
| `enable` refused by preflight | offload **off** (safe direction) | none needed |
| script interrupted between D4a and D4b | offload off | none needed |
| power loss with `flow_offloading_hw=1` in `/etc/config/firewall` (rc3 wrote it, and its boot script never ran) | kernel switch is off after boot; `gw040ns-accel apply boot` (START=18, before the firewall) resets the firewall option | automatic |

To stop at any time: `gw040ns-accel disable`; to get the exact v1.2.0
datapath: reboot.

## `gw040ns-ppe-diag port|sram|busy` (RAM-boot diagnostic image only)

| Step | What it does | Class |
|---|---|---|
| `port` | one write and one read of the last SRAM entry for each of EN 0/1 and SRAM table off/on, 1 ms each, then wipe and verify. The entry stays INVALID, the table is empty, binds are refused | ENGINE (EN toggled) |
| `sram` | initialises the PPE tables if needed, wipes and verifies the table, runs the SRAM-port canary; the engine runs meanwhile on an empty table | ENGINE |
| `busy` | the above, then samples BUSY for 20 ms with EN=0, sets EN for about 20 ms with the verified-empty table, clears it, samples BUSY for 50 ms, wipes and verifies again | ENGINE (EN toggled twice) |

The script refuses unless the root filesystem is RAM, no GPON module is loaded,
offload is off and no fault is latched; the kernel refuses as well while an
xPON service is registered. There is no GPON, so nothing production can be hurt
by it. Reboot undoes everything (nothing persists). While EN is set the table is
empty and binds are refused, so no flow can be offloaded.

What it can show: with `port`, when the SRAM port answers; with `busy`, whether `BUSY` is
ever set on an idle engine, and how long it takes to clear after `EN=0`.
What it cannot show: anything about write-back, because there is no bound
flow. Results from it are `VERIFIED-HW` for those facts only.
