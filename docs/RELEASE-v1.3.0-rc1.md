# v1.3.0-rc1

**Release candidate, not published, not run on a GW040-NS.** v1.2.0 stays the
stable release. Everything below was checked offline; "twin" means the QEMU model,
which is not evidence about the hardware.

## Build

Built from an empty OpenWrt tree with only this repository, commit
`c9d4f966582d7d6774d4518d9c4f126a8ce56c134a93d3a7c7e74c146a826bec`, OpenWrt `9b95be917b28`, feeds
pinned in `configs/feeds.conf`, Linux 6.18.54.

| File | Size | SHA-256 |
|---|---|---|
| `...-squashfs-sysupgrade.bin` | 15.0 MiB | `7d8468e7940dff97dbcf6fbf19d43a48ca70e7469ad40d5d6df76655bf82d725` |
| `...-initramfs-kernel.bin` (RAM boot, diagnostics) | 9,910,315 B | `db75c1390549010fb98b125c6e0b1c3bf117ae866761435e34a65c92f1573fa9` |
| `....manifest` | 6.2 KiB | `e0d13811240f5efd95335901f0c50b300a5bfcd42af173b7d0a259b7a1e4ea9c` |

| Check | Result |
|---|---|
| HDR2 header and CRC, FIT hashes | pass |
| RAM: sysupgrade kernel / RAM-boot kernel | 9.42 MiB / 3.42 MiB below the load address |
| Device tree: stock partitions | read-only; RAM-boot image: all ten, GPON, optics and PCIe off |
| Vendor binaries, keys, tokens, serial numbers in the root filesystem | none |
| Packages against v1.3.0-exp3 | `tc-tiny` added, nothing removed |
| Kernel patches 950-35 to 950-45 on the built tree | zero fuzz, byte-identical round trip |

```sh
scripts/apply-overlay.sh /path/openwrt
scripts/build.sh /path/openwrt /path/images
scripts/package-rc.sh /path/openwrt /path/images /path/rc v1.3.0-rc1
```

Two builds were not compared bit by bit, so "reproducible" here means pinned
inputs, not identical output.

## What changed since v1.2.0

See `CHANGELOG.md`. With default settings the differences are: the Popup fix for
short GPON signal loss, the RAM fallback for an unreadable overlay, and the mt76
build with WED support compiled in but not used.

## Compatibility

| Item | v1.2.0 on hardware | rc1 |
|---|---|---|
| GPON O5, OMCI `generic`, PPPoE IPv4/IPv6 | verified | same code except 950-45; not re-run |
| LAN, DSA, VLAN, software flow offload | verified | same code; twin: Ethernet up, ping |
| Wi-Fi 2.4 and 5 GHz (MT7916) | verified | same driver version, rebuilt; not re-run |
| Upgrade from v1.2.0 with `sysupgrade`, settings kept | verified for earlier versions | same image format, not re-run |
| Back to v1.2.0 with `sysupgrade`, to stock with `gw040ns-bootflag stock` | verified for earlier versions | unchanged, not re-run |
| HW NAT LAN to GPON | - | experimental, off |
| Wi-Fi transmit through the WED | - | experimental, off |

## Offline results

| Test | Result |
|---|---|
| Twin, this RAM-boot image: stop, wipe, rebind, SRAM and BUSY faults | 9 of 9 |
| Twin, this image: late write-back after the wipe | no stale entry, HW NAT refused afterwards; exp7 keeps the entry |
| Gate model | 36 vectors x 6 profiles; 6000 random sequences, no stale forwarding |
| WED driver code against a register model, ASan | 12 cases, 260 allocation failures |
| WED set-up values against the vendor module (emulated) | 21 of 21 equal |
| Driver build | `W=1` clean, `-fanalyzer` clean |

There is **no throughput number**: QEMU speed says nothing about the hardware.

## Known issues

- H-01: a late write-back into the 512 SRAM entries cannot be excluded or
  detected after the last check. HW NAT is therefore off and stays experimental.
- HW NAT covers LAN to GPON only.
- Every torn-down hardware flow pauses hardware forwarding; with more than about
  four wipes a second it stays on the CPU path for up to a second.
- The rest is in `HW-NAT-OPEN-ISSUES.md`.

## Install, go back, recover

As for v1.2.0: `installation-and-rollback.md` (backup first, slot B only) and
`bootloader-and-recovery.md`. Check the SHA-256 before flashing. RAM-boot first.

## Before this can be called stable

Runbook stages S0 to S3 on a real unit, then: v1.2.0 to rc1 and back with settings
kept; ten reboots and three power cuts; GPON unplug for 1 s, 10 s and 5 min;
PPPoE IPv4 and IPv6; both radios with WPA2 and WPA3 clients; 24 h uptime with
`gw040ns-validate` at `FAIL=0`. The full list with its state is
`V1.3.0-CHECKLIST.md`.
