# Handoff — GW040-NS `v1.3.1` (`DP5.6` + `Layout H` `/mnt/ext`)

Ngày chốt: `2027-01-02`.

Tài liệu bàn giao ngắn gọn để tiếp tục phát triển, đóng gói `v1.3.1`, hoặc bảo trì mà không cần đọc lại toàn bộ lịch sử phiên. Chi tiết kỹ thuật và bảng số liệu đầy đủ xem [DP5-AND-LAYOUT-H-REPORT.md](DP5-AND-LAYOUT-H-REPORT.md) và [DP5-PLAN.md](DP5-PLAN.md).

---

## 1. Trạng thái Git & Artifacts (full SHA-256)

| Mục | Nhánh / Tag | Commit (full SHA-256) | Ghi chú |
| :--- | :--- | :--- | :--- |
| Stable hiện tại | `main` / `v1.3.0-gw040ns` | `33d71c8d75e3cd5fd2a60d1c3a9e059a2039ebb75ea5a53551299abbe38703ce` | Không merge DP5/Layout H vào đây khi chưa chốt phát hành |
| DP5.6 | `feat/v1.3.1-dp5` / `v1.3.1-dp5.6-gw040ns` | `fc1b77b02bf11fa41405b2ebc328d2138fe210973d4c2a511dfee03aedfd461e` | Patches `954-01..954-10`, Wi-Fi 5 GHz upload HW offload |
| Audit NAND chỉ-đọc | `v1.3.1-nand-h-inspect-gw040ns` | `968f829a895400d6337daedfcf5bf1b5167a374b31d7de5ab74ac5d960edc37b` | Đã xác minh `0x051c0000..0x06dc0000` sạch 100% `0xFF` |
| Layout H (`/mnt/ext`) | `feat/nand-layout-h-inspect` / `v1.3.1-layout-h-gw040ns` | `f288dfc786245c91847ca4f46e0e9bcb7c8ac2f0474f55b147ca87ce2177c477` | Dựa trên `dp5.6` + `ext_data` `28 MiB` UBIFS tại `/mnt/ext` |
| Báo cáo tổng hợp | `feat/nand-layout-h-inspect` | `e28deb2bf4620d5751ea72a9c8cf8308afa3b2311410f288a17d0c60befbf963` | `docs/DP5-AND-LAYOUT-H-REPORT.md` |

**Local worktrees:**
- `/root/vgp-42x6v1/vgp-gpon-build/dp3-pub` → `feat/v1.3.1-dp5`
- `/root/vgp-42x6v1/vgp-gpon-build/dp3-nand-h` → `feat/nand-layout-h-inspect`

**SHA-256 ảnh đã phát hành (prerelease):**
- `v1.3.1-dp5.6-gw040ns`:
  - `sysupgrade`: `4d0e50858fa67d515c8cf617d14872c90c8b50c8854f65d353160c08a11431b0`
  - `initramfs`: `50c5ed8b8c2c5e88f093a51bdab4073f421d56fc3cf87414b13437280ac86ad9`
- `v1.3.1-layout-h-gw040ns`:
  - `sysupgrade`: `61f868b52efb3dbd5c6046bba18b2477b137fc747f34be43bdea3c3211b2615c`
  - `initramfs`: `cb250e09684bbb0f1f0a0d9f206c8e1f97295fa4bf7ff5439ffc8d717d8dcccf`

---

## 2. Đã xác minh trên silicon thật (`VERIFIED-SILICON`)

- **Core:** GPON O5, OMCI `generic` (`agent-operational: 1`, `bosa-alarms: 0`), PPPoE, Wi-Fi 6, NAND `W25N01KV`, `sysupgrade`, rollback Slot A nguyên vẹn.
- **DP5 Wi-Fi 5 GHz upload HW offload (`en7523_wifi_up=1`, mặc định `0`):**
  - `dp5.4`: `473 / 362 Mbps` và `327 / 308 Mbps` (`+207,953 / +210,966` = **`98.57%`** bypass `PPE1 -> GDM2/GPON`, `table_switches +0`).
  - `dp5.5`: `540 / 333 Mbps` (**`98.40%`** bypass), soak test 22 phút (**`94.28%`** bypass trong 18 phút dùng thật, `0` wipe trong 18 phút, `destroy_inplace_ok 2,272`, `bounce 0`, `overflow 0`, `busy_wait_max_ms 0`, `fault 0`).
  - `dp5.5` triệt tiêu double-wipe khi `gw040ns-accel set wifi_up off` (`1 -> 0` chỉ `+1` wipe, `0 -> 0` là `+0`).
  - `v1.3.1-layout-h` (có `954-10`): `wifi_up_force_cpu 0`, `bound_wifi_upstream 33`, `355,502` gói bypass CPU, `type_mismatch 0`, `fault 0`, `table_switches 3`.
- **Layout H (`/mnt/ext`, `0x051c0000..0x06dc0000`, `28 MiB`, mặc định tắt):**
  - `gap_inspect` (`mtd10`): `29,360,128 B` **100% `0xFF`**, `bad_blocks=0`, `corrected_bits=0`, `ecc_failures=0`.
  - `bmt_pool` (`mtd13`): `128/128` PEB, `RAWB bad_blocks=0` (`0x075e0000`), `BMT entries=0` (`0x07fe0000`), `LINEAR 1:1 CANDIDATE`.
  - `gw040ns-extdata enable`: `200 LEBs` (`24.2 MiB` raw UBI), `df -h /mnt/ext` = **`20.5M` Size / `19.4M` Available**, tự mount lại và giữ nguyên file sau `reboot`.
  - **Lưu ý:** `ext_data` gắn riêng tại `/mnt/ext` (không extroot), nên **LuCI → Software** vẫn hiển thị `/overlay` (`mtd6`, `14.88 MiB`).

---

## 3. Ràng buộc an toàn bắt buộc giữ

- `en7523_wifi_up` và `ext_data` (`/mnt/ext`) **giữ mặc định OFF** trên mọi bản phát hành chung.
- Giữ nguyên toàn bộ guard `BUSY` (5 s grace), fail-closed, và `read-only;` trên `bootloader`, `romfile`, `tclinux` (Slot A), `config`, `userdata`, `safedata`, `reservearea`, `bmt_pool` (và **11/11** phân vùng `read-only;` trên `ramboot` DTB).
- Không sửa/ghi đè `v1.3.0-gw040ns`, không push/commit binary gốc hoặc thông tin cá nhân của modem (luôn chạy `tests/test_secret_scan.sh` và `python3 tests/test_markdown_links.py`).
- Author commit: `Trương Phạm Gia Nguyên <231934554+gianguyen14@users.noreply.github.com>` + `Signed-off-by`; không rút ngắn SHA-256 trong URL GitHub.

---

## 4. Việc nhỏ còn lại (tùy chọn, không chặn sử dụng)

1. **UCI `gw040ns_accel.main.wifi_up`** (mặc định `0`) trong `gw040ns-hwnat` — cho phép tự bật `wifi_up` sau reboot mà không cần `/etc/rc.local`.
2. **Mock `dmesg` trong `tests/test_accel_preflight.sh`** — sửa 4 false-FAIL của `gw040ns-wifi-check` khi máy host có dòng lỗi kernel không liên quan.
3. **Theo dõi dài hạn `954-10` (`type_mismatch`)** và slot khóa cứng `wifi_diag_unb_l2b` — nguyên nhân gốc khiến `dp5.3` từng rơi vào `L2B ^ 0x0294` (`24 Mbps`) vẫn giữ nhãn `HYPOTHESIS`.
4. **Đóng gói phát hành `v1.3.1`:** quyết định có hợp nhất `feat/nand-layout-h-inspect` (đã bao gồm `feat/v1.3.1-dp5`) vào release `v1.3.1` hay tách riêng.

---

## 5. Lệnh kiểm tra nhanh

```sh
# Kiểm tra toàn bộ repo trước khi commit
bash tests/test_secret_scan.sh
python3 tests/test_markdown_links.py
bash tests/test_dts_compile.sh
bash tests/test_extdata.sh
bash tests/test_patch_series.sh

# Kiểm tra nhanh trên modem
gw040ns-accel status | grep -E 'wifi_up|switches on|fault|table_sw|type_mismatch'
gw040ns-extdata status
```
