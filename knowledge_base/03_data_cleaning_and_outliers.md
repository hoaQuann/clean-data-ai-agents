---
title: Quy trình Data Cleaning theo Tư duy Nghiệp vụ & Cơ chế Hỏi Xác nhận Data Analyst
domain: global
applies_to: [cleaning, profiling]
datasets: [all]
tags: [cleaning, null, outliers, iqr, abs, mean, median, mode, attention_tag]
---

# Quy trình Data Cleaning theo Tư duy Nghiệp vụ & Cơ chế Hỏi Xác nhận Data Analyst

## 1. Nguyên tắc vàng: Tự động Khử trùng lặp hoàn toàn → Chẩn đoán nghiệp vụ → Hỏi người dùng trước khi Clean
1. **Bước 0 — Tự động khử trùng lặp hoàn toàn (Auto Pre-Deduplication)**:
   - Trước khi thống kê tổng quan và trước khi gửi đề xuất làm sạch, hệ thống **tự động loại bỏ hoàn toàn**:
     - Các **cột bị trùng lặp 100% giá trị** (giữ lại cột đầu tiên).
     - Các **dòng bị trùng lặp 100%** trên toàn bảng.
   - Mọi bảng thống kê cấu trúc tổng quan (`.info()`, `.describe()`, `.describe('O')`, số dòng/cột, tỷ lệ null) đều được tính trên **bảng đã sau khử trùng lặp**.
2. **Bước 1 — Chẩn đoán & Đề xuất (`profile_dataset` + `propose_cleaning_plan`)**:
   - Trong chế độ tương tác (Chat), AI Agent **KHÔNG tự ý xóa dòng null hay ghi đè ngoại lai ngay**. Luôn phân loại từng vấn đề còn lại theo **bản chất nghiệp vụ vs lỗi nhập liệu**.
3. **Bước 2 — Hỏi xác nhận Data Analyst**:
   - Trình bày bảng cấu trúc tổng quan sau khử trùng lặp + **Bảng Đề Xuất Làm Sạch** kèm lập luận và **hỏi xác nhận Data Analyst** trước khi gọi `clean_dataset(cleaning_plan_json=...)` (trừ khi người dùng yêu cầu rõ chạy tự động ngay).

## 2. Phân biệt Ngoại lai Bản chất (Business-Valid) vs Lỗi nhập liệu (Data-Entry Error)
- **Ngoại lai mang bản chất nghiệp vụ (KHÔNG xóa bừa bãi)**:
  - Ví dụ: Lương (`Salary`) của Giám đốc cao gấp nhiều lần mức trung bình nhân viên; giá trị đơn hàng (`Revenue`, `OrderAmount`, `SupportCost`) của khách hàng Enterprise/VIP; chỉ số KPI đặc biệt.
  - **Cách xử lý chuẩn**: Giữ nguyên giá trị thực để không làm méo tổng tài chính, đồng thời **đánh nhãn / gắn tag `Attention_Tag`** (vd: `CẦN CHÚ Ý: Ngoại lai tài chính/KPI - Salary`) để Data Analyst dễ lọc và quyết định phương hướng xử lý.
- **Lỗi nhập liệu phi logic / ngoài miền vật lý (Cần xử lý hoặc sửa)**:
  - **Tuổi (`Age`, `Tuoi`)**: Miền hợp lệ của con người là `0 → 100` (tối đa ~105). Giá trị `120`, `200` là lỗi nhập liệu rõ ràng → đề xuất thay bằng trung vị **Q2 (`impute_median`)** hoặc xóa dòng nếu tỷ lệ rất nhỏ (`drop_rows`).
  - **Giá trị âm ở các đại lượng không thể âm**: Tuổi âm (`-25`), thời lượng xử lý âm (`-4.5`), số lượng âm (`-3`), giá/lương âm → rất có thể do gõ nhầm dấu trừ (`-`) → đề xuất lấy **trị tuyệt đối `abs_value`** (`abs()`) kèm đánh tag lưu vết để Analyst kiểm chứng.
  - **Điểm số / Tỷ lệ vượt thang chuẩn**: Ví dụ điểm CSAT ngoài `1..5` hoặc tỷ lệ `%` ngoài `0..100` → đánh tag cảnh báo và đề xuất chuẩn hóa/điền khuyết.

## 3. Chiến lược xử lý Giá trị thiếu (Missing / Null values)
- **Tỷ lệ null rất nhỏ (`< 3%`) và dòng hỏng nhiều cột**: Có thể đề xuất **lược bỏ dòng (`drop_rows`)** nếu không ảnh hưởng tổng tài chính/KPI.
- **Biến định lượng (Numeric)**:
  - Dùng **Trung bình `mean()` (`impute_mean`)**: Khi phân phối tương đối đối xứng (`|skew| < 0.5`) và không có ngoại lai nặng.
  - Dùng **Trung vị Q2 `median()` (`impute_median`)**: Khi phân phối bị lệch (`|skew| >= 0.5`) hoặc có ngoại lai (như lương, doanh thu, thời gian xử lý) để không bị kéo lệch bởi giá trị cực lớn.
- **Biến phân loại (Categorical)**:
  - Dùng **Giá trị phổ biến nhất `mode()` (`impute_mode`)**: Khi tỷ lệ thiếu thấp (`<= 5%`) và phân loại có nhóm áp đảo rõ rệt.
  - Dùng **Nhãn `"Unknown"` (`impute_unknown`)**: Khi tỷ lệ thiếu đáng kể hoặc việc để trống mang thông tin nghiệp vụ (vd: khách hàng chưa khai báo).
- **Cột liên quan Tiền tệ / Lương / KPIs**:
  - Bất kể điền khuyết hay giữ nguyên, **luôn đánh nhãn `Attention_Tag`** cho các dòng thiếu hoặc có ngoại lai trên cột tiền/KPI để Data Analyst kiểm soát rủi ro báo cáo tài chính.

## 4. Danh sách mã hành động (`action`) được hỗ trợ trong `cleaning_plan_json`
- `drop_rows`: Lược bỏ các dòng bị null hoặc lỗi trên cột đó.
- `impute_mean`: Điền giá trị thiếu bằng trung bình `mean()`.
- `impute_median`: Điền giá trị thiếu bằng trung vị Q2 `median()`.
- `impute_mode`: Điền giá trị thiếu bằng giá trị phổ biến nhất `mode()`.
- `impute_unknown`: Điền giá trị thiếu bằng `"Unknown"`.
- `abs_value`: Chuyển giá trị âm sang trị tuyệt đối `abs()` (kèm gắn `Attention_Tag`).
- `replace_impossible_median`: Thay giá trị ngoài ngưỡng vật lý (vd: tuổi > 100) bằng Q2 `median()` (kèm gắn `Attention_Tag`).
- `replace_impossible_mean`: Thay giá trị ngoài ngưỡng vật lý bằng `mean()` (kèm gắn `Attention_Tag`).
- `tag_attention`: Giữ nguyên giá trị thật và gắn nhãn cảnh báo vào cột `Attention_Tag` (khuyến nghị mặc định cho ngoại lai tiền tệ/KPI).
- `cap_iqr`: Giới hạn ngoại lai theo ngưỡng `[Q1 - 1.5*IQR, Q3 + 1.5*IQR]` (Winsorization).
- `keep`: Giữ nguyên dữ liệu gốc, không can thiệp.
