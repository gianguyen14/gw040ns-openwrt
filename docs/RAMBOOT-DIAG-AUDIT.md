# RAM-boot diagnostic image: audit

Image: `openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin`, built from
`configs/gw040ns-ramboot.config` plus `tc-tiny`. Not a release; not published.
Checks below are on the built file or its sources; none was booted on a modem.

| Item | Result | Label |
|---|---|---|
| FIT/HDR2 structure, `filesystem@1` SHA-1, fit-offset 0x100 | `scripts/verify-hdr2-fit.py --initramfs` passes | `VERIFIED-SRC` (on the file) |
| RAM bounds | kernel+initramfs ends below the U-Boot load address `0x81800000` with margin (reported by the script, about 3.4 MiB for the previous build); the script fails the build if it overlaps | `VERIFIED-SRC` |
| MTD | all 10 SPI-NAND partitions `read-only` in the embedded DTB (script asserts each, including `bootflag` and the 16 MiB `bmt_pool`) | `VERIFIED-SRC` |
| GPON | `xmac@1fb60000`, `phy@1faf0000`, `lddla@70`, both PCIe nodes `status = "disabled"` (script asserts); `build.sh` fails if any xpon/lddla/Wi-Fi `.ko` is in the rootfs | `VERIFIED-SRC` |
| Optics / laser | no xPON driver, so R10/R10b paths and the EN7571 TX gate are not reachable; the diag script also refuses when any xpon module is loaded, and the kernel refuses `en7523_diag` while an xPON service is registered | `VERIFIED-SRC` |
| `bootflag` | `gw040ns-bootflag` refuses to write in RAM-boot (existing guard) | `VERIFIED-SRC` |
| Persistence | root is initramfs (tmpfs); nothing is written to flash; HW NAT is off after boot and `en7523_hw_offload` has no persistent setting | `VERIFIED-SRC` |
| Boot path | U-Boot `tftpboot 0x81800000 <image>` then `bootm` (existing procedure in `docs/installation-and-rollback.md`); no flash write step | existing, not re-tested |
| Rollback | power-cycle: U-Boot boots the NAND slot as before; nothing was changed in NAND | `VERIFIED-SRC` (no writer in the image) |
| `tc` for preflight | `tc-tiny` (iproute2 6.18) is in the image; kernel has `NET_SCHED=y`; ran under qemu-user (`tc -V` works; `qdisc show` needs netlink, which qemu-user does not provide, so the query itself is untested); the preflight parses `qdisc <kind> ...` lines and was tested against stock-format output | `VERIFIED-SRC`, query itself `UNVERIFIED` |
| What the diag can do to the engine | `sram`: table wipe + SRAM-port canary with `EN=0`; `busy`: also `EN` set for about 20 ms over a verified-empty table. No flow can be bound (no GPON), so nothing is forwarded | `VERIFIED-SRC` |

Residual: with `EN` set the engine reads the DRAM table; if the hardware
misbehaves the failure is a bus error or a hang, which a power cycle clears.
There is no GPON, so nothing production is at risk, but run it on a spare
unit first if one exists.
