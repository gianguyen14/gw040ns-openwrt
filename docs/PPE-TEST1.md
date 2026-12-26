# v1.3.0-ppe-test1: sửa HW NAT (PPE) sau lần thử trên modem thật

Đây là bản **thử nghiệm**, không phải release và không thay thế bản ổn định. HW NAT, WED
và NPU vẫn tắt mặc định. **Chưa chạy trên phần cứng thật: hardware validation pending.**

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

| Giả thuyết | Khớp với modem? |
|---|---|
| Lệnh **đọc** cần `EN=1`, lệnh ghi thì không | Khớp **mọi** số liệu: ảnh rc3 trong QEMU cho đúng từng giá trị (`MODEL-TESTED`). Khả năng cao nhất cho chip thật (`INFERRED`) |
| Cổng cần bảng SRAM bật, và bảng này bật sẵn sau reset | Chỉ khớp một phần: rc3 chạy được đến lần xóa kế tiếp rồi mới hỏng, và nếu lúc đó có luồng thì `flushed_entries` lớn hơn 0 |
| Mọi truy cập đều cần `EN=1`, hoặc bảng SRAM tắt sau reset | **Loại**: khi đó rc3 khóa PPE ngay lúc boot và từ chối `enable` |

Bản sửa không phụ thuộc giả thuyết nào đúng trong hai dòng đầu. `gw040ns-ppe-diag port`
đo trực tiếp trên modem.

### Các lỗi khác

| Triệu chứng | Nguyên nhân |
|---|---|
| Báo enable thành công khi `engine=0` | Ghi `1` không khởi tạo gì trước khi có luồng đầu tiên nên không thể báo lỗi; script chỉ nhìn kết quả lệnh ghi |
| Firewall `hw=1` còn sau reboot | Script boot **chưa từng chạy**: `USE_PROCD=0` vẫn bị `rc.common` coi là bật procd, và procd thay thế hàm `start()`. Đã tái hiện bằng ảnh rc3 |
| Disable thất bại | Hệ quả của cùng lỗi cổng SRAM |
| Preflight nhận nhầm SQM | Coi mọi `clsact` là QoS, kể cả `clsact` rỗng của bridger |

**Chưa biết vì sao mất Internet.** Trong mô hình, khi PPE lỗi như trên, đường CPU vẫn chuyển
tiếp. Vì vậy bản này không giả định đã sửa đúng chỗ đó: `enable` là một lần thử có hạn
giờ, tự quay về phần mềm nếu không được xác nhận.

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
- Khi engine dừng, 13 thanh ghi PPE trở về giá trị trước khởi tạo và được đọc lại (`sw_path`).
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

Tất cả là `MODEL-TESTED`. Cột "rc3" là đối chứng âm: ảnh hoặc driver rc3 không sửa gì.

| Kiểm thử | rc3 | bản này |
|---|---|---|
| Driver thật với mô hình thanh ghi (`test_ppe_gate_source.sh`), cổng SRAM kiểu lỗi trên modem | hỏng: 512 "stale", disable lỗi | đạt, kể cả 600 chuỗi ngẫu nhiên |
| Script `gw040ns-accel` (89 kiểm tra) | trượt 25, gồm trạng thái đọc trên modem | đạt 89 |
| Ảnh đầy đủ, PPPoE qua GPON, đọc SRAM cần `EN=1` (`hil_ppe_fault.py --port timeout-read`) | đúng từng số liệu của modem; enable báo thành công | bật được, 60/60 gói qua PPE; bật, tắt, hết giờ thử: không mất gói |
| Như trên, cổng chỉ cần bảng SRAM (`timeout-table-late`) | hỏng ở lần xóa kế tiếp | đạt |
| Như trên, cổng không bao giờ đọc được (`dead-read`) | - | enable thất bại, nêu lý do; 650/650 yêu cầu trong lúc thử vẫn được trả lời; O5, OMCI, PPPoE, LAN còn nguyên |
| PPE đã khóa từ lúc boot (`timeout`) | từ chối enable | từ chối enable, mạng bình thường |
| `clsact` rỗng / có filter thật | từ chối cả hai | cho qua / từ chối |
| Reboot và mất điện khi `hw=1` (`hil_ppe_reboot.py`) | `hw=1` còn nguyên | luôn về 0 |
| Nâng cấp từ rc3 với `hw=1` trên flash (`hil_sysupgrade.py --hwnat`) | - | về 0 ngay lần boot đầu, giữ cấu hình |
| `gw040ns-ppe-diag port` trên ảnh RAM-boot (`hil_ppe_diag.py`) | - | phân biệt đúng các kiểu cổng |
| 18 bài test ảnh của rc3 (GPON, OMCI, PLOAM, overlay, WED, nâng cấp, hạ cấp về rc3…) | đạt | đạt 18, `late_wb` sau khi đổi tiêu chí (xem dưới) |
| 27 bài test mã nguồn | đạt | đạt 27 |

Hai lưu ý. **`hil_late_wb.py` ban đầu FAIL ở mốc trễ 5 ms trên chính ảnh này và chỉ đạt sau khi tiêu chí chấm được đổi**; ảnh không đổi.
Bài cũ suy ra "ghi trước hay sau khi xóa" từ thứ tự ghi thanh ghi, và đòi khóa PPE nếu ghi sau. SRAM giờ được xóa
trước lần dừng cuối nên thứ tự đó không còn nói lên điều này. Tiêu chí mới dùng bộ đếm của driver: ở 5 ms lần ghi trễ phải bị phát hiện
trong thời gian chờ và bị xóa lại (`late_writeback=1`, không còn entry nào BIND), bật lại được; ở 2500 và 4000 ms vẫn phải khóa PPE như cũ.
Bài test của twin nhận một `omcictl status` đã lọc cảnh báo quang,
vì phần quang của twin luôn báo động; preflight trong ảnh không đổi.

So với ảnh rc3 đã phát hành: cùng danh sách gói, mọi module kernel (kể cả Wi-Fi và GPON) giống từng byte; khác ở
kernel (driver Ethernet/PPE), các file `gw040ns-*`, trang LuCI, và vài thư viện do đường dẫn build khác.

Ảnh (build từ commit `518b490`; các commit sau chỉ sửa test và tài liệu):

```
e109c6367fb6c6ef71cb3a06432da858c6d3693c8af9baa912f8c3cf4963da60  squashfs-sysupgrade.bin
068af48899adca0f0bd4c57a5c6441a59da57befe9602f865a56eba1b8a2f1fa  initramfs-kernel.bin
```

QEMU không cho biết tốc độ thật, không có Wi-Fi (chưa kiểm được fallback của Wi-Fi), và không chứng minh cổng SRAM của chip hoạt động ra sao.

## 4. Quy trình thử trên modem

Cần: cáp serial 115200, một PC nối LAN, ảnh `v1.2.0` hoặc `rc3` để quay lại. Chọn lúc không ai cần Internet.
Che MAC, serial và thông tin GPON trước khi gửi log cho người khác.

**Bước 0. Lưu trạng thái hiện tại** (chỉ đọc): `gw040ns-validate`, `gw040ns-accel status`, `dmesg`.

**Bước 1. Chạy từ RAM, không GPON, không ghi flash.** Boot ảnh initramfs qua serial, rồi:

```sh
gw040ns-ppe-diag port
gw040ns-ppe-diag sram
gw040ns-ppe-diag busy
```

| Kết quả của `port` | Kết luận |
|---|---|
| `port_en1_table1`: `write=ack read=ack data=ok` | cách bản này dùng cổng là đúng, sang bước 2 |
| `port_en0_table1`: `write=ack read=timeout` | xác nhận nguyên nhân: đọc cần `EN=1` |
| `port_en1_table0` timeout | cổng cần bảng SRAM bật |
| `port_en1_table1` timeout hoặc `data=bad` | **dừng**: không bật HW NAT, gửi lại kết quả |

`sram` và `busy` phải kết thúc với `fault 0`, `flush_result 0`, `engine_on_at_end 0`. Nếu không, dừng ở đây.

**Bước 2. Cài bản thử** (việc này ghi slot B và phải do bạn tự quyết định). Sau khi boot, HW NAT vẫn tắt:

- `gw040ns-validate` không có FAIL; Internet, LAN và Wi-Fi bình thường.
- `uci get firewall.@defaults[0].flow_offloading_hw` trả về `0`.

**Bước 3. Bật thử**, giữ sẵn cửa sổ serial:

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

**Bước 4.** Bật lại, kiểm tra như trên, `gw040ns-accel keep`, đo tốc độ và tải CPU so với lúc tắt, rồi:

```sh
gw040ns-accel disable
```

Phải thành công, `sw_path 1`, Internet không gián đoạn.

**Bước 5.** Bật lại rồi reboot. Sau khi lên, `flow_offloading_hw` phải là `0` và công tắc kernel là `N`.

**Dừng ngay** nếu có `fault 1`, oops, GPON rời O5, hoặc mất Internet hơn 30 giây. Chạy `gw040ns-accel disable`;
nếu lệnh báo không xác minh được thì reboot. Gửi lại `gw040ns-accel status`, `dmesg` và thời điểm mất mạng.

## 5. Còn phải xác minh trên phần cứng

- Cổng SRAM trả lời khi `EN=1` và bảng SRAM bật (bước 1).
- Luồng thật được bind và gói đi ra GPON đúng, có tăng tốc.
- Tắt khi đang có tải mà không mất mạng; đọc lại 13 thanh ghi đúng giá trị cũ.
- Nguyên nhân mất Internet ở lần thử rc3. Hữu ích nhất là toàn bộ `gw040ns-accel status` và `dmesg` của lần đó:
  `flush_runs 1` nghĩa là hỏng ở lần khởi động đầu, từ `2` trở lên nghĩa là hỏng sau khi engine đã chạy một lần.
- Hành vi write-back của engine đã dừng (H-01) và chế độ hash (H-32).
- Wi-Fi, nhiệt độ và chạy dài.
