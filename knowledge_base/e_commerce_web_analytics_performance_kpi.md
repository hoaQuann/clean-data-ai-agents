---
title: Chuẩn hóa Dữ liệu E-Commerce, Web Analytics & Quản trị Hiệu suất
domain: sales
applies_to: [cleaning, data_dictionary, star_schema, eda, sql, reporting]
datasets: [ecommerce_orders, web_analytics_logs, product_catalog_bmecat, email_campaigns, customer_rfm]
tags: [ecommerce, web_analytics, bmecat, rfm, nps, ctr, depth_of_visit, scorecard, sla, seo]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Phạm vi dữ liệu E-Commerce và Web Analytics
Tài liệu này áp dụng cho các tập dữ liệu thương mại điện tử (`ecommerce_orders`), danh mục sản phẩm chuẩn BMEcat (`product_catalog_bmecat`), nhật ký hành vi truy cập website (`web_analytics_logs`), dữ liệu chiến dịch email marketing (`email_campaigns`) và phân khúc khách hàng (`customer_rfm`). Mục tiêu phân tích là đo lường hiệu quả chuyển đổi, đánh giá hành vi người dùng trên web, tối ưu danh mục sản phẩm (Product Feed/SCO) và theo dõi mức độ hoàn thành mục tiêu (Target Fulfilment) qua hệ thống Scorecard.

### 1.2 Khung quản trị hiệu suất và Quy trình kiểm soát (Control Cycle)
Hệ thống báo cáo E-Commerce vận hành theo chu trình kiểm soát gồm: Lập kế hoạch mục tiêu (Planning theo tiêu chí SMART: Specific, Measurable, Achievable, Relevant, Time-bound), Vận hành & Giám sát (Realization & Monitoring), Báo cáo (Reporting), Phân tích sai lệch & Dự báo (Deviation Analysis & Forecast), và Hành động khắc phục (Actions & Monitoring). Một Scorecard quản trị hiệu quả cần tập trung vào các chỉ số cốt lõi với nguyên tắc giới hạn tối đa $20$ chỉ số ("Twenty is plenty") để tránh nhiễu thông tin.

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Danh mục dữ liệu sản phẩm chuẩn BMEcat & Đơn hàng
Các trường dữ liệu cốt lõi của danh mục sản phẩm chuẩn trao đổi dữ liệu BMEcat và giao dịch thương mại điện tử được quy chuẩn hóa như sau:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `article_number` | Text | Mã định danh sản phẩm nội bộ (BMEcat Identification) | Chuỗi ký tự duy nhất, không Null |
| `ean_code` | Text | Mã vạch thương phẩm quốc tế (EAN) | Chuỗi số chuẩn EAN (giữ kiểu Text tránh mất số $0$ đầu) |
| `erp_material_group` | Text | Nhóm vật tư/danh mục sản phẩm từ hệ thống ERP | Giá trị chuẩn hóa theo cây danh mục ERP |
| `list_price` | Fixed Decimal Number | Giá niêm yết của sản phẩm | Số dương $> 0$ |
| `rebate_amount` | Fixed Decimal Number | Khoản chiết khấu / giảm giá thương mại | Giá trị $\ge 0$ và $\le$ `list_price` |
| `minimal_order_size` | Whole Number | Số lượng đặt hàng tối thiểu (MOQ) | Số nguyên $\ge 1$ |
| `delivery_period_days` | Whole Number | Thời gian giao hàng cam kết (Logistics) | Số nguyên $\ge 0$ |
| `packaging_unit` | Text | Đơn vị đóng gói vận chuyển | Ví dụ: Box, Pallet, Piece |

### 2.2 Dữ liệu hành vi truy cập Web Analytics & SEO
Các thuộc tính thô thu thập từ nhật ký truy cập website, cookie và chiến dịch quảng cáo trực tuyến phục vụ tính toán KPI tương tác:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `session_id` | Text | Mã định danh phiên truy cập (Visit) | Duy nhất theo từng lượt truy cập |
| `visitor_id` | Text | Mã khách truy cập ghi nhận qua Cookie | Chuỗi định danh duy nhất (khách mới hoặc quay lại) |
| `is_registered_user` | True/False | Cờ xác định người dùng đã đăng ký tài khoản | `True` / `False` |
| `page_views` | Whole Number | Số lượt xem trang trong một phiên | Số nguyên $\ge 1$ (1-click hoặc n-click visit) |
| `visit_duration_sec` | Whole Number | Thời lượng lưu lại trên trang (giây) | Giá trị $\ge 0$ |
| `server_response_time_sec` | Decimal Number | Thời gian phản hồi/tải trang của máy chủ | Ngưỡng NFR hợp lệ $\le 30$ giây |
| `referrer_url` | Text | Đường dẫn nguồn giới thiệu khách truy cập | URL hợp lệ hoặc `Direct` |
| `banner_impressions` | Whole Number | Độ phủ hiển thị quảng cáo banner (Coverage) | Số nguyên $\ge 0$ |
| `banner_clicks` | Whole Number | Số lượt nhấp chuột vào banner (Click-throughs) | Số nguyên $\ge 0$ và $\le$ `banner_impressions` |
| `meta_description_len` | Whole Number | Độ dài đoạn mô tả SEO (Meta Description) | Chuẩn tối ưu $100$–$160$ ký tự |
| `page_rank` | Whole Number | Điểm xếp hạng độ uy tín trang web (PR) | Miền hợp lệ từ $0$ đến $10$ (thông thường $1$–$10$) |

## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)

### 3.1 Quy tắc làm sạch định dạng CSV và Xử lý giá trị Null
Dữ liệu trích xuất từ các nền tảng E-Commerce (Shopify, Google Analytics, Excel) thường ở định dạng CSV phân cách bằng dấu phẩy và chứa chuỗi đại diện thiếu dữ liệu như `"N/A"` hoặc chuỗi rỗng `""`.
- **Chuẩn hóa chuỗi rỗng:** Chuyển toàn bộ giá trị `"N/A"`, `""` về `NULL` chuẩn hệ thống trước khi ép kiểu.
- **Cột khóa định danh (`article_number`, `session_id`, `visitor_id`):** Áp dụng `drop_rows` nếu Null vì không thể định danh đối tượng hay ghép bảng.
- **Cột phân loại (`referrer_url`, `erp_material_group`, `browser_os`):** Áp dụng `impute_unknown` (gán `"Unknown"` hoặc `"Direct"` cho `referrer_url`).
- **Cột số lượng tương tác (`banner_clicks`, `rebate_amount`):** Nếu Null do không phát sinh sự kiện, áp dụng gán $0$; nếu cột đo thời gian (`visit_duration_sec`) bị thiếu do lỗi đóng trình duyệt đột ngột, áp dụng `impute_median` hoặc `tag_attention`.

### 3.2 Phân biệt Ngoại lai bản chất nghiệp vụ và Lỗi nhập liệu
AI Data Analyst Agent cần tách biệt rạch ròi giữa ngoại lai phản ánh hành vi thực và lỗi kỹ thuật hệ thống:
- **Ngoại lai bản chất nghiệp vụ (Giữ nguyên + gắn `Attention_Tag`):** Nhóm top $10$ khách hàng có doanh số bán hàng vượt trội (VIP/B2B bulk orders), hoặc các phiên truy cập có số lượt xem trang (`page_views`) cực lớn từ khách hàng nghiên cứu mua sỉ. Tuyệt đối không loại bỏ mà cần gắn cờ để phân tích riêng theo nhóm RFM.
- **Ngưỡng vật lý & Lỗi kỹ thuật (Xử lý/Cảnh báo):** `page_rank` nằm ngoài đoạn $[0, 10]$, `banner_clicks > banner_impressions`, giá trị `list_price` hoặc `visit_duration_sec` bị âm (kiểm tra lỗi đảo dấu hoặc lỗi ghi log, xử lý bằng `tag_attention` hoặc thay bằng Q2 Median). Các phiên có `server_response_time_sec > 30` giây hoặc phát sinh `transmission_errors` cần tách riêng khỏi tập phân tích hành vi chuẩn để điều tra sự cố hạ tầng.

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Bộ chỉ số Web Analytics & Chuyển đổi nội dung
Các chỉ số kết hợp từ dữ liệu thô Web Analytics giúp đánh giá chất lượng lưu lượng truy cập và hiệu quả quảng cáo:
- **Độ sâu lượt truy cập (Depth of Visit):**
  $$\text{Depth of Visit} = \frac{\sum \text{Page Views}}{\sum \text{Visits}}$$
- **Tỷ lệ truy cập 1 nhấp chuột (1-Click Visit Rate / Bounce Proxy):**
  $$\text{1-Click Rate} = \frac{\text{Visits with } 1 \text{ Page View}}{\text{Total Visits}} \times 100\%$$
- **Tỷ lệ nhấp quảng cáo (Click-Through Rate - CTR):**
  $$\text{CTR} = \frac{\sum \text{Banner Clicks}}{\sum \text{Banner Impressions}} \times 100\%$$
- **Tỷ lệ người dùng quay lại & Người dùng đăng ký:** Tính bằng tỷ trọng `Multiple Visitors` và `Registered Users` trên tổng số `Total Visitors`.
- **DAX tham khảo cho Depth of Visit:**
  ```dax
  Depth of Visit = DIVIDE(SUM(FactWebAnalytics[page_views]), DISTINCTCOUNT(FactWebAnalytics[session_id]), 0)
  ```

### 4.2 Ngưỡng chuẩn SEO, Email Marketing và Yêu cầu Phi chức năng (NFR)
Tài liệu gốc thiết lập các ngưỡng đánh giá cụ thể cho vận hành E-Commerce và hạ tầng website:
- **Hiệu quả chiến dịch Email theo sự kiện (Event-driven Email vs Broadcast):** Chuẩn tham chiếu kỳ vọng tăng $+70\%$ tỷ lệ mở (Open Rate), tăng $+152\%$ tỷ lệ nhấp (Click Rate) và giảm $-38\%$ tỷ lệ hủy đăng ký (Unsubscribe Rate).
- **Ngưỡng chuẩn SEO:** Độ dài `meta_description` đạt chuẩn nằm trong khoảng $100$–$160$ ký tự; từ khóa đuôi dài (`Long-Tail Keyword`) gồm $\ge 3$ từ.
- **Ngưỡng vận hành hệ thống (NFR & SLA):** Khả năng chịu tải đồng thời (`Scalability`) tối thiểu $100$ người dùng (`NFR-001`); tốc độ tải trang (`Speed`) tối đa $\le 30$ giây ở điều kiện mạng tốt (`NFR-002`); tính khả dụng không trả lỗi trang hỏng (`NFR-003`) và bắt buộc mã hóa SSL cho thanh toán trực tuyến (`NFR-004`).
- **Mức độ hài lòng khách hàng (NPS):** Đo lường mức độ sẵn sàng giới thiệu sản phẩm/doanh nghiệp của khách hàng sang người khác.

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Kiến trúc Star Schema cho E-Commerce & Web Analytics
- **Các bảng Fact:**
  - `FactOrders`: Chứa giao dịch đặt hàng, doanh số bán hàng (`sales_volume`), `list_price`, `rebate_amount`, số lượng đặt, nối với `DimDate` qua khóa `OrderDateKey`.
  - `FactWebSessions`: Chứa dữ liệu cấp phiên truy cập (`page_views`, `visit_duration_sec`, `server_response_time_sec`, `banner_impressions`, `banner_clicks`, `downloads`, `form_requests`), nối với `DimDate` qua `VisitDateKey`.
- **Các bảng Dim đặc thù:**
  - `DimProduct` (chuẩn BMEcat: `article_number`, `ean_code`, `erp_material_group`, thuộc tính kích thước/màu sắc, `packaging_unit`, `delivery_period_days`).
  - `DimCustomer`: Thông tin nhân khẩu học, cờ `is_registered_user`, phân khúc **RFM** (Recency, Frequency, Monetary) và nhóm tài khoản chiến lược B2B.
  - `DimTrafficSource`: Kênh chiến dịch, `referrer_url`, từ khóa tìm kiếm, vị trí địa lý (`GeoOrigin`) và hạ tầng thiết bị (`Browser`, `OS`).

### 5.2 Góc nhìn EDA ưu tiên theo Câu hỏi Quản trị
Khi thực hiện khám phá dữ liệu (EDA) trên tập dữ liệu E-Commerce, ưu tiên trả lời các câu hỏi quản trị cốt lõi sau:
1. **Xếp hạng Top 10 khách hàng đóng góp doanh số cao nhất:** Biểu đồ Bar Chart sắp xếp giảm dần theo `Sales Volume` trong kỳ phân tích để phát hiện mức độ tập trung doanh thu.
2. **Phân tích hành trình và chất lượng truy cập:** So sánh tỷ lệ `1-Click Visits` vs `n-Click Visits`, phân bố `Depth of Visit` và phân tích chuỗi đường dẫn nhấp chuột (`Click Paths`) từ Entry Site đến Exit Site.
3. **Hiệu quả tiếp thị và tương tác trực tiếp:** Đối chiếu lưu lượng truy cập theo nguồn địa lý, trình duyệt/thiết bị, lượng đăng ký Newsletter, lượt tải tài liệu sản phẩm (Brochure Downloads), số yêu cầu qua Contact Form và số đánh giá sản phẩm (`Product Reviews`).