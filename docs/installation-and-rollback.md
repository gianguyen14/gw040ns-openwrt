# Hướng dẫn Sao lưu, Cài đặt Slot B, Nâng cấp (`sysupgrade`) & Phục hồi

> [!CAUTION]
> **Khuyến nghị an toàn bắt buộc trước lần cài đầu tiên**:
> - U-Boot gốc không có auto-rollback nếu Linux bị treo giữa chừng sau khi `bootm` đã chạy, và TFTP trong 3 giây `bootdelay` bị giới hạn race-condition (xem [bootloader-and-recovery.md](bootloader-and-recovery.md)).
> - **Không đổi `bootflag` lần đầu trên modem Internet chính** nếu bạn chưa sao lưu đủ 12 phân vùng MTD và chưa có phương án dự phòng (dây **USB-TTL 3.3V UART** hoặc modem dự phòng).

---

## 1. Bước Bắt buộc (Cài lần đầu): Sao lưu Toàn bộ 12 Phân vùng MTD

Thực hiện qua SSH vào firmware gốc VNPT trước khi thay đổi bất kỳ phân vùng nào:

```bash
mkdir -p gw040ns-backup
ssh -o HostKeyAlgorithms=+ssh-rsa admin@192.168.1.1 "cat /proc/mtd" > gw040ns-backup/partitions.txt
for i in $(seq 0 11); do
    echo "Dumping mtd${i}..."
    ssh -o HostKeyAlgorithms=+ssh-rsa admin@192.168.1.1 "cat /dev/mtd${i}" > "gw040ns-backup/mtd${i}.bin"
done
sha256sum gw040ns-backup/mtd*.bin > gw040ns-backup/SHA256SUMS
```

Giữ bản sao lưu này ở nơi an toàn (đặc biệt là `mtd0`, `mtd1`, `mtd2`, `mtd3` và `mtd11` chứa hiệu chuẩn Wi-Fi/quang riêng của từng máy).

---

## 2. Thử nghiệm An toàn Trên RAM Trước (Tùy chọn khi có UART)

Ảnh `openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin` (tải tại trang Releases):
- Giải nén **`< 21.97 MiB`** (`~17.55 MiB`), boot an toàn tại `loadaddr = 0x81800000`, 0 byte chồng lấn RAM.
- **Khóa `read-only` 100% toàn bộ 10 phân vùng SPI-NAND** (kể cả `tclinux_slave`, `bootflag`, và `bmt_pool` `0x07000000..0x08000000`).
- Không tự nạp driver GPON/Wi-Fi khi khởi động.

```text
# Trong shell U-Boot qua UART:
tftpboot 0x81800000 openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin
bootm 0x81800000
```

Sau khi vào được SSH trên RAM, chạy kiểm tra BMT/BBT & calibration chỉ-đọc:
```sh
gw040ns-bmt-inspect
```

---

## 3. Cài đặt OpenWrt Lần Đầu vào Slot B (`tclinux_slave`) từ SSH FW Gốc

> **Lưu ý cú pháp `/userfs/bin/mtd` gốc của VNPT**: Binary này dùng `atoi()` nên **mọi tham số `<length>` và `<offset>` BẮT BUỘC phải là số thập phân (DECIMAL)** — tuyệt đối không nhập hex `0x200000`!

1. **Rút dây nhảy quang khỏi modem.** Tải `openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin` (từ bản **`v1.2.0-gw040ns`**), đối chiếu SHA-256 trên máy tính (`fe10e4dc611a739e649856250340f99f4f61a268afac1674c9e7939b498f97d2`), chép vào `/tmp/openwrt.bin` trên modem và kiểm tra header `HDR2`:
   ```sh
   ls -l /tmp/openwrt.bin
   head -c 4 /tmp/openwrt.bin; echo        # PHẢI in ra: HDR2
   /userfs/bin/mtd readflash /tmp/bf_now 1 2097152 reservearea
   cat /tmp/bf_now; echo                   # PHẢI in ra: 0 (đang ở Slot A)
   ```
2. **Ghi vào Slot B (`tclinux_slave`, không chạm Slot A `tclinux`) và đối chiếu byte-for-byte**:
   ```sh
   SZ=$(wc -c < /tmp/openwrt.bin)
   /userfs/bin/mtd writeflash /tmp/openwrt.bin "$SZ" 0 tclinux_slave
   /userfs/bin/mtd readflash /tmp/verify.bin "$SZ" 0 tclinux_slave
   cmp /tmp/openwrt.bin /tmp/verify.bin && echo ">>> VERIFY SLOT B OK <<<"
   rm -f /tmp/verify.bin /tmp/openwrt.bin
   ```
3. **Chuyển `bootflag` sang Slot B (`1`) tại đúng offset thập phân `2097152` (= `0x200000`) và xác minh EEPROM nguyên vẹn**:
   ```sh
   printf '1' > /tmp/bf_1
   /userfs/bin/mtd writeflash /tmp/bf_1 1 2097152 reservearea
   /userfs/bin/mtd readflash /tmp/bf_chk 1 2097152 reservearea
   cat /tmp/bf_chk; echo                   # PHẢI in ra: 1
   /userfs/bin/mtd readflash /tmp/ee_chk 2 311296 reservearea
   hexdump -C /tmp/ee_chk                  # PHẢI thấy: 16 79 (MT7916 EEPROM nguyên vẹn)
   sync && reboot
   ```
4. Sau khi OpenWrt khởi động (IP mặc định `192.168.1.1`), kiểm tra `/sys/class/optical_frontend/*/calibrated` = `1`, cấu hình GPON Serial & PPPoE theo [README.md](../README.md#4-thiết-lập-nhanh-sau-khi-cài-openwrt-gpon--pppoe-vnpt), rồi cắm dây quang và chạy `gw040ns-validate`.

---

## 4. Nâng cấp từ OpenWrt Cũ (`v1.0.x` / `v1.1.x`) lên `v1.2.0-gw040ns`

Khi modem đã chạy OpenWrt ở Slot B, bạn nâng cấp trực tiếp bằng `sysupgrade` chuẩn của OpenWrt (giữ nguyên cấu hình, tự động kiểm định định dạng `HDR2`+FIT trước khi ghi):

### Cách A — Qua giao diện Web (LuCI)
1. Tải `openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin` và kiểm tra SHA-256 trên máy tính:
   ```text
   fe10e4dc611a739e649856250340f99f4f61a268afac1674c9e7939b498f97d2
   ```
2. Vào **System → Backup / Flash Firmware → Flash image...**, chọn file vừa tải, giữ tùy chọn **Keep settings** và bấm **Continue**.
3. Chờ modem khởi động lại (~45 giây để dịch vụ `START=99` đưa GPON lên O5).

### Cách B — Qua SSH
```sh
# Chép firmware vào /tmp trên modem rồi kiểm tra SHA-256 trước khi flash:
sha256sum /tmp/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin
# Khớp: fe10e4dc611a739e649856250340f99f4f61a268afac1674c9e7939b498f97d2

sysupgrade /tmp/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin
```

### Kiểm chứng sau khi nâng cấp
Chờ ~45 giây sau reboot, đăng nhập SSH và chạy script kiểm định tích hợp sẵn:
```sh
gw040ns-validate
```
Kết quả chuẩn trên phần cứng thật: **`PASS=9, WARN=0, FAIL=0`** (kiểm tra đủ GPON O5, OMCI `generic`, 0 cảnh báo quang, hạch toán QDMA 1:1, 0 DMA error, 8/8 WAN BQL `limit_min=32768`, SMP IRQ affinity CPU1, RAM trống và bảng phân vùng dual-slot nguyên vẹn).

---

### Bản thử nghiệm `v1.3.0-rc3` (prerelease)

Chưa chạy trên phần cứng thật: chỉ dùng khi bạn có sẵn cáp UART và bản sao lưu 12 phân vùng. Lấy SHA-256 từ tệp `SHA256SUMS` của chính bản phát hành đó. Lệnh nâng cấp giống Cách B.

- Từ `v1.2.0` lên: cấu hình được giữ nguyên, chỉ Slot B bị ghi (đã thử trên bộ mô phỏng).
- `sysupgrade` từ chối khi `/overlay` đang nằm trong RAM; xem mục 6.1.
- Quay lại `v1.2.0`: `sysupgrade -F` với ảnh `v1.2.0`. Bản cũ đặt lại hostname, múi giờ, OLT profile và MAC về mặc định ở lần khởi động đầu, nên hãy sao lưu trước: `sysupgrade -b /tmp/backup.tar.gz`.
- HW NAT, WED và NPU tắt mặc định và tắt lại sau mỗi lần khởi động. Đừng bật trên đường truyền đang dùng.

---

## 5. Quay về Firmware Gốc VNPT trong 1 Lệnh (từ OpenWrt)

Slot A (`tclinux`) và toàn bộ dữ liệu gốc luôn được giữ nguyên ở chế độ `read-only`. Để quay lại 100% firmware VNPT gốc:

```sh
gw040ns-bootflag status    # Kiểm tra slot hiện tại
gw040ns-bootflag stock     # Đọc-sửa-ghi trọn 128 KiB eraseblock bootflag (0x06fc0000) + cmp verify
reboot                     # Khởi động lại vào Slot A (FW gốc VNPT)
```

*(Bạn cũng có thể dùng `gw040ns-bootflag set 0` hoặc `gw040ns-bootflag toggle` — script luôn từ chối ghi nếu đang ở chế độ RAM-boot hoặc nếu kích thước/offset phân vùng `bootflag` sai khác `0x06fc0000` / `128 KiB`).*

---

## 6. Cứu hộ OpenWrt Failsafe (Cổng LAN 1) & Bảo vệ `/overlay`

### 6.1. Chế độ Bảo vệ Không Xóa Cấu hình (`81_gw040ns_overlay_guard`)
Nếu mất điện đột ngột làm phân vùng JFFS2 (`rootfs_data`, `mtd6`) gặp lỗi I/O khi mount:
- Hook preinit `/lib/preinit/81_gw040ns_overlay_guard` **tuyệt đối không tự động xóa (`firstboot`) cấu hình người dùng**.
- Thay vào đó, hệ thống tự chuyển sang `ramoverlay` tạm (tạo cờ `/tmp/.gw040ns-overlay-fallback`) để LAN `192.168.1.1`, DHCP, SSH và LuCI vẫn truy cập được, đồng thời đưa `gw040ns-gpon-guard` vào GPON Safe Mode (đèn Power nhấp nháy chậm `500ms`, đèn LOS nhấp nháy nhanh `150ms`) để bạn kiểm tra log hoặc sao lưu/sửa lỗi chủ động.

**Biết overlay đang nằm trong RAM hay trên NAND (từ v1.3.0-rc2):**
```sh
grep ' /overlay ' /proc/mounts                 # /dev/mtdblockN ... jffs2 = trên NAND
ls /tmp/.gw040ns-overlay-fallback 2>/dev/null  # có file này = đang chạy trong RAM
```
Khi overlay nằm trong RAM, mọi thay đổi mất sau khi khởi động lại, và `sysupgrade` sẽ từ chối: nâng cấp lúc này sẽ ghi đè cấu hình thật trên NAND bằng cấu hình tạm trong RAM. Sao lưu phân vùng trước, chép file ra ngoài, rồi mới dùng `sysupgrade -F`:
```sh
N=$(sed -n 's/^mtd\([0-9]*\):.*"rootfs_data".*/\1/p' /proc/mtd)
dd if=/dev/mtdblock$N of=/tmp/rootfs_data.bin
```

### 6.2. Vào OpenWrt Failsafe Thủ công (Đã xác minh trên phần cứng thật)
Nếu bạn cấu hình sai mạng/firewall dẫn đến mất kết nối LAN/Wi-Fi:
1. Cắm dây mạng trực tiếp từ máy tính vào **cổng LAN 1** của GW040-NS *(Failsafe chỉ lắng nghe trên **LAN 1**, không dùng LAN 2–4)*.
2. Đặt IP tĩnh trên máy tính: **`192.168.1.2`**, subnet mask **`255.255.255.0`** (không cần gateway).
3. Cấp nguồn lại cho modem; khi đèn LED bắt đầu nhấp nháy lúc khởi động, nhấn nhả liên tục nút **Reset** vài lần cho tới khi đèn nhấp nháy nhanh.
4. Đăng nhập SSH (không cần mật khẩu trong Failsafe):
   ```sh
   ssh root@192.168.1.1
   ```
5. Trong shell Failsafe:
   - Thử mount cấu hình cũ để sửa lỗi thủ công:
     ```sh
     mount_root
     # Kiểm tra/sửa /etc/config/network hoặc /etc/config/firewall, sau đó reboot
     ```
   - Nếu `mount_root` báo `I/O error` (JFFS2 hỏng nặng do mất điện) và bạn muốn khôi phục sạch về mặc định OpenWrt:
     ```sh
     firstboot -y && reboot
     ```
   - Hoặc quay thẳng về Firmware gốc VNPT từ Failsafe:
     ```sh
     gw040ns-bootflag stock && reboot
     ```
