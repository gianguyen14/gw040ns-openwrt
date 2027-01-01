<div align="center">

<p>
  <img src="docs/assets/igate-logo.png" alt="VNPT iGate" height="56" align="middle" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/assets/openwrt-logo.png" alt="OpenWrt" height="64" align="middle" />
</p>

# VNPT iGate GW040-NS — OpenWrt (`EN7523` + `EN7571`)

**Tiếng Việt** · [English](README.en.md)

[![Latest Release](https://img.shields.io/github/v/release/gianguyen14/gw040ns-openwrt?label=Release)](https://github.com/gianguyen14/gw040ns-openwrt/releases/latest)
[![CI Verify](https://github.com/gianguyen14/gw040ns-openwrt/actions/workflows/ci-verify.yml/badge.svg)](https://github.com/gianguyen14/gw040ns-openwrt/actions/workflows/ci-verify.yml)
[![Kernel](https://img.shields.io/badge/Linux-6.18.54-blue)](https://github.com/gianguyen14/gw040ns-openwrt)
[![SoC](https://img.shields.io/badge/SoC-Airoha%20EN7523-informational)](docs/hardware-and-flash.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

Firmware **OpenWrt (Linux 6.18.54)** hoàn chỉnh cho GPON ONT **VNPT iGate GW040-NS (V1)** — đã xác minh **GPON O5 + OMCI `generic` + PPPoE IPv4/IPv6** trên phần cứng thật (`gw040ns-validate` của `v1.3.0`: `PASS=13, WARN=0, FAIL=0`).

[Tải Firmware](#downloads) · [Phần cứng](#hardware) · [Cài đặt nhanh](#quickstart) · [Build](#build) · [Tài liệu](#docs) · [Changelog](CHANGELOG.md)

</div>

> [!IMPORTANT]
> **An toàn Dual-Slot A/B:** Giữ nguyên `mtd0` (U-Boot), `romfile`, `reservearea` (EEPROM Wi-Fi/quang) và firmware gốc VNPT tại **Slot A (`tclinux`)** ở chế độ `read-only`. OpenWrt chỉ ghi vào **Slot B (`tclinux_slave`, 30 MiB)** theo định dạng `HDR2`+FIT và quay về firmware gốc bằng 1 lệnh: `gw040ns-bootflag stock`.

---

<a id="downloads"></a>
## 📦 Tải Firmware (`v1.3.0-gw040ns`)

| Tệp | Mục đích | SHA-256 |
| :--- | :--- | :--- |
| **[openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin)** | Ảnh chính (15 MiB, `HDR2`+FIT) cho Slot B & `sysupgrade` | `6d51123e1591f9fc5fc7f233781fc9902437ab0b0f1d16f9b5c65812befadf55` |
| [openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin) | Ảnh chạy từ RAM (RAM-boot) | `afa0be4b1abf001f46dd2a5416f323cea1e4b10a5590146dfc76461e4632d8fb` |
| [gw040ns-v1.3.0-rc4-patches.tar.gz](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/gw040ns-v1.3.0-rc4-patches.tar.gz) | Chuỗi patch kernel `6.18.54` và mã nguồn gói | `d8dfc00c2e4c6b5cd539f4fa0d9d8103230b2495a8dd368d4baa4636651774e6` |
| [gw040ns-v1.3.0-rc4-test-logs.tar.gz](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/gw040ns-v1.3.0-rc4-test-logs.tar.gz) | Log kiểm thử trên mô hình QEMU | `ba2d4b736c6fb354ee648255e1fc1fb34e55e843d9d0feed0e60505269d94067` |
| [SHA256SUMS](https://github.com/gianguyen14/gw040ns-openwrt/releases/download/v1.3.0-gw040ns/SHA256SUMS) | Checksum đầy đủ toàn bộ artifacts | — |

> **Nên rời `v1.2.0`:** bản đó có lỗ hổng `uhttpd` (CVSS 9.8) và có thể mất cấu hình trên NAND. Các file của `v1.3.0` là của `v1.3.0-rc4`, không build lại.
>
> **Mức kiểm chứng:** mới nâng cấp trên một modem, từ bản thử nghiệm dp4.5.1. Chưa ai thử trên modem: nâng cấp từ `v1.2.0`, mất điện, rút dây quang, quay về firmware gốc. Xem [ghi chú phát hành](docs/RELEASE-v1.3.0.md) trước khi cài, và sao lưu các phân vùng.

Tất cả các bản phát hành trước và ảnh RAM-boot (`initramfs-kernel.bin`) có tại **[GitHub Releases](https://github.com/gianguyen14/gw040ns-openwrt/releases)**.

---

<a id="hardware"></a>
## 🧩 Thông số Phần cứng

| Thành phần | Phần cứng | Trạng thái (`v1.2.0`) |
| :--- | :--- | :--- |
| **SoC** | Airoha/EcoNet **EN7523** (Dual Cortex-A53 ARMv7) | ✅ Full + `thermal_zone0` |
| **RAM** | **512 MiB** DDR3 (~480 MiB khả dụng) | ✅ `nf_conntrack_max=32768` |
| **Flash** | **128 MiB** SPI-NAND (On-Die ECC) | ✅ Dual-Slot A/B (`30 MiB` Slot B) |
| **Switch LAN** | MediaTek **MT7530** (`lan1..lan4` GbE DSA) | ✅ Hardware FDB/VLAN offload |
| **Wi-Fi 6** | MediaTek **MT7916** AX3000 DBDC (`pcie0`) | ✅ `mt7915e` + EEPROM `+0x4c000` |
| **Quang GPON** | **EN7571** BoB (I2C `0x70`) + xPON MAC/PHY | ✅ **O5 + OMCI `generic` + PPPoE** + R10 fail-closed |
| **LEDs & Nút** | 4 GPIO LEDs + 2 Wi-Fi LEDs + 3 nút | ✅ `gw040ns-gpon-guard` + `mt76` |

---

<a id="quickstart"></a>
## ⚡ Thiết lập Nhanh (GPON + PPPoE VNPT)

```sh
# 1. Đặt GPON Serial (in ở mặt đáy modem: VNPTxxxxxxxx) và OLT profile generic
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

# 2. Kiểm tra O5 & VLAN do OLT cấp (ví dụ eth1.226 trên OLT VNPT Nokia ISAM)
omcictl status | grep -E 'state|agent-operational|olt-profile|bosa-alarms'
dmesg | grep -E 'OMCI Class 171|GEM port' | tail -n 20

# 3. Cấu hình PPPoE WAN (thay 226 bằng PON VLAN thực tế OLT cấp; 226 là ví dụ Nokia ISAM)
uci set network.wan=interface
uci set network.wan.proto='pppoe'
uci set network.wan.device='eth1.226'
uci set network.wan.username='YOUR_PPPOE_USER'
uci set network.wan.password='YOUR_PPPOE_PASS'
uci set network.wan.ipv6='auto'
uci commit network
/etc/init.d/network reload

# 4. Kiểm chứng toàn diện 1 lệnh (chuẩn: PASS=13, WARN=0, FAIL=0)
gw040ns-validate
```

---

<a id="build"></a>
## 🛠️ Reproducible Build

Yêu cầu máy Linux (Debian/Ubuntu) đã cài bộ công cụ biên dịch OpenWrt (`build-essential`, `git`, `python3`, `device-tree-compiler`, `swig`, `unzip`, `zstd`, `libncurses-dev`, `gawk`, `file`, `rsync`).

```sh
git clone https://github.com/gianguyen14/gw040ns-openwrt.git
cd gw040ns-openwrt

# 1. Clone OpenWrt đúng commit gốc, cập nhật feeds và áp toàn bộ overlay + config
./scripts/apply-overlay.sh

# 2. Biên dịch sạch và tự động kiểm định ảnh HDR2+FIT
./scripts/build.sh

# Kiểm định offline bất kỳ ảnh sysupgrade.bin nào trước khi flash
python3 ./scripts/verify-hdr2-fit.py releases/gw040-ns/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin
```

---

<a id="docs"></a>
## 📚 Chi tiết Kỹ thuật & Tài liệu (Nâng cao)

<details>
<summary><b>1. An toàn Quang học R9/R10, Boot (`START=99`) & Chống Deadlock (`950-31`)</b></summary>

- **Bảo vệ phân vùng gốc & Dual-Slot:** 7 phân vùng gốc (`bootloader`, `romfile`, `tclinux`, `config`, `userdata`, `safedata`, `reservearea`) bị khóa `read-only` cứng trong DTB; `bootflag` tách thành đúng **1 eraseblock 128 KiB cô lập (`0x06fc0000`)**.
- **An toàn quang học R9/R10 fail-closed:** Giữ laser tắt (TX dark) khi chưa có calibration EN7571 (`+0x140477`) hoặc chưa cấu hình GPON Serial; kiểm tra lỗi I2C, giới hạn rogue clear, tự khóa TX khi cảnh báo công suất/dòng bias cao, tắt laser sạch khi shutdown/reboot.
- **Kích hoạt O5 an toàn lúc khởi động (`START=99`):** Tham số kernel `en7523_allow_ext_preamble` mặc định là `0` (quyền `0600`); `/etc/init.d/gw040ns-gpon` chỉ mở sau khi LAN/SSH/LuCI đã lên, EN7571 báo `ready=1 tx_fault=0`, có Serial hợp lệ và được bảo vệ bằng **crash-sentinel 15 giây**.
- **Bảo vệ `/overlay` khi mất điện (`81_gw040ns_overlay_guard`):** Nếu JFFS2 gặp lỗi I/O sau mất điện đột ngột, tự động chuyển sang `ramoverlay` tạm để giữ SSH/LuCI cứu hộ — **tuyệt đối không tự ý xóa `/overlay`**.
- **Chống deadlock Hardware Flowtable (`950-31`):** Từ chối `TC_SETUP_BLOCK`/`TC_SETUP_FT` (`-EOPNOTSUPP`) trên `eth1` (GPON WAN), giữ mặc định `flow_offloading=1` + `flow_offloading_hw=0`.

</details>

<details>
<summary><b>2. Chuỗi Patch Tối ưu Dataplane (`950-32`..`950-39`)</b></summary>

| Patch | Tối ưu | Xác minh |
| :--- | :--- | :--- |
| `950-32` | Khởi tạo GPON S1 Sleep Window (`GPON_SLEEP_CNT=0xffffffff`, `GPON_SLEEP_GLB_CFG BIT(30)`) | Phần cứng |
| `950-33` | Sửa đơn vị token bucket shift EN7523 WAN egress trTCM (`1024 << shift`: `CBS=5`, `PBS=6`) | Phần cứng |
| `950-34` | Xuất chỉ-đọc 6 thanh ghi QDMA congestion & PSE buffer qua `ethtool -S eth1` | Phần cứng |
| `950-35` | WAN BQL `min_limit=32768`, cô lập OMCI `skip_bql`, sửa `wake_netdev_txqs()`, `dma_wmb()` | Xác minh phần cứng (`v1.1.3-exp1`, `v1.2.0`) |
| `950-36` | Gom `netdev_tx_completed_queue()` theo TX subqueue mỗi NAPI poll ngoài `q->lock` | Xác minh phần cứng + C unit test |
| `950-37` | Bộ phân loại dịch vụ GPON **RCU O(1)** (`vid_map[0..4095]` + slow-path + OOM fallback) | C equivalence test + phần cứng (`v1.2.0`) |
| `950-38` | Chuyển 25 hot-path TX counters sang per-CPU `u64_stats_sync` (tránh contention `atomic64_t`) | Static audit + phần cứng (`v1.2.0`) |
| `950-39` | `dma_sync_single_for_cpu(..., len, dir)` đúng độ dài gói RX (~90% ít cache invalidation) | Source audit + phần cứng (`v1.2.0`) |
| SMP/Sysctl | Gán động IRQ `airoha_eth.0`/`airoha_eth.4` → CPU1 (tách khỏi `mt7915e` trên CPU0) | Xác minh phần cứng (`v1.2.0`) |

</details>

<details>
<summary><b>2b. Giới hạn vận hành & Khuyến nghị cứu hộ (UART / OLT / Offload)</b></summary>

- **OLT khác:** Mới xác minh trực tiếp trên OLT VNPT Nokia ISAM (`generic` profile); các OLT khác (Huawei/ZTE/Alcatel) chưa kiểm thử thực địa.
- **Hardware Offload:** mặc định dùng software flow offload (`flow_offloading=1`). Ô "Hardware flow offloading" trong trang Firewall bật HW NAT, WED và NPU (thử nghiệm; WED và NPU cần firmware NPU của hãng, không kèm theo). Xem [docs/DP4-ACCELERATION.md](docs/DP4-ACCELERATION.md).
- **UART & Recovery:** Bootloader gốc (`G040E500000003`) **không có HTTP/button recovery** — khuyến nghị có sẵn cáp UART (`115200 8N1`) và sao lưu 12 phân vùng MTD trước khi flash lần đầu. OpenWrt Failsafe dùng cổng **LAN 1**, kèm `81_gw040ns_overlay_guard` chống mất cấu hình khi JFFS2 lỗi I/O.

</details>

<details>
<summary><b>3. Danh mục 7 Tài liệu Kỹ thuật (`docs/`)</b></summary>

| Tài liệu | Nội dung |
| :--- | :--- |
| [docs/hardware-and-flash.md](docs/hardware-and-flash.md) | Sơ đồ phần cứng EN7523/EN7571/MT7916, bảng phân vùng 128 MiB SPI-NAND, offset calibration, GPIO/LED & MT7530 |
| [docs/bootloader-and-recovery.md](docs/bootloader-and-recovery.md) | U-Boot gốc (`G040E500000003`), định dạng `HDR2`+FIT, giới hạn RAM `21.97 MiB`, Failsafe (**LAN 1**) & `81_gw040ns_overlay_guard` |
| [docs/installation-and-rollback.md](docs/installation-and-rollback.md) | Sao lưu 12 MTD, cài đặt lần đầu vào Slot B, `sysupgrade`, quay về FW gốc bằng `gw040ns-bootflag stock` |
| [docs/gpon-omci-and-patches.md](docs/gpon-omci-and-patches.md) | Kiến trúc stack GPON/OMCI, danh mục chuỗi patch `950-01`..`950-39`, giải mã VLAN Class 171 & đèn LED |
| [docs/v1.2.0-optimization-report.md](docs/v1.2.0-optimization-report.md) | Báo cáo tối ưu hóa `v1.2.0`, ma trận tăng tốc phần cứng (PPE, BQL, RCU, Per-CPU, WED, DSA) & SQM |
| [docs/en7523-hw-acceleration.md](docs/en7523-hw-acceleration.md) | Tăng tốc phần cứng PPE/NPU/WED (thử nghiệm, mặc định tắt) |
| [docs/mesh-multiwan-ppsk.md](docs/mesh-multiwan-ppsk.md) | Cấu hình EasyMesh (`prplmesh`), Roaming (`usteer`), PPSK (`wpad-openssl`), Multi-WAN & `bridger` |
| [docs/R10-INDEPENDENT-AUDIT.md](docs/R10-INDEPENDENT-AUDIT.md) | Báo cáo kiểm toán độc lập an toàn quang học & boot R10 |

</details>

<details>
<summary><b>4. Ghi nhận & Tham khảo Cộng đồng</b></summary>

- [realldz/econet-42x6-openwrt](https://github.com/realldz/econet-42x6-openwrt) — Nền tảng EN7523 kernel 6.18, xPON/OMCI stack, `omci-agent` & `luci-app-omci`.
- [Sirherobrine23/airoha_kernel](https://github.com/Sirherobrine23/airoha_kernel) & [Cris7015/xr500v-openwrt](https://github.com/Cris7015/xr500v-openwrt) — Tham chiếu thanh ghi GPON/QDMA/S1 sleep trên họ SoC EcoNet/Airoha.
- [ResearcherPT/openwrt-gw040ns](https://github.com/ResearcherPT/openwrt-gw040ns) & [ResearcherPT/vnptmodemresearch](https://github.com/ResearcherPT/vnptmodemresearch) — Nghiên cứu phần cứng, `reservearea` và nền tảng GW040-NS.
- [idiazraz/alphawrt-gn630e](https://github.com/idiazraz/alphawrt-gn630e) & [idiazraz/gn630v-alphawrt](https://github.com/idiazraz/gn630v-alphawrt) — Các bản vá an toàn quang EN7571, O3–O5, OMCC encryption & RX ring.
- [Ming2k8-Coder/GW040-NS_openwrt](https://github.com/Ming2k8-Coder/GW040-NS_openwrt) — Nghiên cứu cộng đồng GW040-NS.

</details>

---

## 🤝 Đóng góp & Contributors

Mọi đóng góp về kernel patch, tối ưu OMCI/GPON, hoặc tài liệu đều được hoan nghênh qua Pull Request.

<a href="https://github.com/gianguyen14/gw040ns-openwrt/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=gianguyen14/gw040ns-openwrt" alt="Contributors" />
</a>

---

## 📄 Giấy phép

Phát hành theo giấy phép **[MIT License](LICENSE)** cho script và tài liệu; bản vá kernel, driver và phần overlay theo giấy phép ghi trong từng tệp (`GPL-2.0-only` hoặc `GPL-2.0-or-later`). Thành phần trong ảnh firmware và cách lấy mã nguồn: [docs/LICENSING.md](docs/LICENSING.md). Logo `igate-logo.png` được vẽ lại vector từ nhãn hiệu sản phẩm VNPT iGate; `openwrt-logo.png` là biểu tượng dự án OpenWrt.

---

## ⚖️ Miễn trừ Trách nhiệm & Pháp lý (Disclaimer)

- **Dự án cộng đồng độc lập:** Kho mã nguồn này là dự án nghiên cứu & phát triển mã nguồn mở độc lập, **không liên kết, không được tài trợ hay chứng thực** bởi VNPT, VNPT Technology, Airoha hay MediaTek. Việc nhắc tên hoặc minh họa nhãn hiệu chỉ nhằm mô tả khả năng tương thích phần cứng, không hàm ý được chủ nhãn hiệu cấp phép.
- **Khuyến nghị sử dụng thiết bị & tuân thủ ISP:** Khuyến nghị chỉ sử dụng trên phần cứng do bạn sở hữu **hoặc được phép sử dụng/sửa đổi**, tuân thủ quy định áp dụng và điều khoản dịch vụ của nhà mạng (ISP), giữ nguyên GPON Serial hợp lệ của thiết bị và không giả mạo định danh trên mạng viễn thông (mục này mang tính khuyến nghị vận hành, không làm thay đổi quyền theo các giấy phép mã nguồn mở).
- **Giấy phép & Không bảo đảm (AS-IS):** Các tệp trong kho mã nguồn được cấp phép theo **[MIT License](LICENSE)** áp dụng cho phần cấp phép MIT; các thành phần tích hợp (như bản vá nhân Linux và gói OpenWrt) tuân theo giấy phép tương ứng của từng thành phần (`GPL-2.0-or-later`, v.v.). Trong phạm vi tối đa được pháp luật và các giấy phép áp dụng cho phép, phần mềm và tài liệu được cung cấp nguyên trạng ("AS IS") không kèm bảo đảm; tác giả và cộng tác viên không chịu trách nhiệm đối với hư hỏng phần cứng (brick), gián đoạn dịch vụ hoặc thiệt hại phát sinh.
