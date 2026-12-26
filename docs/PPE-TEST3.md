# v1.3.0-ppe-test2: sửa HW NAT (PPE) sau lần thử trên modem thật

**Bản này thay test1. Không bật HW NAT trên test1:** test1 dừng engine khi gói vẫn được gửi vào nó, nên
mạng có thể mất sau khi tắt HW NAT, kể cả khi hết giờ thử.

Đây là bản **thử nghiệm**, không phải release và không thay thế bản ổn định. HW NAT, WED
và NPU vẫn tắt mặc định. Trên modem mới chỉ có test1 với HW NAT tắt (13 PASS). **HW NAT: hardware validation pending.**

Nhãn: `VERIFIED-HW` (đọc trên modem), `VERIFIED-SRC` (đọc trong mã nguồn),
`VERIFIED-STOCK-RE` (dịch ngược `hw_nat.ko` gốc), `MODEL-TESTED` (chỉ mô hình/QEMU),
`INFERRED` (suy luận).

## 1. Nguyên nhân

### 512 "stale entries" không phải là 512 luồng cũ

| Dữ kiện trên modem (`VERIFIED-HW`) | Ý nghĩa trong mã rc3 (`VERIFIED-SRC`) |
|---|---|
| `last_stale=512` | 512 là số entry SRAM. `count_live()` gặp một lần đọc SRAM timeout là tính cả 512 entry là còn sống |
| `bound=512`, `bound_gpon_upstream=0` | `scan()` tính mỗi entry không đọc được là `bound` |
| `flushed_entries=0` | bước xóa không thấy entry nào đang BIND. Nếu SRAM chứa rác thật thì số này phải lớn hơn 0 |
| `wipe_retry=2`, `flush_verify_fail=1` | thử đủ 3 lần, lần nào cổng SRAM cũng không trả lời |

Driver rc3 nguyên bản cho ra đúng bộ số này khi cổng SRAM không trả lời (`MODEL-TESTED`:
`tests/ppe/driver-rc3.inc`, và ảnh rc3 thật trong QEMU).

### Vì sao cổng SRAM không trả lời

Driver rc3 đọc SRAM khi engine đã dừng (`EN=0`). Module gốc chỉ dùng cổng này khi
`EN=1` và bảng SRAM đang bật (`VERIFIED-STOCK-RE`).

Test1 trên modem cho biết thêm: engine **đang chạy từ lúc boot** (`engine 1`, `ready 0`, `VERIFIED-HW`). Vì vậy lệnh ghi SRAM lúc boot
thành công không nói gì về `EN=0`; bản báo cáo trước loại nhầm giả thuyết đầu.

| Giả thuyết | Khớp với modem? |
|---|---|
| Mọi truy cập cần `EN=1` | Khớp: ảnh rc3 trong QEMU cho đúng trạng thái, và mất mạng (`MODEL-TESTED`) |
| Chỉ lệnh đọc cần `EN=1` | Khớp trạng thái |
| Cổng cần bảng SRAM bật, và bảng này bật sẵn sau reset | Chỉ khớp một phần |

Bản sửa không phụ thuộc giả thuyết nào đúng. `gw040ns-ppe-diag port`
đo trực tiếp trên modem.

### Các lỗi khác

| Triệu chứng | Nguyên nhân |
|---|---|
| Báo enable thành công khi `engine=0` | Ghi `1` không khởi tạo gì trước khi có luồng đầu tiên nên không thể báo lỗi; script chỉ nhìn kết quả lệnh ghi |
| Firewall `hw=1` còn sau reboot | Script boot **chưa từng chạy**: `USE_PROCD=0` vẫn bị `rc.common` coi là bật procd, và procd thay thế hàm `start()`. Đã tái hiện bằng ảnh rc3 |
| Disable thất bại | Hệ quả của cùng lỗi cổng SRAM |
| Preflight nhận nhầm SQM | Coi mọi `clsact` là QoS, kể cả `clsact` rỗng của bridger |

### Vì sao mất Internet

Trên modem, khi HW NAT chưa từng bật (`VERIFIED-HW`): engine chạy, và `gdm1_fwd`/`gdm2_fwd` kết thúc bằng `4444`, tức mọi gói từ LAN và
GPON đi qua PPE rồi mới tới CPU. rc3 dừng engine nhưng vẫn để gói đi vào đó. Module gốc không bao giờ làm vậy: nó chuyển gói sang
cổng CPU trước khi dừng engine (`VERIFIED-STOCK-RE`).

Khi mô hình có engine chạy sẵn và một PPE đã dừng làm mất gói, ảnh rc3 thật cho lại cả trạng thái lỗi lẫn việc mất mạng: 0/30 gói được
trả lời. Riêng điều "PPE đã dừng làm mất gói" trên chip là `INFERRED`; bước 3 dưới đây kiểm tra đường tránh PPE trước khi bật HW NAT.
Tài liệu cũ ghi v1.2.0 chạy với `EN=0` là sai và đã được sửa.

### Đã kiểm tra, không thấy lỗi

Entry 64 byte, 512 entry SRAM + 16384 DRAM, mã hóa trạng thái, căn lề và bộ nhớ DMA coherent của bảng:
khớp module gốc (`VERIFIED-STOCK-RE`, `VERIFIED-SRC`). Chế độ hash khác bản gốc ở ba bit; giữ nguyên và
ghi lại ở H-32 vì phần mềm tính chỉ số entry theo chế độ hiện tại.

## 2. Thay đổi

Driver, patch `950-90`:

- Cổng SRAM chỉ được dùng khi `EN=1` và bảng SRAM bật. Lúc đó engine chỉ thấy một bảng DRAM
  rỗng dành riêng, bind bị từ chối, không học luồng mới. Xóa, đọc lại và tự kiểm tra vẫn đủ như cũ.
- "Không đọc được" đếm riêng (`last_unreadable`), không lẫn với "còn BIND" (`last_stale`).
- Ghi `1` khởi tạo ngay và chỉ thành công khi engine thật sự chạy.
- Trước khi dừng engine, gói từ LAN và GPON được chuyển thẳng tới cổng CPU. Mở lại một cổng mạng trong lúc đó cũng vậy.
- Tắt HW NAT là trả phần cứng về đúng như lúc boot: engine chạy, bảng, 13 thanh ghi và đường gói, rồi đọc lại để xác minh.
- Khi PPE lỗi: engine dừng, gói đi thẳng tới CPU cho đến khi reboot.
- Lỗi thì khóa PPE đến khi reboot, tắt công tắc, ghi rõ lý do (`fault_reason`).
- Thêm các giá trị module gốc có đặt mà rc3 thiếu: giới hạn bind, danh sách giao thức IP, vài bit `PPE_GLO_CFG`.
- Đọc trạng thái không còn in 512 dòng lỗi ra console.

`gw040ns-accel`:

- `enable [GIÂY]`: chạy thử 180 giây, rồi tự tắt nếu không có `gw040ns-accel keep`.
- `hw=1` chỉ nằm trong `/tmp`, không ghi xuống flash. Script boot giờ chạy thật.
- Một tiến trình nền đưa firewall về phần mềm khi kernel dừng PPE.
- Preflight xét filter thật trong `clsact`/`ingress`. Không đọc được filter thì vẫn từ chối; cake, htb, hfsc, tbf… vẫn bị từ chối.
- Validator báo FAIL khi engine không chạy, còn entry stale/không đọc được, hoặc không có luồng nào hướng GPON.

## 3. Kết quả kiểm thử (mô phỏng)

Tất cả là `MODEL-TESTED`. "Như modem" nghĩa là engine chạy từ lúc boot và gói vào một PPE đã dừng thì mất.

| Kiểm thử | rc3 | test1 | bản này |
|---|---|---|---|
| Như modem, cổng SRAM cần `EN=1`: bật rồi tắt (`hil_ppe_fault.py --boot-en --port timeout`) | trạng thái lỗi của modem, 0/30 gói sau đó | bật được, sau khi tắt 0/30 gói | bật, tải lại firewall, tắt: không mất gói; 60/60 gói qua PPE |
| Như modem, SRAM không bao giờ đọc được (`dead-read`) | - | - | enable thất bại, nêu lý do; mạng, O5, OMCI, PPPoE còn nguyên |
| Engine tắt lúc boot, 5 kiểu cổng SRAM | hỏng khi cổng cần `EN=1` | đạt | đạt |
| Đường tránh PPE (`gw040ns-ppe-diag path`) | - | - | `PASS`; nếu cổng CPU sai thì báo `FAIL` và tự trả lại |
| Driver thật với mô hình thanh ghi, engine chạy và không chạy lúc boot (`test_ppe_gate_source.sh`) | trượt | - | đạt, không lúc nào gói bị gửi vào engine đã dừng |
| Script `gw040ns-accel` (93 kiểm tra), `gw040ns-ppe-diag` (19) | - | - | đạt |
| Reboot, mất điện khi `hw=1`; nâng cấp từ rc3 với `hw=1` | `hw=1` còn nguyên | về 0 | về 0 |
| `gw040ns-ppe-diag port` trên ảnh RAM-boot | - | - | phân biệt đúng các kiểu cổng |
| 18 bài test ảnh của rc3 | đạt | đạt | đạt |
| 27 bài test mã nguồn | đạt | đạt | đạt |

Lưu ý: tiêu chí của `hil_late_wb.py` đã đổi ở test1 (mốc 5 ms từng FAIL với tiêu chí cũ): SRAM giờ được xóa trước lần dừng cuối nên bài này chấm theo
bộ đếm của driver. Bài test của twin nhận một `omcictl status` đã lọc cảnh báo quang, vì phần quang của twin luôn báo động.

Trong lượt chạy chín máy ảo cùng lúc, hai ca (`--boot-en --port works`, `--port timeout`) hụt 1/30 gói khi HW NAT chưa chạy và bị tính FAIL. Chạy lại mỗi ca
hai lần ở tải thấp hơn: cả bốn lần đạt. Nhiều khả năng do máy test quá tải, chưa chứng minh. Log cả hai lượt nằm trong gói.

Ảnh (build từ commit `2c6c86d`; các commit sau chỉ sửa test và tài liệu):

```
88ae43fd959277fb4dd1f1502d2b5267d83ff651bb11a66a045f7b7e5c9925bd  squashfs-sysupgrade.bin
3b2198bdee24ba96f2bac0ed336877fdda7ecdaef9a9bb74fe34be3dd3a77650  initramfs-kernel.bin
```

QEMU không cho biết tốc độ thật, không có Wi-Fi (chưa kiểm được fallback của Wi-Fi), và không chứng minh cổng SRAM hay PPE đã dừng của chip hoạt động ra sao.

## 4. Quy trình thử trên modem

Cần: cáp serial 115200, một PC nối LAN, ảnh `v1.2.0` hoặc `rc3` để quay lại. Chọn lúc không ai cần Internet.
Che MAC, serial và thông tin GPON trước khi gửi log cho người khác.

**Bước 0. Lưu trạng thái hiện tại** (chỉ đọc): `gw040ns-validate`, `gw040ns-accel status`, `dmesg`.

**Bước 1 (nên làm, không bắt buộc). Chạy từ RAM, không GPON, không ghi flash.** Boot ảnh initramfs qua serial, rồi:

```sh
gw040ns-ppe-diag port
gw040ns-ppe-diag sram
gw040ns-ppe-diag busy
```

| Kết quả của `port` | Kết luận |
|---|---|
| `port_en1_table1`: `write=ack read=ack data=ok` | cách bản này dùng cổng là đúng, sang bước 2 |
| `port_en0_table1`: có `timeout` | xác nhận nguyên nhân: cổng cần `EN=1` |
| `port_en1_table0` timeout | cổng cần bảng SRAM bật |
| `port_en1_table1` timeout hoặc `data=bad` | **dừng**: không bật HW NAT, gửi lại kết quả |

`sram` và `busy` phải kết thúc với `fault 0`, `flush_result 0`, `sw_path 1`. Nếu không, dừng ở đây.
`engine_on_at_end` phải bằng `engine_at_boot`.

**Bước 2. Cài bản thử** (việc này ghi slot B và phải do bạn tự quyết định). Sau khi boot, HW NAT vẫn tắt:

- `gw040ns-validate` không có FAIL; Internet, LAN và Wi-Fi bình thường.
- `uci get firewall.@defaults[0].flow_offloading_hw` trả về `0`.

**Bước 3. Kiểm tra đường tránh PPE, HW NAT vẫn tắt.** Lệnh chuyển gói thẳng tới CPU trong 5 giây rồi tự trả lại:

```sh
gw040ns-ppe-diag path 1.1.1.1
```

Phải kết thúc bằng `PASS`. Nếu là `FAIL` hoặc bị từ chối: **không bật HW NAT**, gửi lại toàn bộ kết quả.

**Bước 4. Bật thử**, giữ sẵn cửa sổ serial:

```sh
gw040ns-accel preflight
gw040ns-accel enable 180
```

Trong 3 phút đó tạo upload từ LAN, mở vài trang web, kiểm tra Wi-Fi, rồi chạy:

```sh
gw040ns-accel validate
```

Cần thấy `engine 1`, `running 1`, `quiesced 0`, `fault 0`, `last_stale 0`, `last_unreadable 0`, và khi đang upload thì
`bound_gpon_upstream` lớn hơn 0. Không làm gì thêm thì HW NAT tự tắt khi hết giờ: hãy để nó tự tắt ở lần đầu.

**Bước 5.** Bật lại, kiểm tra như trên, `gw040ns-accel keep`, đo tốc độ và tải CPU so với lúc tắt, rồi:

```sh
gw040ns-accel disable
```

Phải thành công, `sw_path 1`, Internet không gián đoạn.

**Bước 6.** Bật lại rồi reboot. Sau khi lên, `flow_offloading_hw` phải là `0` và công tắc kernel là `N`.

**Dừng ngay** nếu có `fault 1`, oops, GPON rời O5, hoặc mất Internet hơn 30 giây. Chạy `gw040ns-accel disable`;
nếu lệnh báo không xác minh được thì reboot. Gửi lại `gw040ns-accel status`, `dmesg` và thời điểm mất mạng.

## 5. Còn phải xác minh trên phần cứng

- Cổng SRAM trả lời khi `EN=1` và bảng SRAM bật (bước 1).
- Luồng thật được bind và gói đi ra GPON đúng, có tăng tốc.
- Tắt khi đang có tải mà không mất mạng; đọc lại 13 thanh ghi đúng giá trị cũ.
- PPE đã dừng làm mất gói (nguyên nhân mất Internet) và cổng CPU nhận gói (bước 3). Hữu ích là toàn bộ `gw040ns-accel status` và `dmesg` của lần đó:
  `flush_runs 1` nghĩa là hỏng ở lần khởi động đầu, từ `2` trở lên nghĩa là hỏng sau khi engine đã chạy một lần.
- Hành vi write-back của engine đã dừng (H-01) và chế độ hash (H-32).
- Wi-Fi, nhiệt độ và chạy dài.
