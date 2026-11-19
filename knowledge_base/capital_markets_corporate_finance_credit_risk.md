---
title: Chuẩn hóa Dữ liệu Thị trường Vốn, Tài chính Doanh nghiệp & Rủi ro Tín dụng
domain: finance
applies_to: [cleaning, data_dictionary, star_schema, eda, sql, reporting]
datasets: [capital_markets_positions, mortgage_pipeline_warehouse, credit_transition_matrix, corporate_financials]
tags: [roce, ebit, beta, capm, credit_risk, cpv, transition_matrix, mortgage_banking, esma, xbrl]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Phạm vi Thị trường Vốn, Chứng khoán hóa và Ngân hàng Thế chấp
Tài liệu này áp dụng cho các tập dữ liệu hoạt động kinh doanh vốn và giao dịch tài chính (`capital_markets_positions`), báo cáo tài chính chuẩn hóa XBRL/ESEF theo quy định ESMA/ESAP, danh mục cho vay thế chấp (`mortgage_pipeline_warehouse`), cùng dữ liệu mô hình hóa rủi ro tín dụng (`credit_transition_matrix`, Credit Portfolio View - CPV). Mục tiêu là hỗ trợ kiểm soát rủi ro đối tác (Counterparty Credit Risk), đối chiếu sổ cái (GL Reconciliation), phân tích động lực giá trị doanh nghiệp (Value Driver Analysis) và đánh giá tổn thất danh mục tín dụng.

### 1.2 Nguyên tắc quản trị Hệ thống Thông tin Quản trị (MIS) Thị trường Vốn
Theo sổ tay nghiệp vụ Thị trường Vốn (*Trading and Capital-Markets Activities Manual*), dữ liệu báo cáo quản trị phải đảm bảo nguyên tắc tách biệt nhiệm vụ giữa bộ phận giao dịch tuyến đầu (**Front Office**) và bộ phận xử lý/lập báo cáo (**Back Office**). Mọi luồng dữ liệu từ đầu vào (nguồn giá thị trường bên ngoài như Reuters, Telerate, Bloomberg) qua mô hình định giá đến báo cáo cuối cùng đều phải có dấu vết kiểm toán (**Audit Trail**) đầy đủ và quy trình thẩm định mô hình độc lập (**Model Validation**).

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Dữ liệu Vị thế Tài chính, Chứng khoán & Báo cáo Quy định
Các trường định danh và thuộc tính tài chính cốt lõi dùng để liên kết xuyên suốt tổ chức phát hành, công cụ tài chính và mô hình định giá/rủi ro:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `LEI` | Text | Mã định danh pháp nhân tổ chức phát hành (ESMA/ESAP) | Chuỗi chuẩn ISO 17442 ($20$ ký tự), không Null |
| `ISIN` | Text | Mã định danh chứng khoán quốc tế | Chuỗi chuẩn ISO 6166 ($12$ ký tự), liên kết với `LEI` |
| `maturity_date` | Date | Ngày đáo hạn của công cụ tài chính/hợp đồng | Ngày hợp lệ $\ge$ ngày giao dịch |
| `repricing_date` | Date | Ngày định giá lại lãi suất của vị thế | Dùng phân biệt kỳ hạn và rủi ro lãi suất |
| `coupon_rate` | Decimal Number | Lãi suất danh nghĩa (Coupon) của công cụ nợ | Dạng thập phân (vd: $0.05$ tương ứng $5\%$), $\ge 0$ |
| `amortization_rate` | Decimal Number | Tỷ lệ khấu hao/trả gốc định kỳ | Giá trị trong khoảng $[0, 1]$ |
| `asset_yield` | Decimal Number | Lợi suất hiện hành của tài sản tài chính | Dạng thập phân |
| `liability_cost` | Decimal Number | Chi phí vốn hiện hành của khoản nợ phải trả | Dạng thập phân $\ge 0$ |
| `has_embedded_option` | True/False | Cờ xác định công cụ có quyền chọn kèm theo | `True` / `False` |
| `manual_override_flag` | True/False | Cờ ghi nhận giá/lãi suất thị trường bị can thiệp thủ công | `True` bắt buộc có phê duyệt và Audit Trail |

### 2.2 Dữ liệu Ngân hàng Thế chấp (Mortgage Banking) & Rủi ro Tín dụng
Các thuộc tính theo dõi hồ sơ thế chấp, tồn kho khoản vay và tham số ma trận rủi ro tín dụng:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `warehouse_aging_days` | Whole Number | Số ngày khoản vay thế chấp nằm trong kho chờ bán | Số nguyên $\ge 0$; ngưỡng cảnh báo $> 90$ ngày |
| `loan_status_flag` | Text | Trạng thái khoản vay thế chấp | `Pipeline`, `Warehouse`, `Portfolio`, `Foreclosure`, `OREO`, `SCRA` |
| `msa_cap_multiple` | Decimal Number | Hệ số vốn hóa quyền phục vụ thế chấp (MSA) | Phân loại theo từng dòng sản phẩm (`product_type`) |
| `default_prob_bps` | Decimal Number | Xác suất vỡ nợ cơ sở $p$ tính theo điểm cơ bản (bps) | Miền tham chiếu bảng CPV: $10$ đến $800$ bps |
| `asset_correlation_pct` | Decimal Number | Hệ số tương quan tài sản $\rho$ trong mô hình tín dụng | Dạng phần trăm, tham chiếu bảng CPV từ $1\%$ đến $50\%$ |
| `rating_from_to` | Text | Cặp hạng tín dụng chuyển dịch $(i, j)$ trong ma trận Markov | Xác suất chuyển dịch $m_{ij} \in [0, 1]$, tổng hàng $= 1$ |

## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)

### 3.1 Kiểm soát Toàn vẹn Dữ liệu Đầu vào và Đối chiếu Sổ cái (GL Reconciliation)
Dữ liệu vị thế tài chính thường được tải từ nhiều phân hệ độc lập, sổ cái tổng hợp (**General Ledger - GL**) hoặc nhập thủ công, dễ phát sinh dữ liệu "nhiễm bẩn" (`contaminated data`).
- **Quy tắc đối khớp bắt buộc:** Đối chiếu tổng số dư theo nhóm tài khoản rộng giữa dữ liệu mô hình với **General Ledger** và các bảng kê **Call Report** (FFIEC / FR Y-series). Kiểm tra bao phủ đầy đủ các công ty con phi ngân hàng (`non-bank subsidiaries`).
- **Kiểm soát luồng dữ liệu thị trường (Market Datafeeds):** Phát hiện các bản ghi thiếu dữ liệu từ nguồn Reuters/Telerate/Bloomberg (`incomplete datafeeds`). Mọi bản ghi có `manual_override_flag = True` phải được gắn `Attention_Tag = "Manual_Override_Audit"`, không tự ý ghi đè lại bằng giá tự động khi chưa qua xác minh.
- **Xử lý Null:** Các trường định danh pháp lý (`LEI`, `ISIN`) hoặc thuộc tính định giá cốt lõi (`maturity_date`, `coupon_rate`, `asset_yield`) nếu Null sẽ làm sai lệch mô hình định giá/rủi ro; áp dụng `tag_attention` và cô lập sang báo cáo ngoại lệ thay vì tự ý nội suy `impute_mean`.

### 3.2 Ngoại lai nghiệp vụ vs Vi phạm quy tắc Mô hình & Giới hạn Chính sách
- **Ngoại lai bản chất nghiệp vụ (Giữ nguyên + `Attention_Tag`):** Các khoản vay thế chấp nằm trong kho lưu trữ vượt quá $90$ ngày (`warehouse_aging_days > 90`) hoặc phải chuyển từ kho sang danh mục nắm giữ (`transferred to portfolio`) do vướng mắc hồ sơ/khả năng bán; các khoản vay thuộc diện bảo vệ quân nhân (**SCRA**) hoặc đang phát mãi (**Foreclosure / OREO**). Đây là các ngoại lai trọng yếu cần theo dõi trích lập dự phòng.
- **Vi phạm toán học trong Ma trận chuyển dịch Tín dụng (Transition Matrix):** Ma trận lấy mẫu từ dữ liệu lịch sử thường vi phạm tính đơn điệu ngẫu nhiên (**Stochastic Monotonicity**):
  $$\sum_{j \ge k} m_{ij} \text{ phải là hàm không giảm theo chỉ số hàng } i \text{ với mọi cột } k \text{ cố định}$$
  Khi kiểm tra chất lượng dữ liệu ma trận chuyển dịch lịch sử, nếu phát hiện vi phạm tính đơn điệu hoặc tổng xác suất một hàng khác $1$, cần gắn cờ lỗi mô hình để hiệu chỉnh (ví dụ bằng kỹ thuật *Simulated Annealing* hoặc *Generators* theo tài liệu).

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Phân rã Động lực Giá trị Doanh nghiệp (Value Driver & ROCE) và Beta
- **Tỷ suất sinh lời trên vốn sử dụng (ROCE):**
  $$\text{ROCE} = \frac{\text{EBIT}}{\text{Capital Employed}}$$
  Thực hành phân tích tài chính khuyến nghị phân rã biên lợi nhuận `EBIT Margin` sâu hơn tới các động lực vận hành thực tế (ví dụ trong bán lẻ: tách chi phí thành số chuyến đi trên mỗi giao dịch, chi phí trên mỗi chuyến đi và tổng số giao dịch; trong dược phẩm theo dõi `R&D pipeline`; trong thực phẩm đóng gói theo dõi `Market Share`).
- **Hệ số rủi ro hệ thống Beta (CAPM):** Đo lường kỳ vọng lợi nhuận và mức độ rủi ro tương quan với thị trường. Ngưỡng phân loại: $\beta > 1.0$ hàm ý kỳ vọng sinh lời cao hơn nhưng đi kèm rủi ro biến động lớn hơn mức trung bình thị trường.
- **DAX tham khảo cho ROCE:**
  ```dax
  ROCE = DIVIDE(SUM(FactFinancials[EBIT]), SUM(FactFinancials[CapitalEmployed]), 0)
  ```

### 4.2 Bảng tham chiếu Ngưỡng Tổn thất Rủi ro Tín dụng (Mức tin cậy 99.50%)
Trong mô hình phân bổ tổn thất danh mục tín dụng ở mức tin cậy $99.50\%$, tỷ lệ tổn thất danh mục tăng phi tuyến theo xác suất vỡ nợ cơ sở $p$ (đơn vị bps) và tương quan $\rho$ (đơn vị $\%$). Các mốc chuẩn trích từ bảng tham chiếu gốc:
- Tại $p = 10\text{ bps}$: tổn thất tăng từ $0.12\%$ ($\rho = 1\%$) lên $0.72\%$ ($\rho = 10\%$), $1.41\%$ ($\rho = 20\%$) và $3.54\%$ ($\rho = 50\%$).
- Tại $p = 100\text{ bps}$: tổn thất ở mức $0.88\%$ ($\rho = 1\%$), $4.55\%$ ($\rho = 10\%$), $8.46\%$ ($\rho = 20\%$) và $22.76\%$ ($\rho = 50\%$).
- Tại $p = 500\text{ bps}$: tổn thất ở mức $3.16\%$ ($\rho = 1\%$), $14.07\%$ ($\rho = 10\%$), $24.08\%$ ($\rho = 20\%$) và $54.86\%$ ($\rho = 50\%$).
- Tại $p = 800\text{ bps}$: tổn thất đạt tới $4.44\%$ ($\rho = 1\%$), $18.68\%$ ($\rho = 10\%$), $30.86\%$ ($\rho = 20\%$) và $64.20\%$ ($\rho = 50\%$).

### 4.3 Chỉ số Giám sát Hoạt động Thế chấp (Mortgage Banking)
- **Tỷ lệ tồn kho quá hạn (Warehouse Aging > 90 Days Rate):** Tỷ trọng dư nợ thế chấp lưu kho $> 90$ ngày trên tổng dư nợ Warehouse, phản ánh rủi ro thanh khoản và lỗi chứng từ.
- **Tỷ lệ rớt hồ sơ (Fallout Rate):** Đo lường tỷ lệ các cam kết cho vay trong `Pipeline` không hoàn tất giải ngân (dùng trong `Fallout Analysis Reports`), ảnh hưởng trực tiếp đến chiến lược phòng ngừa rủi ro (Hedging) bằng công cụ phái sinh.
- **Quản trị tiền mặt tập đoàn (Group Cash Management):** Áp dụng cơ chế cân đối đa tầng—từng công ty con tự cân đối tài khoản ngân hàng của mình trước khi thực hiện cân đối tập trung (Cash Pooling/Balancing) ở cấp Tập đoàn.

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Kiến trúc Star Schema cho Thị trường Vốn & Rủi ro Tín dụng
- **Các bảng Fact:**
  - `FactCapitalMarketPositions`: Lưu số dư vị thế, giá thị trường, `asset_yield`, `liability_cost`, lãi/lỗ theo rủi ro gánh chịu (`Profits vs Risks Assumed`), nối `DimDate` qua `ValuationDateKey`, `MaturityDateKey`, `RepricingDateKey`.
  - `FactMortgagePipeline`: Lưu dư nợ thế chấp, `warehouse_aging_days`, dự phòng phát mãi (`foreclosure_reserve`), hệ số `msa_cap_multiple`, nối `DimDate` theo `OriginationDateKey` và `ReportingDateKey`.
  - `FactCreditMigration`: Lưu xác suất chuyển dịch $m_{ij}$ và tổn thất kỳ vọng/ngoài kỳ vọng ở mức tin cậy $99.50\%$.
- **Các bảng Dim đặc thù:**
  - `DimSecurityInstrument`: Lưu `ISIN`, `LEI`, loại công cụ (Commercial Paper, Repo, U.S. Treasury Bills/Notes/Bonds/STRIPS, Derivatives), `coupon_rate`, `has_embedded_option`.
  - `DimEntityGroup`: Phân cấp Tập đoàn -> Công ty con ngân hàng / phi ngân hàng (phục vụ hợp nhất dữ liệu & Group Cash Management).
  - `DimRatingGrade`: Hạng mức tín dụng, nhóm phân loại tài sản (Commercial Bank Examination classification).

### 5.2 Góc nhìn EDA ưu tiên cho AI Data Analyst Agent
1. **Đối chiếu Sổ cái và Kiểm soát Can thiệp thủ công:** Biểu đồ theo dõi chênh lệch đối chiếu (`Variance Tolerance`) giữa hệ thống giao dịch và GL qua các tháng, kết hợp tỷ trọng bản ghi có `manual_override_flag = True`.
2. **Phân tích Tuổi kho thế chấp & Tỷ lệ Fallout:** Biểu đồ phân phối `warehouse_aging_days` (nhấn mạnh ngưỡng $> 90$ ngày) và xu hướng `Fallout Rate` theo sản phẩm thế chấp.
3. **Bản đồ nhiệt Ma trận chuyển dịch & Đường cong tổn thất CPV:** Heatmap ma trận chuyển dịch hạng tín dụng để kiểm tra trực quan tính đơn điệu và biểu đồ nhạy cảm tổn thất $99.50\%$ theo biến thiên của $p$ (bps) và $\rho$ ($\%$).