---
name: cdr-thue-bao
description: Phân tích file CDR thuê bao di động (Viettel/Vinaphone/Mobifone, .xlsx của công văn) bằng đúng engine của Sentinel Platform (cell-lac-parser.js) và xuất workbook export_all như nút "Xuất tất cả" trên giao diện. Dùng khi người dùng đưa file hoặc thư mục kết quả điều tra thuê bao và muốn phân tích liên lạc, IMEI, vị trí BTS. Khởi động bằng /cdr-thue-bao <file hoặc thư mục>.
argument-hint: "<file .xlsx | thư mục> [...] [-o thư mục ra]"
---

# CDR Thuê bao — phân tích bằng engine của ứng dụng → Excel

Chạy **đúng** `CellLacParser.parseFile` → `buildDerived` → `exportToExcel` (cùng code với giao diện),
không viết lại logic. Không đọc code dự án, không tự tính thống kê riêng.

## Cách chạy
Nếu người dùng chưa đưa đường dẫn thì hỏi; không tự tìm file.

```
node .claude/skills/cdr-thue-bao/scripts/run_cdr.js "<file|thư mục>" [-o "<thư mục ra>"]
```
Chạy từ gốc dự án. Thư mục đầu vào → xử lý mọi `.xlsx` trong đó. Mặc định ra `CDR_KetQua` cạnh đầu vào.
Nếu máy không có `node`: dùng Electron của VS Code —
`ELECTRON_RUN_AS_NODE=1 "C:/Users/ASUS/AppData/Local/Programs/Microsoft VS Code/Code.exe" <script> <args>`.

## Báo cáo cho người dùng
Chỉ chép lại bảng tóm tắt script in ra (file, nhà mạng, bản ghi, số liên hệ, đến/đi, số trạm) và đường dẫn thư mục ra.
Không phân tích thêm nếu người dùng không yêu cầu. File không có dữ liệu thì báo là bỏ qua.

## Quy tắc nghiệp vụ (đã thiết lập, KHÔNG tự coi là lỗi)
- Số liên hệ < 5 ký tự (đầu số dịch vụ 191, 5998, 9029…) bị loại khỏi bảng tần suất → tổng tần suất có thể nhỏ hơn số bản ghi.
- Nếu thấy số liệu bất thường: báo người dùng, hỏi trước khi sửa code.
