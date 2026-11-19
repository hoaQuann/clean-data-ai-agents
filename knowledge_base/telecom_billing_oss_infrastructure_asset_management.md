---
title: Chuẩn hóa Dữ liệu Tính cước Viễn thông (CDR), OSS & Quản trị Tài sản Hạ tầng
domain: operations
applies_to: [cleaning, data_dictionary, star_schema, eda, sql, reporting]
datasets: [telecom_cdr_udr, billing_invoice_tags, oss_network_inventory, infrastructure_assets]
tags: [telecom_billing, cdr, udr, mediation, doc1, oss, fcaps, asset_management, lof, cof]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Phạm vi Tính cước Viễn thông (Telecom Billing) & Hệ thống OSS
Tài liệu này áp dụng cho chuỗi dữ liệu tính cước viễn thông đi từ các phần tử mạng (`MSCS`, `SMSCS`, `WAP Gateway`, `Routers`, `Content Servers`) sinh ra bản ghi sử dụng thô (`Raw UDRs`), qua tầng hòa giải (**Mediation**) chuẩn hóa thành `Formatted UDRs` / bản ghi chi tiết cuộc gọi (**CDR**), đến hệ thống tính cước (**Billing Engine**), bộ xử lý hậu kỳ (**Bill Post Processor - BPP**) và công cụ định dạng hóa đơn (**DOC1**). Đồng thời, tài liệu bao phủ kho dữ liệu mạng lưới và khách hàng trong Hệ thống Hỗ trợ Vận hành (**OSS** — khung **FCAPS**) phục vụ phân tích trải nghiệm khách hàng (**CEX**) và quy hoạch dung lượng mạng (như triển khai nâng cấp LTE).

### 1.2 Phạm vi Quản trị Tài sản Hạ tầng (Asset Management)
Tài liệu áp dụng cho tập dữ liệu kiểm kê tài sản hạ tầng kỹ thuật (`infrastructure_assets`, ví dụ mạng lưới cấp/thoát nước, trạm bơm, hệ thống lọc, hố ga) theo Sổ tay *Asset Management Handbook & Toolkit*. Mục tiêu phân tích là đánh giá tình trạng vật lý, tuổi thọ hữu ích còn lại, xác suất hư hỏng (**LoF**), hậu quả hư hỏng (**CoF**) và xếp hạng rủi ro tổng thể để hỗ trợ ra quyết định đầu tư và bảo trì.

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Thuộc tính bản ghi CDR & Thẻ dữ liệu Hóa đơn ASCII / DOC1
Các thuộc tính cốt lõi của bản ghi cước CDR và cấu trúc ánh xạ thẻ ASCII (`TAGNAME tagvalue`) trong hệ thống tính cước viễn thông:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `calling_party_a_number` | Text | Số thuê bao gọi đi (A number) | Chuỗi số điện thoại chuẩn, giữ kiểu Text tránh mất số $0$ |
| `called_party_b_number` | Text | Số thuê bao nhận cuộc gọi (B number) | Chuỗi số điện thoại chuẩn |
| `call_start_datetime` | Date/Time | Ngày và giờ bắt đầu cuộc gọi | Chuẩn ngày giờ đầy đủ, không Null |
| `call_duration_sec` | Whole Number | Thời lượng cuộc gọi thực tế | Số nguyên $\ge 0$ |
| `ACCOUNTNO` | Text | Mã tài khoản thuê bao (ánh xạ DOC1: `ACC0010000`) | Khóa định danh tài khoản hóa đơn |
| `ADDRESSNAME` | Text | Tên người/đơn vị nhận hóa đơn (`ACC0020000`) | Chuỗi văn bản chuẩn hóa |
| `BUSINESSNAME` | Text | Tên doanh nghiệp khách hàng (`ACC0120000`) | Có thể Null với thuê bao cá nhân |
| `POINTSBALANCE` | Whole Number | Số dư điểm thưởng đầu kỳ | Số nguyên $\ge 0$ |
| `POINTSEARNED` | Whole Number | Số điểm thưởng tích lũy trong kỳ | Số nguyên $\ge 0$ |
| `POINTSREDEEMED` | Whole Number | Số điểm thưởng đã quy đổi trong kỳ | Số nguyên $\ge 0$ |
| `POINTSADJUST` | Whole Number | Số điểm thưởng điều chỉnh (cộng hoặc trừ) | Số nguyên (có thể âm hoặc dương) |
| `NEWPOINTSBALANCE` | Whole Number | Số dư điểm thưởng cuối kỳ (DOCEND kiểm chứng) | Phải khớp phương trình cân đối điểm thưởng |

### 2.2 Dữ liệu Kiểm kê và Đánh giá Rủi ro Tài sản Hạ tầng
Các trường dữ liệu khởi tạo bắt buộc cho bảng quản lý tài sản kỹ thuật (`infrastructure_assets`):

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `asset_id` | Text | Mã định danh duy nhất theo quy ước phân cấp | Vd: `W-TMT-FIL-034` (Utility-Category-Equip-Num) hoặc `M-3201-MNTG-0345` |
| `asset_name` | Text | Tên gọi mô tả thiết bị/tài sản | Không Null |
| `asset_location` | Text | Địa chỉ đường, số nhà hoặc tên tòa nhà đặt tài sản | Chuỗi vị trí chuẩn hóa |
| `asset_category` | Text | Nhóm tài sản chính (vd: Pump, Treatment, Distribution) | Danh mục chuẩn hóa theo loại hình hạ tầng |
| `asset_type` | Text | Loại thiết bị cụ thể (vd: raw water pump, filter, manhole) | Danh mục con của `asset_category` |
| `capacity_spec` | Decimal Number | Thông số công suất (kích thước, chiều dài, mã lực HP) | Giá trị $> 0$ kèm đơn vị đo |
| `installation_date` | Date | Ngày lắp đặt đưa tài sản vào vận hành | Ngày hợp lệ $\le$ ngày hiện tại |
| `remaining_useful_life` | Decimal Number | Tuổi thọ hữu ích ước tính còn lại (năm) | Giá trị $\ge 0$ |
| `condition_score` | Text / Whole Number | Tình trạng vật lý hiện tại của tài sản | Thang điểm đánh giá kỹ thuật chuẩn nội bộ |
| `likelihood_of_failure` | Decimal Number | Xác suất xảy ra hư hỏng (LoF) | Thang đánh giá rủi ro chuẩn hóa |
| `consequence_of_failure` | Decimal Number | Mức độ hậu quả nếu tài sản hư hỏng (CoF) | Thang đánh giá tác động chuẩn hóa |
| `overall_risk_rating` | Decimal Number | Xếp hạng rủi ro tổng thể của tài sản | Hàm kết hợp giữa LoF và CoF |

## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)

### 3.1 Phân tách và Làm sạch tệp hóa đơn ASCII & Bản ghi CDR
- **Phân tích cú pháp tệp ASCII Billing:** Mỗi dòng có dạng `TAGNAME tagvalue`, phân cách bởi dấu cách (`tagsep = space`). Nếu `tagvalue` là danh sách giá trị thì phân cách mặc định bằng dấu phẩy (`,`). Cần tách chính xác theo khoảng trắng đầu tiên để tránh cắt vỡ chuỗi trong `ADDRESS1..5` hoặc `BUSINESSNAME`, và kết thúc khối hóa đơn tại thẻ `DOCEND`.
- **Ánh xạ mã thẻ cố định (DOC1 Mapping):** Chuẩn hóa các nhóm thẻ lặp như `ACCUMBONUSPOINTS_1` đến `ACCUMBONUSPOINTS_5` (cùng ánh xạ về mã cố định `BON0050100`) và `ADDRESS1` đến `ADDRESS5` (`ACC0030000`–`ACC0070000`) trước khi nạp vào bảng phân tích.
- **Xử lý Null:** Trong bảng CDR, nếu thiếu `calling_party_a_number`, `called_party_b_number` hoặc `call_start_datetime`, áp dụng `drop_rows` sang bảng lỗi Mediation (CDR Error Queue). Trong bảng hóa đơn, `BUSINESSNAME` Null là hợp lệ với khách hàng cá nhân (`impute_unknown` thành `"Individual"`), còn `POINTSREDEEMED` rỗng (như mẫu tài liệu gốc không ghi số) phải chuẩn hóa về $0$.

### 3.2 Ngoại lai bản chất nghiệp vụ vs Lỗi vật lý/cân đối
- **Ngoại lai bản chất nghiệp vụ (Giữ nguyên + `Attention_Tag`):** Các thuê bao tổng đài doanh nghiệp phát sinh mật độ CDR cực lớn, các cuộc gọi kéo dài bất thường nhưng hợp lệ về mặt phiên mạng, hoặc các tài sản hạ tầng cốt lõi có `consequence_of_failure` cực đại dù xác suất hỏng thấp. Giữ nguyên và gắn cờ để phục vụ quy hoạch dung lượng mạng (OSS Planning) và ưu tiên bảo trì.
- **Lỗi vật lý & Cân đối kế toán điểm thưởng:**
  - `call_duration_sec < 0` hoặc `remaining_useful_life < 0` là lỗi hệ thống/nhập liệu; áp dụng `tag_attention` hoặc đưa về $0$ đối với tài sản đã hết khấu hao sử dụng.
  - Kiểm tra phương trình cân đối điểm thưởng hóa đơn: nếu `NEWPOINTSBALANCE` không bằng `POINTSBALANCE + POINTSEARNED - POINTSREDEEMED + POINTSADJUST`, gắn cờ lỗi `Bill_Post_Processing_Mismatch`.
  - Kiểm tra chuẩn định dạng mã tài sản (`asset_id`) theo mẫu quy định (ví dụ `A-BCD-EFG-123` với `A` là loại tiện ích W/Wastewater, `BCD` là phân khu, `EFG` là loại thiết bị, `123` là số thứ tự).

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Chỉ số Cân đối Điểm thưởng Hóa đơn & Khai thác Mạng lưới OSS
- **Phương trình kiểm toán Điểm thưởng Hóa đơn (Bill Post Processor Audit):**
  $$\text{NewPointsBalance} = \text{PointsBalance} + \text{PointsEarned} - \text{PointsRedeemed} + \text{PointsAdjust}$$
- **Mức độ sử dụng dung lượng cổng/mạng (OSS Capacity & Port Availability):** Đo lường tỷ lệ cổng kết nối sẵn sàng tại điểm truy cập (Access Point) từ cơ sở dữ liệu OSS Inventory để đánh giá khả năng đấu nối khách hàng mới mà không cần khảo sát hiện trường.
- **Chỉ số Dịch vụ Hạ tầng ICT/Viễn thông (Service Scorecard):** Bao gồm Độ sẵn sàng dịch vụ (`Service Availability`), Số lần gián đoạn dịch vụ (`Number of Service Breakdowns`), Thời gian khởi động lại sau sự cố (`Restart Time`), Tỷ lệ sự cố trên mỗi người dùng (`Incidents per User`), và Số vấn đề chưa được giải quyết (`Unresolved Problems`).

### 4.2 Khung Đánh giá Rủi ro Tài sản Hạ tầng (Risk Rating Framework)
- **Điểm Rủi ro Tổng thể tài sản (Overall Risk Rating):** Tổng hợp từ Xác suất hư hỏng (`LoF`) và Hậu quả hư hỏng (`CoF`):
  $$\text{Overall Risk Rating} = f(\text{LoF}, \text{CoF}) = \text{LoF} \times \text{CoF}$$
- **SQL phát hiện lỗi cân đối điểm thưởng trong tệp hóa đơn:**
  ```sql
  SELECT ACCOUNTNO, POINTSBALANCE, POINTSEARNED, POINTSREDEEMED, POINTSADJUST, NEWPOINTSBALANCE
  FROM billing_invoice_tags
  WHERE NEWPOINTSBALANCE <> (POINTSBALANCE + POINTSEARNED - COALESCE(POINTSREDEEMED, 0) + POINTSADJUST);
  ```

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Kiến trúc Star Schema cho Telecom Billing & Asset Management
- **Các bảng Fact:**
  - `FactCDRUsage`: Hạt mịn từng bản ghi CDR/UDR sau Mediation (`call_duration_sec`, dung lượng sử dụng), nối `DimDate` qua `CallStartDateKey`.
  - `FactBillingInvoices`: Hạt mịn theo kỳ hóa đơn và `ACCOUNTNO` (`POINTSBALANCE`, `POINTSEARNED`, `POINTSREDEEMED`, `POINTSADJUST`, `NEWPOINTSBALANCE`, giá trị điều chỉnh `TSTARTADJ`).
  - `FactAssetRiskAssessment`: Hạt mịn theo kỳ kiểm tra tài sản (`remaining_useful_life`, `condition_score`, `likelihood_of_failure`, `consequence_of_failure`, `overall_risk_rating`), nối `DimDate` qua `InspectionDateKey` và `InstallationDateKey`.
- **Các bảng Dim đặc thù:**
  - `DimSubscriberAccount`: Thông tin tài khoản (`ACCOUNTNO`, `ADDRESSNAME`, `BUSINESSNAME`, địa chỉ `ADDRESS1..5`).
  - `DimNetworkElement`: Danh mục phần tử mạng OSS (`MSCS`, `SMSCS`, `WAP Gateway`, `Routers`, `Content Servers`) và trạng thái cổng kết nối.
  - `DimInfrastructureAsset`: Phân rã mã định danh `asset_id` thành `UtilityType`, `MajorCategory`, `EquipmentType`, `asset_location`, `capacity_spec`.

### 5.2 Góc nhìn EDA ưu tiên cho AI Data Analyst Agent
1. **Phân tích lưu lượng CDR theo khung giờ & Phần tử mạng:** Biểu đồ chuỗi thời gian mật độ cuộc gọi và tổng `call_duration_sec` theo từng loại `Network Element` để phục vụ quy hoạch dung lượng mạng chiến lược và chiến thuật (OSS Planning).
2. **Ma trận Rủi ro Tài sản (LoF vs CoF Risk Matrix):** Biểu đồ Scatter Plot / Heatmap đặt `likelihood_of_failure` trên một trục và `consequence_of_failure` trên trục còn lại, tô màu theo `remaining_useful_life` để ưu tiên ngân sách thay thế thiết bị hạ tầng.
3. **Kiểm toán độ sạch Mediation & Bill Post Processing:** Theo dõi tỷ lệ lỗi ánh xạ thẻ DOC1 và sai lệch cân đối điểm thưởng theo từng chu kỳ xuất hóa đơn.