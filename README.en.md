<div align="center">

<p>
  <img src="docs/assets/igate-logo.png" alt="VNPT iGate" height="56" align="middle" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/assets/openwrt-logo.png" alt="OpenWrt" height="64" align="middle" />
</p>

# VNPT iGate GW040-NS — OpenWrt (`EN7523` + `EN7571`)

[Tiếng Việt](README.md) · **English**

[![Latest Release](https://img.shields.io/github/v/release/gianguyen14/gw040ns-openwrt?label=Release)](https://github.com/gianguyen14/gw040ns-openwrt/releases/latest)
[![CI Verify](https://github.com/gianguyen14/gw040ns-openwrt/actions/workflows/ci-verify.yml/badge.svg)](https://github.com/gianguyen14/gw040ns-openwrt/actions/workflows/ci-verify.yml)
[![Kernel](https://img.shields.io/badge/Linux-6.18.54-blue)](https://github.com/gianguyen14/gw040ns-openwrt)
[![SoC](https://img.shields.io/badge/SoC-Airoha%20EN7523-informational)](docs/hardware-and-flash.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

Production **OpenWrt (Linux 6.18.54)** firmware for the **VNPT iGate GW040-NS (V1)** GPON ONT — hardware-verified **GPON O5 + OMCI `generic` + PPPoE IPv4/IPv6** (`gw040ns-validate` of `v1.3.0`: `PASS=13, WARN=0, FAIL=0`).

[Downloads](#downloads) · [Hardware](#hardware) · [Quick Start](#quickstart) · [Build](#build) · [Docs](#docs) · [Changelog](CHANGELOG.md)

</div>

> [!IMPORTANT]
> **Dual-Slot A/B Safety:** Preserves stock `mtd0` (U-Boot), `romfile`, `reservearea` (Wi-Fi/optical calibration), and stock VNPT firmware in **Slot A (`tclinux`)** as `read-only`. OpenWrt flashes only to **Slot B (`tclinux_slave`, 30 MiB)** in `HDR2`+FIT format and rolls back to stock with one command: `gw040ns-bootflag stock`.

---

<a id="downloads"></a>
## 📦 Downloads (`v1.3.0-gw040ns`)

| File | Purpose | SHA-256 |
| :--- | :--- | :--- |
| **[openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin)** | Main image (15 MiB, `HDR2`+FIT) for Slot B & `sysupgrade` | `6d51123e1591f9fc5fc7f233781fc9902437ab0b0f1d16f9b5c65812befadf55` |
| [openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin) | Image that runs from RAM | `afa0be4b1abf001f46dd2a5416f323cea1e4b10a5590146dfc76461e4632d8fb` |
| [gw040ns-v1.3.0-rc4-patches.tar.gz](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/gw040ns-v1.3.0-rc4-patches.tar.gz) | Kernel `6.18.54` patch series and package sources | `d8dfc00c2e4c6b5cd539f4fa0d9d8103230b2495a8dd368d4baa4636651774e6` |
| [gw040ns-v1.3.0-rc4-test-logs.tar.gz](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/gw040ns-v1.3.0-rc4-test-logs.tar.gz) | Logs of the tests on the QEMU model | `ba2d4b736c6fb354ee648255e1fc1fb34e55e843d9d0feed0e60505269d94067` |
| [SHA256SUMS](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/SHA256SUMS) | Full checksums for all release artifacts | — |

> **Move on from `v1.2.0`:** it has the `uhttpd` hole (CVSS 9.8) and can lose its settings on the NAND. The files of `v1.3.0` are those of `v1.3.0-rc4`, not built again.
>
> **How far it was tried:** one modem, upgraded from the test version dp4.5.1. Nobody has tried on a modem: the upgrade from `v1.2.0`, a power cut, the fibre pulled, the way back to the stock firmware. Read the [release notes](docs/RELEASE-v1.3.0.md) first and back up the partitions.

Previous releases and diagnostic RAM-boot (`initramfs-kernel.bin`) images are available on **[GitHub Releases](https://github.com/gianguyen14/gw040ns-openwrt/releases)**.

---

<a id="hardware"></a>
## 🧩 Hardware Support

| Subsystem | Hardware | Status (`v1.2.0`) |
| :--- | :--- | :--- |
| **SoC** | Airoha/EcoNet **EN7523** (Dual Cortex-A53 ARMv7) | ✅ Full + `thermal_zone0` |
| **RAM** | **512 MiB** DDR3 (~480 MiB usable) | ✅ `nf_conntrack_max=32768` |
| **Flash** | **128 MiB** SPI-NAND (On-Die ECC) | ✅ Dual-Slot A/B (`30 MiB` Slot B) |
| **LAN Switch** | MediaTek **MT7530** (`lan1..lan4` GbE DSA) | ✅ Hardware FDB/VLAN offload |
| **Wi-Fi 6** | MediaTek **MT7916** AX3000 DBDC (`pcie0`) | ✅ `mt7915e` + EEPROM `+0x4c000` |
| **GPON Optics** | **EN7571** BoB (I2C `0x70`) + xPON MAC/PHY | ✅ **O5 + OMCI `generic` + PPPoE** + R10 fail-closed |
| **LEDs & Keys** | 4 GPIO LEDs + 2 Wi-Fi LEDs + 3 buttons | ✅ `gw040ns-gpon-guard` + `mt76` |

---

<a id="quickstart"></a>
## ⚡ Quick Start (GPON + PPPoE VNPT)

```sh
# 1. Set GPON Serial (printed on bottom label: VNPTxxxxxxxx) and generic OLT profile
uci set omci.main.serial='VNPTxxxxxxxx'
uci set omci.main.vendor_id='VNPT'
uci set omci.main.olt_profile='generic'
uci set omci.main.olt_profile_force='unspecified'
uci set omci.main.hardware_version='GW040-NS'
uci set omci.main.software_version_0='G040E5VN0T0203'
uci set omci.main.software_version_1='G040E5VN0T0203'
uci set omci.main.equipment_id='GW040-NS'
uci commit omci
omcictl apply
/etc/init.d/gw040ns-gpon restart

# 2. Verify GPON O5 & OLT-assigned VLAN (e.g. eth1.226 on VNPT Nokia ISAM)
omcictl status | grep -E 'state|agent-operational|olt-profile|bosa-alarms'
dmesg | grep -E 'OMCI Class 171|GEM port' | tail -n 20

# 3. Configure PPPoE WAN (replace 226 with your OLT's actual PON VLAN; 226 is a Nokia ISAM example)
uci set network.wan=interface
uci set network.wan.proto='pppoe'
uci set network.wan.device='eth1.226'
uci set network.wan.username='YOUR_PPPOE_USER'
uci set network.wan.password='YOUR_PPPOE_PASS'
uci set network.wan.ipv6='auto'
uci commit network
/etc/init.d/network reload

# 4. Run full hardware validation (expected: PASS=13, WARN=0, FAIL=0)
gw040ns-validate
```

---

<a id="build"></a>
## 🛠️ Reproducible Build

Requires a Linux host (Debian/Ubuntu) with OpenWrt build dependencies (`build-essential`, `git`, `python3`, `device-tree-compiler`, `swig`, `unzip`, `zstd`, `libncurses-dev`, `gawk`, `file`, `rsync`).

```sh
git clone https://github.com/gianguyen14/gw040ns-openwrt.git
cd gw040ns-openwrt

# 1. Clone pinned OpenWrt, update feeds, and apply overlay + config
./scripts/apply-overlay.sh

# 2. Clean build and automatic HDR2+FIT verification
./scripts/build.sh

# Offline verification of any sysupgrade.bin before flashing
python3 ./scripts/verify-hdr2-fit.py releases/gw040-ns/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin
```

---

<a id="docs"></a>
## 📚 Technical Details & Documentation

<details>
<summary><b>1. Optical Safety R9/R10, Boot (`START=99`) & Flowtable Deadlock Guard (`950-31`)</b></summary>

- **Stock Partition & Dual-Slot Protection:** 7 stock partitions (`bootloader`, `romfile`, `tclinux`, `config`, `userdata`, `safedata`, `reservearea`) are locked `read-only` in DTB; `bootflag` is isolated to a single 128 KiB eraseblock (`0x06fc0000`).
- **R9/R10 Fail-Closed Optical Safety:** Keeps TX laser dark without valid EN7571 calibration (`+0x140477`) or GPON Serial; enforces I2C error checks, rogue-clear limits, TX shutdown on high power/bias alarms, and clean laser-off on reboot/shutdown.
- **Boot-Safe O5 (`START=99`):** `en7523_allow_ext_preamble` defaults to `0` (`0600`); `/etc/init.d/gw040ns-gpon` enables it only after LAN/SSH/LuCI are up, EN7571 reports `ready=1 tx_fault=0`, and a 15-second crash-sentinel protects boot.
- **Overlay Guard (`81_gw040ns_overlay_guard`):** Falls back to `ramoverlay` on JFFS2 I/O errors after power loss so SSH/LuCI recovery remains intact without wiping `/overlay`.
- **Flowtable Deadlock Prevention (`950-31`):** Rejects `TC_SETUP_BLOCK`/`TC_SETUP_FT` (`-EOPNOTSUPP`) on `eth1` (GPON WAN), keeping `flow_offloading=1` and `flow_offloading_hw=0`.

</details>

<details>
<summary><b>2. Dataplane Optimization Patch Series (`950-32`..`950-39`)</b></summary>

| Patch | Optimization | Verification |
| :--- | :--- | :--- |
| `950-32` | GPON S1 Sleep Window init (`GPON_SLEEP_CNT=0xffffffff`, `GPON_SLEEP_GLB_CFG BIT(30)`) | Hardware |
| `950-33` | Fix EN7523 WAN egress trTCM bucket shift (`1024 << shift`: `CBS=5`, `PBS=6`) | Hardware |
| `950-34` | Expose 6 read-only QDMA congestion & PSE buffer registers via `ethtool -S eth1` | Hardware |
| `950-35` | WAN BQL `min_limit=32768`, OMCI `skip_bql`, `wake_netdev_txqs()` fix, `dma_wmb()` | Hardware (`v1.1.3-exp1`, `v1.2.0`) |
| `950-36` | Per-subqueue TX completion batching per NAPI poll outside `q->lock` | Hardware + C unit test |
| `950-37` | **RCU O(1)** GPON service classifier (`vid_map[0..4095]` + slow-path + OOM fallback) | C equivalence test + hardware (`v1.2.0`) |
| `950-38` | Per-CPU `u64_stats_sync` for 25 hot-path TX counters (removes `atomic64_t` contention) | Static audit + hardware (`v1.2.0`) |
| `950-39` | Exact-length `dma_sync_single_for_cpu()` on QDMA RX (~90% fewer cache invalidations) | Source audit + hardware (`v1.2.0`) |
| SMP/Sysctl | Dynamic `airoha_eth.0`/`airoha_eth.4` IRQ affinity → CPU1 (isolated from `mt7915e` on CPU0) | Hardware (`v1.2.0`) |

</details>

<details>
<summary><b>2b. Operational Limits & Recovery Recommendations (UART / OLT / Offload)</b></summary>

- **Other OLTs:** Verified on VNPT Nokia ISAM (`generic` profile); other OLT vendors (Huawei/ZTE/Alcatel) remain untested in the field.
- **Hardware Offload:** software flow offloading (`flow_offloading=1`) is the default. "Hardware flow offloading" on the firewall page switches HW NAT, WED and NPU on (experimental; WED and NPU need the NPU firmware of the vendor, not included). See [docs/DP4-ACCELERATION.md](docs/DP4-ACCELERATION.md).
- **UART & Recovery:** Stock U-Boot (`G040E500000003`) has **no HTTP/button recovery** — keep a UART adapter (`115200 8N1`) ready and back up all 12 MTD partitions before first flash. OpenWrt Failsafe uses **LAN 1**, and `81_gw040ns_overlay_guard` protects `/overlay` on JFFS2 I/O errors.

</details>

<details>
<summary><b>3. Documentation Index (`docs/`)</b></summary>

| Document | Contents |
| :--- | :--- |
| [docs/hardware-and-flash.md](docs/hardware-and-flash.md) | EN7523/EN7571/MT7916 hardware map, 128 MiB SPI-NAND partitions, calibration offsets, GPIO/LED & MT7530 |
| [docs/bootloader-and-recovery.md](docs/bootloader-and-recovery.md) | Stock U-Boot (`G040E500000003`), `HDR2`+FIT format, `21.97 MiB` RAM limit, Failsafe (**LAN 1**) & `81_gw040ns_overlay_guard` |
| [docs/installation-and-rollback.md](docs/installation-and-rollback.md) | 12 MTD backup, first-time Slot B install, `sysupgrade`, rollback via `gw040ns-bootflag stock` |
| [docs/gpon-omci-and-patches.md](docs/gpon-omci-and-patches.md) | GPON/OMCI stack architecture, `950-01`..`950-39` patch list, OMCI Class 171 VLAN decoding & LED states |
| [docs/v1.2.0-optimization-report.md](docs/v1.2.0-optimization-report.md) | `v1.2.0` optimization report, hardware offload matrix (PPE, BQL, RCU, Per-CPU, WED, DSA) & SQM guide |
| [docs/en7523-hw-acceleration.md](docs/en7523-hw-acceleration.md) | PPE/NPU/WED hardware acceleration (experimental, off by default) |
| [docs/mesh-multiwan-ppsk.md](docs/mesh-multiwan-ppsk.md) | EasyMesh (`prplmesh`), Roaming (`usteer`), PPSK (`wpad-openssl`), Multi-WAN & `bridger` setup |
| [docs/R10-INDEPENDENT-AUDIT.md](docs/R10-INDEPENDENT-AUDIT.md) | Independent R10 optical & boot safety audit report |

</details>

<details>
<summary><b>4. Community Credits & References</b></summary>

- [realldz/econet-42x6-openwrt](https://github.com/realldz/econet-42x6-openwrt) — EN7523 kernel 6.18 base, xPON/OMCI stack, `omci-agent` & `luci-app-omci`.
- [Sirherobrine23/airoha_kernel](https://github.com/Sirherobrine23/airoha_kernel) & [Cris7015/xr500v-openwrt](https://github.com/Cris7015/xr500v-openwrt) — GPON/QDMA/S1 sleep register references.
- [ResearcherPT/openwrt-gw040ns](https://github.com/ResearcherPT/openwrt-gw040ns) & [ResearcherPT/vnptmodemresearch](https://github.com/ResearcherPT/vnptmodemresearch) — GW040-NS hardware & `reservearea` research.
- [idiazraz/alphawrt-gn630e](https://github.com/idiazraz/alphawrt-gn630e) & [idiazraz/gn630v-alphawrt](https://github.com/idiazraz/gn630v-alphawrt) — EN7571 optical safety, O3–O5, OMCC encryption & RX ring patches.
- [Ming2k8-Coder/GW040-NS_openwrt](https://github.com/Ming2k8-Coder/GW040-NS_openwrt) — GW040-NS community research.

</details>

---

## 🤝 Contributing & Contributors

Pull Requests for kernel patches, OMCI/GPON improvements, and documentation are welcome.

<a href="https://github.com/gianguyen14/gw040ns-openwrt/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=gianguyen14/gw040ns-openwrt" alt="Contributors" />
</a>

---

## 📄 License

Licensed under the **[MIT License](LICENSE)** for scripts and documents; kernel patches, drivers and overlay files follow the licence named in each file (`GPL-2.0-only` or `GPL-2.0-or-later`). What is in a firmware image and where its source is: [docs/LICENSING.md](docs/LICENSING.md). `igate-logo.png` is vector-traced from VNPT iGate product branding; `openwrt-logo.png` is the OpenWrt project icon.

---

## ⚖️ Legal Disclaimer

- **Independent Community Project:** This repository is an independent open-source project and is **not affiliated with, endorsed by, or sponsored by** VNPT, VNPT Technology, Airoha, or MediaTek. References to trademarks or product logos are solely to identify hardware compatibility and do not imply trademark licensing or authorization.
- **Hardware Usage & ISP Compliance:** It is recommended to use this software only on hardware you own **or are authorized to use/modify**, in compliance with applicable regulations and ISP terms of service, keeping the device's legitimate GPON Serial and never spoofing network identifiers (this operational recommendation does not alter or restrict rights granted under applicable open-source licenses).
- **Licensing & No Warranty (AS-IS):** Repository materials under the **[MIT License](LICENSE)** are governed by MIT terms, while integrated components (such as Linux kernel patches and OpenWrt packages) remain governed by their respective licenses (e.g. `GPL-2.0-or-later`). To the extent permitted by applicable law and licenses, software and documentation are provided "AS IS" without warranty of any kind, and authors and contributors accept no liability for hardware damage (bricking), service disruption, or any damages arising from use.
