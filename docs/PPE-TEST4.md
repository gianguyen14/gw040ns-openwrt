# v1.3.0-ppe-test4: sửa HW NAT (PPE) sau lần thử trên modem thật

**Bản này thay test3.** Khác test3 đúng một chỗ: preflight nhận ra filter của bridger trên cổng Wi-Fi, nên bật được HW NAT mà không phải
dừng bridger. Driver giữ nguyên. **Không bật HW NAT trên test1 và test2**: test1 dừng engine khi gói vẫn được gửi vào nó, test2 có thể
bỏ sót một phần gói khi cấu hình cổng vào không đồng nhất, và có một cuộc đua với phần xPON (mục 2).

Đây là bản **thử nghiệm**, không phải release và không thay thế bản ổn định. HW NAT, WED và NPU vẫn tắt mặc định.

## Đã chạy trên modem (test3, 2026-12-27, chỉ có máy dùng Wi-Fi)

| Bước | Kết quả (`VERIFIED-HW`) |
|---|---|
| `gw040ns-validate` | 13 PASS, 0 FAIL |
| `gw040ns-ppe-diag path` | PASS hai lần: cổng CPU nhận gói, hai thanh ghi về đúng giá trị cũ |
| `preflight` khi bridger chạy | từ chối vì filter trên `phy0-ap0`; dừng bridger thì đạt. Lỗi này sửa ở test4 |
| `enable 180` | engine chạy, `fault 0`, hai lần `validate` 0 FAIL, vẫn có Internet |
| Hết giờ thử | tự tắt: `running 0`, `bound 0`, `last_stale 0`, `fault 0`, `sw_path 1`, `engine` như lúc boot, không có ghi muộn |

Mới là một lần chạy và **không có luồng nào trong phần cứng**: driver chỉ nhận luồng từ cổng LAN có dây, luồng Wi-Fi bị từ chối
(`ingress_reject` tăng tới 10480). Tăng tốc, tắt khi đang có luồng, và reboot khi HW NAT đang bật: **hardware validation pending.**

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
- **Mới ở test3, bốn lớp gói.** `GDM_FWD_CFG` có cổng riêng cho unicast, broadcast, multicast và loại khác. Test2 chỉ
  chuyển khi cả bốn cùng trỏ vào PPE (`0x4444`). Giờ mỗi lớp trỏ vào PPE đều được chuyển; lớp đang đóng (`0xf`), lớp đã ở cổng khác và
  16 bit điều khiển phía trên giữ nguyên. Khi trả lại, thanh ghi về đúng từng bit.
- **Mới ở test3, đọc lại.** Mỗi lần ghi đường gói và `EN` đều được đọc lại, sai thì không làm bước sau:
  không chuyển được đường gói thì không dừng engine đang chạy sẵn; `EN` không bật lại được thì gói ở lại cổng CPU. Cả hai khóa HW NAT với
  `fault_reason ingress`.
- **Mới ở test3, cuộc đua với xPON.** `airoha_eth_xpon_retire_all()` đóng GDM2 tối đa 300 ms rồi ghi lại giá trị cũ. Nếu PPE bị dừng đúng lúc
  đó, GDM2 lại trỏ vào PPE đã dừng (`VERIFIED-SRC`). Giờ mọi thay đổi đi qua một hàm, dưới một khóa.
- Tắt HW NAT là trả phần cứng về đúng như lúc boot: engine chạy, bảng, 13 thanh ghi và đường gói, rồi đọc lại để xác minh.
- Khi PPE lỗi: engine dừng, gói đi thẳng tới CPU cho đến khi reboot.

Thứ tự ghi thanh ghi, kiểm tra từ vết ghi của mô hình:

| Việc | Thứ tự |
|---|---|
| Dừng | đường gói sang CPU, đọc lại, chờ 20 µs, `EN=0`, đọc lại, chờ `BUSY` |
| Xóa bảng | đổi bảng DRAM, mở cổng SRAM với bảng rỗng riêng, xóa, đọc lại, đóng cổng, chờ 20 ms, quét lại mọi bảng |
| Chạy lại | thanh ghi, `TB_BASE`, `EN=1`, đọc lại, đường gói về PPE, đọc lại |
| Tắt HW NAT | 13 thanh ghi cũ, `TB_BASE` cũ, `EN` như lúc boot, đọc lại, đường gói cũ, so sánh tất cả |

Tiếp:

- Lỗi thì khóa PPE đến khi reboot, tắt công tắc, ghi rõ lý do (`fault_reason`).
- Thêm các giá trị module gốc có đặt mà rc3 thiếu: giới hạn bind, danh sách giao thức IP, vài bit `PPE_GLO_CFG`.
- Đọc trạng thái không còn in 512 dòng lỗi ra console.

`gw040ns-accel`:

- `enable [GIÂY]`: chạy thử 180 giây, rồi tự tắt nếu không có `gw040ns-accel keep`.
- `hw=1` chỉ nằm trong `/tmp`, không ghi xuống flash. Script boot giờ chạy thật.
- Một tiến trình nền đưa firewall về phần mềm khi kernel dừng PPE.
- Preflight xét filter thật trong `clsact`/`ingress`. Không đọc được filter thì vẫn từ chối; cake, htb, hfsc, tbf… vẫn bị từ chối.
- Test4: chấp nhận đúng một filter, `bridger_input` của bridger (bpf, độ ưu tiên 47872), khi nó nằm một mình ở ingress của một cổng bridge hoặc
  egress của một bridge. Nó chỉ đi tắt trong bridge, không giới hạn băng thông. Filter khác, kể cả nằm cạnh nó, và `bridger_output`
  (chương trình có bỏ gói) vẫn bị từ chối.
- Validator báo FAIL khi engine không chạy, còn entry stale/không đọc được, hoặc không có luồng nào hướng GPON.

## 3. Kết quả kiểm thử (mô phỏng)

### Test4

Kernel và device tree giống test3 từng byte (`39ff71d6…`); trong rootfs chỉ khác `gw040ns-accel` và danh mục gói. Vì vậy kết quả tầng driver của test3
bên dưới vẫn áp dụng, còn các bài tầng ảnh được chạy lại trên test4.

Lỗi trên modem được dựng lại bằng ảnh test3 thật: một cổng LAN đổi tên thành `phy0-ap0` nằm trong `br-lan`, bridger thật tự gắn filter, và preflight
từ chối với đúng thông báo đã thấy trên modem.

| Kiểm thử trên QEMU 0001 đến 0013 nguyên bản, engine chạy từ lúc boot | test3 | test4 |
|---|---|---|
| Preflight khi bridger có filter trên `phy0-ap0` | từ chối, như trên modem | đạt |
| Thêm một filter khác cạnh filter của bridger | - | từ chối |
| Bật, tải, reload firewall, tắt, hết giờ thử, với filter của bridger: `works`, `timeout`, `timeout-read` hỗn hợp | - | PASS (`timeout-read` ở lượt chạy lại), 0 gói mất |
| Reboot, mất điện khi `hw=1`; nâng cấp từ rc3 có `hw=1`; quay lại rc3 | PASS | PASS |
| 27 bài mã nguồn; riêng preflight 106 ca, trong đó 13 ca mới cho bridger | - | đạt; script test3 trượt đúng hai ca mới "phải chấp nhận" |
| 18 bài test ảnh | đạt | 17 đạt, `late_wb` FAIL |

- `timeout-read` lượt đầu hụt 2/30 gói khi HW NAT **chưa bật**, lúc nhiều máy ảo cùng chạy. Chạy lại một mình: PASS.
- **`late_wb` lúc đạt lúc không.** Chế độ mặc định chạy 4 lần: 2 lần PASS, 2 lần FAIL (một lần ở 5 ms, một lần ở 15 ms). Khi FAIL, driver thấy entry lạ lúc
  kiểm tra bảng vừa xóa và khóa HW NAT đến khi reboot (`fault stale`); không entry nào còn BIND. Máy test đang tải nặng cả hai lần, nhưng chưa chứng
  minh được đó là nguyên nhân. Với `--in-use --settle`, 5 ms: PASS 4/4. Kernel giống test3 nên đây không phải lỗi mới của test4. Nếu chip có ghi muộn đúng lúc đó, HW NAT có thể
  tự khóa; tiêu chí của bài test được giữ nguyên.

### Test3

Tất cả là `MODEL-TESTED`. "Như modem" nghĩa là engine chạy từ lúc boot và gói vào một PPE đã dừng thì mất. Phép đo lấy từ
bên ngoài guest: thanh ghi và bộ nhớ qua qtest, số gói mất qua bộ đếm của QEMU, thứ tự ghi qua vết thanh ghi. Không dựa vào bộ đếm của driver.

Trên QEMU với patch 0001 đến 0013 **nguyên bản**, không thêm gì:

| Kiểm thử | Kết quả test3 |
|---|---|
| Như modem, cổng SRAM bình thường | PASS, 0 gói mất ở PPE đã dừng |
| Như modem, cổng SRAM cần `EN=1` (`timeout`) | PASS |
| Như modem, lệnh đọc cần `EN=1`, cấu hình GDM hỗn hợp | PASS |
| Như modem, bảng SRAM tắt và cổng không trả lời từ lúc boot | PASS: khóa HW NAT, mạng bình thường |
| Reboot, mất điện khi `hw=1` | PASS, về 0 |
| Nâng cấp từ rc3 có `hw=1` trên flash; quay lại rc3 | PASS, giữ 6/6 cấu hình |
| 18 bài test ảnh của rc3 | đạt; `late_wb` FAIL ở lượt đầu vì tiêu chí, chạy lại PASS (xem dưới) |

0013 xóa `EN` khi driver reset lõi FE, nên `ppe-boot-en` của nó hết tác dụng khi driver đã khởi động. Log trên modem ghi `engine_at_boot 1` ở đúng chỗ đó.
Với 0013 nguyên bản, bài test đặt lại `EN` từ bên ngoài ngay sau lệnh reset. Patch 0014 của twin đã sửa
điểm này. Trên QEMU 0001 đến 0014 nguyên bản, không can thiệp `EN`: `timeout`, `works` hỗn hợp và `timeout-read` hỗn hợp đều PASS, 0 gói mất; test2 với
cấu hình hỗn hợp vẫn FAIL (5 gói mất, có lớp gói còn trỏ vào PPE đã dừng). 0013 và 0014 coi cổng đóng là `7`; driver dùng `0xf` (`FE_PSE_PORT_DROP`), `7` là CDM4.

Trên 0013 cộng `tests/twin/qemu-ppe-learn.patch` (thêm các kiểu lỗi, giữ `EN` qua reset, cổng đóng là `0xf`). "Hỗn hợp" là `GDM1=07f04000`, `GDM2=17f1455f`:

| Kiểm thử | test2 (đối chứng) | test3 |
|---|---|---|
| Hỗn hợp, SRAM không đọc được | **mất mạng hẳn**: 0/30 gói, PPPoE rớt, 67 gói mất ở PPE đã dừng | PASS: enable bị từ chối, 750/750 gói; `GDM1=07f00000`, `GDM2=17f1555f`: lớp đóng `f` và bit điều khiển giữ nguyên |
| Hỗn hợp, SRAM bình thường | gói bị gửi vào PPE đã dừng, mất 5 gói | PASS, mất 0 gói, thanh ghi về đúng `07f04000`/`17f1455f` |
| `4444`, SRAM không đọc được | - | PASS |
| `4444`, cổng SRAM hỏng sau khi bảng bị tắt | - | PASS |
| `path` với cổng CPU sai | báo FAIL, mất mạng 5,1 s | báo FAIL, mất mạng 3,0 đến 3,5 s, phiên PPPoE còn |
| `path` rồi giết script giữa chừng | kernel trả lại | kernel trả lại |
| `gw040ns-ppe-diag port`, năm kiểu cổng, hai trạng thái boot | - | PASS |

Mã driver thật với mô hình thanh ghi (`test_ppe_gate_source.sh`): 77/77 ca ở cả hai trạng thái boot, gồm 144 tổ hợp lớp gói, thanh ghi không nhận giá trị,
`EN` không bật lại, GDM2 đóng mở quanh lúc dừng, và chuỗi ngẫu nhiên. Driver test2 trượt đúng bốn ca mới. 27/27 bài test mã nguồn đạt.

### `late_wb` 5 ms

Tiêu chí cũ chỉ đọc bộ đếm của driver. Tiêu chí mới đọc chính entry trong RAM của guest: sau lần ghi muộn, entry phải bị xóa, mọi bảng không còn entry BIND,
engine không chạy lại trên bảng vừa dừng, driver phải ghi nhận, và bật lại phải được. Lần ghi rơi vào hai chỗ: bảng tạm của cổng SRAM (do QEMU ghi) và
bảng đang chuyển gói (do bài test ghi từ bên ngoài). Với `--in-use --settle`, 5 ms tính từ lúc khoảng chờ 20 ms của driver bắt đầu.

Để chứng minh tiêu chí bắt được lỗi, một kernel chỉ dùng cho test có năm lỗi bật được. Kernel này không nằm trong ảnh.

| Kernel | 5 ms trong khoảng chờ, 4 lần | 5 và 15 ms sau khi dừng |
|---|---|---|
| **Test3** | PASS 4/4 | PASS |
| Kernel test, không bật lỗi | PASS 4/4 | PASS |
| Không quét bảng đã nghỉ | FAIL 4/4 | FAIL ở 15 ms |
| Bỏ thời gian chờ | FAIL 2/4 | có lượt FAIL, có lượt PASS |
| Không đổi bảng | FAIL 4/4 | FAIL |
| Không đổi bảng, không chờ | FAIL 4/4: entry BIND nằm lại trong bảng đang dùng | FAIL |
| Thấy lần ghi nhưng không xóa | FAIL 4/4 | FAIL |

Một lần chạy không đủ để bắt lỗi "bỏ thời gian chờ": trong QEMU, riêng việc quét bảng đã có lúc lâu hơn 5 ms. Vì vậy bài này phải lặp lại nhiều lần.
Nếu lần ghi đến trước khi driver đổi bảng, nó bị xóa cùng bảng cũ và không được đếm; bài test nhận biết riêng trường hợp này.

Với lần ghi vào bảng của lần dừng đầu, rc3 bị đánh trượt ở 5 và 15 ms vì không ghi nhận. Ghi muộn 2,5 và 4 giây: HW NAT bị khóa đến khi reboot, mạng đi đường phần mềm.

Giới hạn: khi QEMU ghi muộn một entry BIND sau **mọi** lần dừng, kể cả vào bảng tạm vốn luôn rỗng, driver có lúc khóa HW NAT với lý do `stale`. Đó là hướng an toàn;
chip có làm vậy hay không là `UNVERIFIED`.

### Các lượt FAIL và chạy lại

- Hai ca (`timeout`, `timeout-read`) hụt 3 đến 6 trên 30 gói khi HW NAT chưa bật, trong lúc máy test đang build kernel. Chạy lại ở tải thấp: PASS, 30/30.
- `timeout-read` với engine tắt lúc boot hụt 1/30 gói khi HW NAT chưa bật, lúc nhiều máy ảo cùng chạy. Chạy lại hai lần: PASS. Bốn kiểu cổng còn lại PASS ngay.
- Một ca (`timeout-table`) và các bài nâng cấp FAIL do bài test: kỳ vọng sai, và không đọc được định dạng ghi flash mới của QEMU. Đã sửa bài test.
- `late_wb` 2,5 giây FAIL vì tiêu chí đòi entry còn nguyên, trong khi driver đã phát hiện, khóa HW NAT và xóa nó. Tiêu chí giờ nhận cả hai trường hợp, vẫn bắt buộc phải khóa.

Log của mọi lượt nằm trong gói. Bài test của twin nhận một `omcictl status` đã lọc cảnh báo quang, vì phần quang của twin luôn báo động.

Ảnh test4 (build từ commit `491f63b`; các commit sau chỉ sửa tài liệu):

```
f843fe6ae74c5a16f8059c43a7419d24027337f294081ea5b0a3ad6405f6f166  squashfs-sysupgrade.bin
274a7c45b5b92c69edd22dc4202de9be85945c3a5b299ce50f7aed0c89af6122  initramfs-kernel.bin
```

QEMU không cho biết tốc độ thật, không có Wi-Fi (chưa kiểm được fallback của Wi-Fi), và không chứng minh cổng SRAM hay PPE đã dừng của chip hoạt động ra sao.
Việc các lớp gói trên modem có bao giờ khác nhau hay không cũng chưa biết: log duy nhất cho thấy `4444` ở cả hai cổng.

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
| `port_en0_table1`: có `timeout` | phù hợp với giả thuyết cổng cần `EN=1` |
| `port_en1_table0` timeout | cổng cần bảng SRAM bật |
| `port_en1_table1` timeout hoặc `data=bad` | **dừng**: không bật HW NAT, gửi lại kết quả |

`sram` và `busy` phải kết thúc với `fault 0`, `flush_result 0`, `sw_path 1`. Nếu không, dừng ở đây.
`engine_on_at_end` phải bằng `engine_at_boot`.

**Bước 2. Cài bản thử** (việc này ghi slot B và phải do bạn tự quyết định). Sau khi boot, HW NAT vẫn tắt:

- `gw040ns-validate` không có FAIL; Internet, LAN và Wi-Fi bình thường.
- `uci get firewall.@defaults[0].flow_offloading_hw` trả về `0`.

**Bước 3. Kiểm tra đường tránh PPE, HW NAT vẫn tắt.** Lệnh chuyển gói thẳng tới CPU trong 3 giây rồi tự trả lại:

```sh
gw040ns-ppe-diag path 1.1.1.1
```

Lệnh này **có ghi thanh ghi**: 16 bit thấp của `GDM1_FWD_CFG` và `GDM2_FWD_CFG`, không gì khác. Không ghi flash, không động tới engine.

- Nếu cổng CPU nhận gói: không gián đoạn. Nếu không: mất mạng khoảng 3 giây, cả SSH từ LAN. Test2 để 5 giây, đúng bằng ngưỡng pppd bỏ phiên
  (5 lần echo, mỗi lần 1 giây), nên phiên PPPoE có thể rớt.
- Mất SSH không ảnh hưởng: kernel tự trả lại hai thanh ghi khi hết giờ, kể cả khi script đã bị giết. Nối lại rồi xem
  `logread | grep gw040ns-ppe-diag`.
- Nếu quá 30 giây mà chưa vào lại được: reboot. Không có gì được lưu lại.

Phải kết thúc bằng `PASS`. Nếu là `FAIL` hoặc bị từ chối: **không bật HW NAT**, gửi lại toàn bộ kết quả.

**Bước 4. Bật thử**, giữ sẵn cửa sổ serial:

```sh
gw040ns-accel preflight
gw040ns-accel enable 180
```

Trong 3 phút đó tạo upload từ một máy **cắm dây LAN** (luồng Wi-Fi không vào phần cứng), mở vài trang web, kiểm tra Wi-Fi, rồi chạy:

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

- Luồng thật được bind và gói đi ra GPON đúng, có tăng tốc.
- Tắt khi đang có tải mà không mất mạng; đọc lại 13 thanh ghi đúng giá trị cũ.
- PPE đã dừng làm mất gói (nguyên nhân mất Internet). Nếu HW NAT lại hỏng, hữu ích là toàn bộ `gw040ns-accel status` và `dmesg` của lần đó:
  `flush_runs 1` nghĩa là hỏng ở lần khởi động đầu, từ `2` trở lên nghĩa là hỏng sau khi engine đã chạy một lần.
- Hành vi write-back của engine đã dừng (H-01) và chế độ hash (H-32).
- Wi-Fi, nhiệt độ và chạy dài.
