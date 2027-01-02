# GW040-NS `v1.3.1` — Báo cáo tổng hợp DP5 & Layout H (`/mnt/ext`)

Tài liệu tổng hợp toàn bộ thay đổi mã nguồn (`diff`), bằng chứng kiểm thử và kết quả xác minh trên phần cứng thật từ **`v1.3.0-gw040ns`** (`33d71c8d75e3cd5fd2a60d1c3a9e059a2039ebb75ea5a53551299abbe38703ce`) đến **`v1.3.1-dp5.6-gw040ns`** và **`v1.3.1-layout-h-gw040ns`**.

> **Nhãn bằng chứng sử dụng:**
> - `VERIFIED-SILICON`: đo trực tiếp trên modem GW040-NS thật.
> - `VERIFIED-STOCK-RE`: đối chiếu từ module/firmware gốc của thiết bị.
> - `SOURCE-VERIFIED`: kiểm chứng từ mã nguồn/diff/patch series.
> - `MODEL-TESTED`: kiểm chứng trên QEMU / harness cô lập.
> - `HYPOTHESIS`: giả thuyết chưa đủ bằng chứng kết luận gốc.

---

## 1. Bản đồ nhánh, tag và commit (`SHA-256`)

| Tag / Nhánh | Commit (full SHA-256) | Nội dung chính |
| :--- | :--- | :--- |
| `main` / `v1.3.0-gw040ns` | `33d71c8d75e3cd5fd2a60d1c3a9e059a2039ebb75ea5a53551299abbe38703ce` | Bản phát hành ổn định v1.3.0 (không merge DP5/Layout H) |
| `v1.3.1-dp5-gw040ns` | `848d5e82062f7d6bcd4db4b4b9995e6bcbb40433e1e8b03d94763b3bf6d9adb0` | Nền tảng DP5 (`954-01..954-04`), giảm wipe, BUSY grace, Wi-Fi fault isolation |
| `v1.3.1-dp5.1-gw040ns` | `23dc6039122e0a9bc7d9bd6e29f2edcef62d64323d350bb310b7cca524e1b90c` | `954-05`: chấp nhận ingress `br-lan` cho Wi-Fi upload khi bật WED |
| `v1.3.1-dp5.2-gw040ns` | `f4237ee59876cffeb3173fe7560b9eeedc148b94737a6e4681a6918c8c7b21d4` | `954-06`: ghi `tcont` vào `AIROHA_FOE_IB2_NBQ` cho luồng GPON upstream |
| `v1.3.1-dp5.3-gw040ns` | `a49c92cc348114b9c835d7d884acb272fcc9fe9216dcc57f46ada7c8a67f1710` | `954-07`: đồng bộ `FE_LAN_MAC` với MAC của `br-lan` (`LAN upstream` HW offload) |
| `v1.3.1-dp5.4-gw040ns` | `b01c6c69493fa4e2555f96d21a2e6e5887eec7fd2189910f963ad05ceb3f3c03` | `954-08`: chẩn đoán chỉ-đọc `ppe_diag_regs`, `fe_diag_regs`, `fe_npu_regs`, `wifi_diag_*` |
| `v1.3.1-dp5.5-gw040ns` | `fdb0afd24ab970bfbd55e6c8442baff647b79a5dc71943bee520c63ba0320e34` | `954-09`: idempotent `wifi_up`/`wifi_cpu`, triệt double-wipe, khóa slot `wifi_diag_unb_l2b` |
| `v1.3.1-dp5.6-gw040ns` (`feat/v1.3.1-dp5`) | `fc1b77b02bf11fa41405b2ebc328d2138fe210973d4c2a511dfee03aedfd461e` | `954-10`: từ chối commit khi `STATE_UNBIND` có `hw_type != sw_type` (`type_mismatch`) |
| `v1.3.1-nand-h-inspect-gw040ns` | `968f829a895400d6337daedfcf5bf1b5167a374b31d7de5ab74ac5d960edc37b` | Mở `gap_inspect` (`28 MiB`) và `bmt_pool` (`16 MiB`) chỉ-đọc để kiểm toán trên silicon |
| `v1.3.1-layout-h-gw040ns` (`feat/nand-layout-h-inspect`) | `f288dfc786245c91847ca4f46e0e9bcb7c8ac2f0474f55b147ca87ce2177c477` | Đổi `gap_inspect` → `ext_data` (`28 MiB` UBI/UBIFS tại `/mnt/ext`, mặc định tắt) |

---

## 2. Diff `v1.3.0-gw040ns..feat/v1.3.1-dp5` (`45 files, +3833/-168`)

### 2.1. Chuỗi patch kernel `954-01..954-10` (`upstream/series/09-en7523-ppe-offload-experimental/SERIES.txt`)

| Patch | Mục đích chính | Mức xác minh |
| :--- | :--- | :--- |
| `954-01` | Giữ nguyên cấu hình PSE reservations mặc định của chip EN7523 | `SOURCE-VERIFIED` |
| `954-02` | Giới hạn `en7523_tx_fc` chỉ áp dụng cho phía LAN | `SOURCE-VERIFIED` |
| `954-03` | Bổ sung công tắc `en7523_wifi_up` (mặc định `0` = tắt) đưa Wi-Fi upload qua `NPU -> QDMA0 TX ring 6 -> PPE1 -> GDM2/GPON`, giữ đồng bộ `FORCE_TO_CPU` trước khi dừng/quiesce PPE | `VERIFIED-SILICON` |
| `954-04` | Bộ đếm `quiesce_*`, gộp `flow_block_released()`, xóa in-place DRAM FOE có kiểm chứng sau 25 ms (`destroy_inplace_*`, fallback xóa bảng nếu bounce/overflow), và chờ `BUSY` grace tối đa 5 s trước khi khóa lỗi | `VERIFIED-SILICON` |
| `954-05` | Chấp nhận `br-lan` làm ingress khi WED bật (`DEV_PATH_MTK_WDMA` xóa `info->indev`), thêm bộ đếm `wifi_up_from_br`/`wifi_up_match`/`wifi_up_commit_err` | `VERIFIED-SILICON` |
| `954-06` | Ghi `xi.tcont` vào `AIROHA_FOE_IB2_NBQ` (`ib2[4:0]`) cho luồng GPON upstream IPv4/IPv6 (tránh nghẽn PSE GDM2 OQ 0 không có OLT grant) | `VERIFIED-SILICON` + `VERIFIED-STOCK-RE` |
| `954-07` | Bật `IFF_LIVE_ADDR_CHANGE` và đồng bộ `REG_FE_LAN_MAC_H/LMIN/LMAX` theo MAC giao diện L3 LAN (`br-lan`), tránh PPE1 phân loại nhầm toàn bộ traffic upstream thành `L2B` | `VERIFIED-SILICON` + `VERIFIED-STOCK-RE` |
| `954-08` | Thêm chẩn đoán chỉ-đọc trong `/sys/kernel/debug/ppe/en7523_accel`: `ppe_diag_regs`, `fe_diag_regs`, `fe_npu_regs` và snapshot `wifi_diag_*` | `VERIFIED-SILICON` |
| `954-09` | Idempotent cho `en7523_wifi_up_set()` / `en7523_wifi_cpu_set()`; gỡ `AIROHA_FLOW_FROM_WIFI` trước `sync_flush()` khi tắt `wifi_up`; thêm slot khóa cứng `wifi_diag_unb_l2b` (slot 4) | `VERIFIED-SILICON` |
| `954-10` | Khi `STATE_UNBIND`, từ chối commit nếu `hw_type(hwe->ib1) != sw_type(e->data.ib1)`, giữ flow trong `pending_flows` và tăng bộ đếm `type_mismatch` | `MODEL-TESTED` (`type_mismatch 0` trên QEMU) |

### 2.2. Các thành phần đi kèm
- **Driver NPU & mt76:** `airoha_npu_en7523.c`, `en7523_npu.h`, `104-mt7915-en7523-npu-rx.patch` (chuyển `info` / `FOE` / `CRSN` từ host RX descriptor sang `mt7915_npu_check_ppe()`, bổ sung bộ đếm `bandX_foe_valid`, `bandX_crsn_hit`, `bandX_info_last`).
- **Userspace:** `gw040ns-accel` (công tắc `wifi_up`, không reload `fw4` khi trạng thái không đổi hoặc sau `wifi off`/`wifi_up off`, cô lập lỗi HW NAT để không kéo rơi Wi-Fi khi `force_to_cpu=1` và NPU khỏe), `99_gw040ns_defaults` (đồng bộ MAC `eth0` theo `$base_mac`), `scripts/fe-read/`.
- **Kiểm thử & Twin:** mở rộng `tests/ppe/{driver.inc,extract.py,harness.c,shim.h}`, `tests/test_accel_preflight.sh`, `tests/test_patch_series.sh`, `tests/twin/hil_*.py`.

### 2.3. Bằng chứng silicon DP5 (`VERIFIED-SILICON`)

| Phiên bản | Tốc độ (Down / Up) | Gói GPON TX tổng delta | Qua CPU (`xpon_tx_qdma_enq`) | Bypass `PPE1 -> GDM2/GPON` | Wipe khi tải (`table_switches`) | `fault` / `OMCI` |
| :--- | :---: | ---: | ---: | ---: | :---: | :---: |
| `dp5.4` lượt 1 | `473 / 362 Mbps` | — | — | `16/16` exact `5T` | `5` (cộng toggle) | `0` / `O5` |
| `dp5.4` lượt 2 (delta) | `327 / 308 Mbps` | `+210,966` | `+3,013` (`1.43%`) | **`+207,953` (`98.57%`)** | `23 -> 23` (`+0`) | `0` / `O5` |
| `dp5.5` speedtest (delta) | `540 / 333 Mbps` | `+188,403` | `+3,011` (`1.60%`) | **`+185,392` (`98.40%`)** | `8 -> 8` (`+0`) | `0` / `O5` |
| `dp5.5` soak 22 phút (18p sau test) | dùng thực tế | `+808,921` | `+46,252` (`5.72%`) | **`+762,668` (`94.28%`)** | `8 -> 8` (`+0` / 18p) | `0` / `O5`, `bosa-alarms: 0` |

**Chi tiết quan trọng đã xác minh:**
- Double-wipe khi `gw040ns-accel set wifi_up off` đã được triệt tiêu trên `dp5.5` (`1 -> 0` chỉ `+1` wipe, `0 -> 0` là `+0`, `quiesce_events +0`).
- `destroy_inplace_ok` đạt `2,272` (`bounce 0`, `overflow 0`, `busy_wait_max_ms 0`, `quiesce_destroy 0`).
- Slot `wifi_diag_unb_l2b` bắt được nguyên nhân thrash `324` lần/18 phút trên `phy2-ap1` (`sw=0x2790/0x2791`, DMAC thuộc router phụ trên `br-lan` khác `FE_LAN_MAC`, khiến `PPE1` phát `ty=2` `L2B` còn Linux ghi đè `ty=0` `IPv4 5T`), dẫn tới bản vá `954-10`.

**Chưa đóng / giữ mặc định tắt:**
- `en7523_wifi_up` vẫn giữ **OFF mặc định**.
- Nguyên nhân gốc khiến `dp5.3` từng rơi vào `L2B ^ 0x0294` (`24 Mbps`) trong khi `dp5.4` và `dp5.5` không tái phát vẫn là `HYPOTHESIS` (cần tiếp tục theo dõi `wifi_diag_unb_l2b`).
- `954-10` chưa được ghi nhận delta `type_mismatch > 0` trên silicon thật.

---

## 3. Diff `feat/v1.3.1-dp5..feat/nand-layout-h-inspect` (`7 files, +209/-12`)

### 3.1. File thay đổi
- `overlay/target/linux/airoha/dts/en7523-vnpt-gw040ns.dts`: thêm `ext_data` (`0x051c0000`, `0x01c00000` = `28 MiB`) và `bmt_pool` (`0x07000000`, `0x01000000` = `16 MiB`, **`read-only;`**).
- `overlay/target/linux/airoha/dts/en7523-vnpt-gw040ns-ramboot.dts`: khóa **`read-only;`** cả `ext_data` (tổng **11/11** phân vùng SPI-NAND đều `read-only;` trên RAM-boot).
- `overlay/target/linux/airoha/en7523/base-files/etc/init.d/gw040ns-extdata`: `START=95` (cuối userspace, **không** chạy trong `preinit`, không `extroot`/`pivot_root`), mặc định tắt.
- `overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-extdata`: lệnh `status|enable|disable|mount|unmount`, kiểm tra chính xác kích thước `29360128 B`, tự gỡ sạch khi attach/mount lỗi.
- `scripts/verify-hdr2-fit.py`, `tests/test_dts_compile.sh`, `tests/test_extdata.sh`: kiểm tra bất biến an toàn DTS/RAM-boot và script.

### 3.2. Kết quả kiểm toán & xác minh silicon (`VERIFIED-SILICON`)
1. **Kiểm toán chỉ-đọc (`v1.3.1-nand-h-inspect-gw040ns`):**
   - `gap_inspect` (`mtd10`, `29,360,128 B` = `224` PEB): `bad_blocks=0`, `corrected_bits=0`, `ecc_failures=0`, **`tr -d '\377' < /dev/mtd10ro | wc -c` = `0`** (100% `0xFF`).
   - `bmt_pool` (`mtd13`, `128/128` PEB): `RAWB/BBT` hợp lệ tại `phys_blk=943` (`0x075e0000`, `bad_blocks=0`), `BMT` hợp lệ tại `phys_blk=1023` (`0x07fe0000`, `entries=0`), `VERDICT: LINEAR 1:1 CANDIDATE`.
   - Hiệu chuẩn gốc nguyên vẹn: `MT7916 EEPROM = 0x7916`, `EN7571 BoB = 0x07050701`, `bootflag = 0x31`.
2. **Hoạt động thực tế (`v1.3.1-layout-h-gw040ns`):**
   - Mặc định: `enabled_flag: no (default off)`, `mounted: no`.
   - `gw040ns-extdata enable`: tạo volume UBI động `200 LEBs` (`24.2 MiB`), mount `/dev/ubi0_0` tại **`/mnt/ext`**.
   - `df -h /mnt/ext`: **`20.5M` Size / `19.4M` Available**, khớp dự đoán Digital Twin (`20.47 MiB`).
   - **Bền vững qua reboot:** file test ghi trước `reboot` đọc lại nguyên vẹn sau khi khởi động lại, `/mnt/ext` tự mount, `bad_blocks=0`, `ecc_failures=0`.
   - **Lưu ý hiển thị:** vì `ext_data` gắn riêng tại `/mnt/ext` (không thay thế `/overlay` `mtd6`), trang **LuCI → Software** vẫn hiển thị `mtd6` (`14.88 MiB`). Dữ liệu `/mnt/ext` được tách biệt và sống sót qua `sysupgrade` lẫn rollback về Slot A.

---

## 4. Tóm tắt kiểm chứng tự động
- **DP5.6 (`fc1b77b`):** `test_ppe_gate_source.sh` (ASan/UBSan + 600 fuzz + negative controls `rc3`/`test2`), `test_patch_series.sh` (117/117, `--fuzz=0` round-trip 48 patch / 21 file), `driver.inc` byte-identical, QEMU HIL **6/6** (`ipv6`, `validate`, `down`, `gpon`, `wifi`, `waccel` đều `rc=0`).
- **Layout H (`f288dfc`):** `test_extdata.sh`, `test_dts_compile.sh`, `verify-hdr2-fit.py` (cả 2 ảnh, 11/11 phân vùng RO trên RAM-boot), `test_secret_scan.sh`, QEMU `validate` (`rc=0`, 99 s).
- **Ghi chú trung thực:** trong `test_accel_preflight.sh`, 4 assertion của `gw040ns-wifi-check` đọc `dmesg` thật của máy host Linux (có 1 dòng lỗi kernel của host không liên quan) nên trả `FAIL` trong môi trường đó.

Xem chi tiết nhật ký từng bước của DP5 tại [DP5-PLAN.md](DP5-PLAN.md).
