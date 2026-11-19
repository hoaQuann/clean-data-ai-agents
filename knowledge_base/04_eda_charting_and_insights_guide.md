---
title: Hướng dẫn Phân nhóm Cột, EDA Trực quan hóa bằng Python & Rút ra Insights
domain: global
applies_to: [eda, charting, reporting]
datasets: [all]
tags: [eda, heatmap, bar_chart, line_chart, boxplot, combo_chart, insights, feature_grouping]
---

# Hướng dẫn Phân nhóm Cột, EDA Trực quan hóa bằng Python & Rút ra Insights

## 1. Phân nhóm cột trước khi EDA (Feature Grouping)
Sau khi chạy `.info()`, `.describe()` và `.describe(include='O')`, phải phân loại toàn bộ các cột vào các nhóm nghiệp vụ rõ ràng để dẫn dắt câu chuyện phân tích. Ví dụ các nhóm chuẩn:
- **Nhóm Định danh & Thời gian (Identification & Time)**: ID, mã đơn/vé, ngày tạo, ngày xử lý.
- **Nhóm Phân khúc / Đối tượng (Customer / Entity Profile)**: Phân khúc khách hàng, nhân khẩu học, phòng ban, khu vực.
- **Nhóm Sản phẩm / Danh mục / Kênh (Product, Category & Channel)**: Loại sản phẩm, danh mục sự cố, kênh tiếp nhận, quy trình.
- **Nhóm Biến định lượng & Chỉ số hiệu suất (Numerical Measures & KPIs)**: Doanh thu, chi phí, thời gian xử lý, điểm số, số lượng.
- **Nhóm Đánh giá / Rủi ro / Trạng thái (Risk, Rating & Status)**: Mức độ ưu tiên, trạng thái hoàn thành, cờ vi phạm SLA.

Với mỗi cột trong nhóm, ghi ngắn gọn ý nghĩa nghiệp vụ và giả thuyết tác động đến biến mục tiêu (ví dụ: *"Kênh tiếp nhận có thể ảnh hưởng mạnh đến thời gian phản hồi"*).

## 2. Bộ 5 biểu đồ EDA bắt buộc (vẽ bằng Python Matplotlib / Seaborn)
1. **Biểu đồ nhiệt tương quan (`01_correlation_heatmap.png` - Correlation Heatmap)**:
   - Mục đích: Xác định mối tương quan tuyến tính (Pearson) giữa các biến định lượng; phát hiện đa cộng tuyến hoặc cặp chỉ số tác động mạnh lẫn nhau ($|r| \ge 0.5$).
2. **Biểu đồ cột (`02_bar_distribution.png` - Bar Chart)**:
   - Mục đích: So sánh phân bổ một chỉ số quan trọng (Tổng hoặc Trung bình) qua các nhóm giá trị của một feature phân loại (Categorical). Sắp xếp giảm dần và gắn nhãn giá trị (data labels) trên đỉnh cột.
3. **Biểu đồ đường (`03_line_trend.png` - Line Chart)**:
   - Mục đích: Quan sát xu hướng tăng/giảm, tính mùa vụ, và mức độ biến động (volatility) của chỉ số chính theo trục thời gian (`YearMonth` hoặc `Date`).
4. **Biểu đồ hộp (`04_boxplot_outliers.png` - Boxplot)**:
   - Mục đích: Kiểm tra độ phân tán, độ lệch (skewness), khoảng tứ phân vị và nhận diện trực quan các điểm ngoại lai (outliers) của các biến định lượng trọng yếu.
5. **Biểu đồ kết hợp Cột + Đường (`05_combo_bar_line.png` - Combo Bar & Line Chart, 2 trục tung)**:
   - Mục đích: So sánh đồng thời tương quan của **2 chỉ số khác đơn vị** trên cùng **1 feature** (ví dụ: Cột = Số lượng Ticket / Doanh thu, Đường = Thời gian xử lý trung bình / Điểm hài lòng CSAT theo từng Kênh hoặc Tháng).

## 3. Quy tắc viết Insights gắn với biểu đồ
- Mọi insight trong báo cáo phải có **số liệu cụ thể** trích xuất từ `.describe()`, `.info()` hoặc truy vấn SQL/Python (tuyệt đối không bịa số liệu).
- Mỗi nhóm insight phải **đính kèm trực tiếp biểu đồ EDA tương ứng** làm bằng chứng trực quan ngay bên dưới hoặc ngay cạnh phân tích.
- Cấu trúc mỗi insight: **Quan sát (What)** -> **Bằng chứng số liệu & Biểu đồ (Evidence)** -> **Khuyến nghị hành động / Lưu ý mô hình (So What)**.
