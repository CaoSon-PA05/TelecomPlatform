---
name: fla-sao-ke
description: Phân tích file sao kê tài khoản ngân hàng (Excel) bằng module FLA (Financial Ledger Analyzer) của Sentinel Platform và xuất báo cáo Excel. Dùng khi người dùng đưa file sao kê .xlsx/.xls (Vietcombank, BIDV, Vietinbank, Techcombank, MB, Agribank, Sacombank, VPBank, Eximbank, NAPAS...) và muốn đối soát dòng tiền, tài khoản đối ứng, nạp tiền điện thoại, ví điện tử, chấm điểm rủi ro. Khởi động bằng /fla-sao-ke <đường dẫn file>.
argument-hint: "<file sao kê .xlsx> [file khác ...] [--with-report] [-o thư mục ra]"
---

# FLA Sao Kê — phân tích sao kê ngân hàng → Excel

Chạy **đúng các module có sẵn** của dự án (bank-parser, NLP, tagging, graph, fraud,
risk-calibration, phone-topup, account-export-grouping, `exportFlaXlsx` trong app.js)
trên file sao kê, không viết lại logic nghiệp vụ. Đầu vào Excel, đầu ra Excel.

Phục vụ nghiên cứu/xác minh nghiệp vụ. Dữ liệu chỉ đi qua máy cục bộ
(http 127.0.0.1 + trình duyệt headless), phù hợp nguyên tắc Zero-Server-Leak của dự án.
Chỉ thư viện JS (SheetJS/JSZip/d3) tải từ CDN nên cần có Internet.

## Cách khởi động

`/fla-sao-ke D:\duong\dan\sao_ke.xlsx`

Có thể đưa nhiều file (vd. cặp CHUYEN/NHAN của NAPAS, hoặc nhiều ngân hàng) → gộp trong cùng một lần phân tích.
Nếu người dùng không đưa đường dẫn, hỏi họ đường dẫn file (không tự tìm file trong dự án; thư mục `Mau/File data mau` chỉ chứa mẫu CDR, không phải sao kê).

## Quy trình

1. **Kiểm tra đầu vào**: file tồn tại, đuôi `.xlsx/.xls`. Thư mục ra mặc định: `FLA_KetQua` cạnh file đầu vào (đổi bằng `-o`).
2. **Chạy** (từ gốc dự án, PowerShell hoặc Bash):
   ```
   python .claude/skills/fla-sao-ke/scripts/run_fla.py "<file1>" ["<file2>" ...] [-o "<thư mục ra>"] [--with-report]
   ```
   - Lần đầu thiếu thư viện: `python -m pip install websocket-client`.
   - Cần Microsoft Edge hoặc Chrome (Edge có sẵn trên Windows 11).
   - File lớn (hàng chục nghìn dòng): thêm `--timeout 600`.
   - `--with-report` xuất thêm `FLA_BaoCaoDieuTra_<ngày>.xlsx` (báo cáo điều tra tổng hợp).
   - Script in JSON kết quả ra stdout (tiến trình ra stderr); exit code ≠ 0 nếu lỗi.
3. **Đọc JSON kết quả và kiểm tra trước khi báo cáo**:
   - `input_files[].bankName` / `error` / `txCount`: ngân hàng nhận diện có đúng không? `txCount` hợp lý so với số dòng file gốc? Nếu `Unknown`, `error`, hoặc 0 giao dịch → báo rõ cho người dùng, **không** coi là kết quả hợp lệ. Gợi ý xem `docs/parser_strategy.md` hoặc `bank-parser.js` (`detectBank`) khi cần xử lý định dạng mới.
   - `summary`: số giao dịch, số tài khoản, ngân hàng, phân bố mức rủi ro, top tài khoản rủi ro, thống kê đồ thị.
   - `outputs[].sheets`: danh sách sheet và số dòng của từng file Excel xuất ra.
   - `js_exceptions` > 0 hoặc `pipeline_status` có cảnh báo → nêu trong báo cáo.
4. **Báo lại người dùng** (tiếng Việt, ngắn gọn): đường dẫn file Excel xuất ra (đầy đủ), ngân hàng/tài khoản nhận diện, số giao dịch, các phát hiện nổi bật (xem bên dưới), và mọi cảnh báo/giới hạn.

## Đầu ra

- 1 tài khoản → `Account_<số TK>.xlsx`; nhiều tài khoản → mỗi TK một file (script tự giải nén ZIP `Analysis_Export.zip` vào thư mục ra).
- Workbook dữ liệu legacy gồm 5 sheet: `1. Doi Ung TK` (ma trận TK nguồn × TK đối ứng, tiền vào/ra, lần đầu/cuối), `2. Nap Tien DT`, `3. Vi Dien Tu`, `4. Doi Soat NAPAS`, `5. Truy Tim Tai Khoan`. Dữ liệu thuần NAPAS chỉ có 3 sheet (`1. Doi Ung TK`, `2. Doi Soat NAPAS`, `3. Truy Tim Tai Khoan`). Sheet không có dữ liệu chứa dòng "Ghi Chu" giải thích — đó là hành vi bình thường, không phải lỗi.
- Điểm rủi ro/dòng tiền bất thường tính trong pipeline (hiện hiển thị ở `summary.topRisk`, `riskLevels`, và `--with-report`), không nằm hết trong 5 sheet trên.

## Lưu ý trung thực khi diễn giải

- Điểm rủi ro, tên đối ứng "Suy luận" là **chỉ dẫn hỗ trợ**, không phải kết luận. Độ tin cậy tên đối ứng: Xác nhận / Suy luận / Chưa rõ / Không xác định — giữ nguyên nhãn khi báo cáo.
- NAPAS: mỗi file CHUYEN/NHAN là một truy vấn độc lập; đối soát khớp cặp có thể ra 0 MATCHED trên dữ liệu thật — đó là bản chất dữ liệu (xem `docs/NAPAS_UPGRADE_SPEC.md` §12.8, Phase 24), không phải lỗi.
- Nguyên tắc dự án: khi tài liệu md mâu thuẫn với code thì **code là chuẩn** (`docs/PROJECT_MEMORY_MASTER.md`). Phần FLA chỉ chạy được qua JS legacy; backend Python chưa có FLA.
- Dữ liệu sao kê là thông tin nhạy cảm: không đưa nội dung giao dịch/số tài khoản thật lên dịch vụ bên ngoài, không commit file kết quả vào git.

## Xử lý sự cố

| Triệu chứng | Cách xử lý |
|---|---|
| `Không tìm thấy Microsoft Edge/Chrome` | Cài Edge/Chrome hoặc thêm đường dẫn vào `BROWSERS` trong script |
| `App không tải xong` | Kiểm tra Internet (CDN SheetJS/JSZip/d3) |
| `Không đọc được giao dịch` / `bankName: Unknown` | Định dạng chưa nhận diện: mở file, xác nhận hàng tiêu đề (Ngày, Ghi nợ/Ghi có, Số dư, Nội dung, TK đối ứng...) |
| NAPAS báo nhiều nhóm / thiếu cặp | Đưa cả hai file CHUYEN và NHAN cùng lần chạy |
| Hết thời gian | Tăng `--timeout` |

## Bài học từ thực tế (sao kê chuyển từ PDF, file lớn)

- **Sao kê scan/PDF → Excel**: mỗi giao dịch có thể bị tách thành nhiều dòng (nội dung, mã bút toán, **cả chữ số cuối của số tiền** nằm ở dòng dưới), kèm dòng tiêu đề lặp mỗi trang. Parser dự án bỏ qua dòng phụ → mất dữ liệu hoặc sai số tiền gấp 10 lần. Trước khi chạy cần ghép dòng nối tiếp vào giao dịch gốc (số/mã ghép không dấu cách, văn bản ghép bằng dấu cách), bỏ tiêu đề lặp, rồi **đối chiếu**: số giao dịch và tổng nợ/có trước–sau, số bất thường = 0.
- **File lớn**: tab headless có thể mất kết nối (`WebSocketConnectionClosedException`, `browser_exit_code: null`) khi đồ thị có quá nhiều nút (~3.600 nút/12k giao dịch đã lỗi; ≤~2.000 nút chạy tốt). Chạy từng file một; nếu vẫn lỗi, chia file theo thời gian thành 2 nửa và ghi rõ khoảng ngày của từng nửa.
- Runner đã có sẵn: `--js-flags=--max-old-space-size=8192`, chịu được trang treo lâu, in `browser_exit_code`/`elapsed_s` khi lỗi.
