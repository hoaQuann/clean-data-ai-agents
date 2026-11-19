---
title: Quy chuẩn Trích xuất KPIs Cốt lõi & Đề xuất KPIs Tạo thêm (DAX / SQL / Chuyển hóa dữ liệu)
domain: global
applies_to: [kpi, eda, reporting, star_schema]
datasets: [all]
tags: [kpi, dax, derived_kpi, unit_economics, time_intelligence, sla, csat, margin]
---

# Quy chuẩn Trích xuất KPIs Cốt lõi & Đề xuất KPIs Tạo thêm

## 1. Quy trình xác định KPIs cho mỗi bộ dữ liệu
1. **Ưu tiên kho tri thức RAG trước**: Tìm các KPI, ngưỡng đánh giá và công thức đã được doanh nghiệp hoặc phòng ban quy định trong `knowledge_base/` (lọc theo `domain` nếu có).
2. **Nếu kho tri thức chưa có KPI đặc thù cho bảng dữ liệu đó**: LLM tự phân tích danh sách cột, kiểu dữ liệu và ý nghĩa nghiệp vụ để xác định **KPIs cốt lõi** (tính trực tiếp số liệu thực từ dữ liệu sạch) và **đề xuất thêm KPIs tạo mới (Derived KPIs)**.

## 2. Cấu trúc phân loại KPIs cần trình bày trong báo cáo
- **KPIs cốt lõi (Core KPIs)**:
  - Quy mô (Volume / Grain): Tổng số bản ghi duy nhất theo khóa chính (`DISTINCTCOUNT`), tổng doanh thu/chi phí (`SUM`).
  - Hiệu suất trung tâm (Central Tendency): Điểm trung bình, thời lượng xử lý trung bình kèm trung vị Q2 (`AVERAGE`, `MEDIAN`).
  - Tỷ lệ trạng thái nhị phân (Rate KPIs): Tỷ lệ vi phạm SLA, tỷ lệ nghỉ việc, tỷ lệ chuyển đổi.
- **KPIs tạo thêm đề xuất (Derived / Engineered KPIs)**:
  - **Tỷ lệ kết hợp (Ratio of Sums / Unit Economics)**: Ví dụ `Gross Margin % = (Revenue - Cost) / Revenue`, `Cost per Hour = SUM(Cost) / SUM(Hours)`, `AOV = SUM(Revenue) / DISTINCTCOUNT(OrderID)`. Luôn dùng hàm `DIVIDE()` trong DAX và `NULLIF(..., 0)` trong SQL để tránh lỗi chia cho 0.
  - **Chuyển hóa chỉ số tích cực / Phân nhóm ngưỡng (Transformation & Bucketing)**:
    - Chuyển cờ tiêu cực (`IsSLABreached`) sang chỉ số tích cực (`SLA Compliance Rate %`).
    - Chuyển thang điểm (`1–5`) sang tỷ lệ hài lòng cao `Top-2-Box (>= 4)` hoặc phân nhóm tốc độ xử lý (`SpeedBand`: Nhanh / Trung bình / Chậm) theo Q2 và P90.
    - Chuyển cột ngày (`Date Hired`, `CreatedDate`) sang thâm niên (`Tenure Years`) hoặc tuổi tồn đọng (`Ticket Age Days`).
  - **Time Intelligence kết hợp bảng `DimDate` bắt buộc**: Tăng trưởng `MoM %` (`DATEADD(DimDate[Date], -1, MONTH)`), lũy kế `YTD` (`TOTALYTD`).
  - **Quản trị chất lượng dữ liệu**: `Attention Review Rate %` dựa trên cột nhãn `Attention_Tag` (qua bảng `DimDataQuality`).

## 3. Quy tắc bắt buộc khi đề xuất công thức KPI
- Chỉ sử dụng các **tên cột thực tế có trong bảng dữ liệu** (hoặc `DimDate[Date]`, `DimDataQuality[Attention_Tag]`), tuyệt đối không bịa cột không tồn tại.
- Nếu cần tạo cột phụ hoặc chuyển hóa dữ liệu (như bucket, flag nhị phân, trích xuất ngày), phải ghi rõ ở cột **"Chuyển hóa dữ liệu cần thiết"**.
