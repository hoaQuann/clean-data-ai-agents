---
title: Chuẩn hóa Dữ liệu Thanh toán ISO 20022, SEPA, Bù trừ & Kiều hối
domain: finance
applies_to: [cleaning, data_dictionary, star_schema, eda, sql, reporting]
datasets: [iso20022_bah_messages, sepa_pain001_pain002, dtcc_reorg_messages, remittances_itrs_mto]
tags: [iso20022, sepa, pain001, pain002, rits, dtcc, bic, lei, remittances, dqaf]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Phạm vi hệ thống Thanh toán, Bù trừ và Sự kiện Doanh nghiệp
Tài liệu này chuẩn hóa dữ liệu điện thanh toán và bù trừ theo chuẩn quốc tế **ISO 20022**, bao gồm: điện thanh toán giá trị cao **RITS/SWIFT HVCS** (`pacs.008`, `pacs.009 CORE/COV`, `pacs.004`), lệnh chuyển tiền **SEPA Credit Transfer (SCT)** và điện tệp **PAIN.001 / PAIN.002** (ngân hàng Bank of Ireland, hệ thống bù trừ STEP2/FLEXCUBE), cùng điện xử lý quyền và tái cấu trúc chứng khoán **DTCC Corporate Actions** (`CANO`, `CAPA`/`seev.035`, `CACO`/`seev.036`, `CAST`).

### 1.2 Phạm vi dữ liệu Kiều hối quốc tế và Khung chất lượng DQAF
Bên cạnh dữ liệu giao dịch điện tử ngân hàng, tài liệu áp dụng cho dữ liệu thống kê kiều hối quốc tế thu thập qua Hệ thống Báo cáo Giao dịch Quốc tế (**ITRS**), các Tổ chức Chuyển tiền (**MTOs**) và khảo sát hộ gia đình. Quy trình đánh giá độ tin cậy dữ liệu tuân thủ 6 trụ cột của Khung Đánh giá Chất lượng Dữ liệu IMF (**DQAF**): Điều kiện tiên quyết, Đảm bảo tính liêm chính, Cơ sở phương pháp luận, Độ chính xác & tin cậy, Tính hữu dụng (kỳ báo cáo, nhất quán, chính sách điều chỉnh) và Khả năng tiếp cận dữ liệu/metadata.

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Cấu trúc Business Application Header (BAH) & Điện thanh toán RITS/SWIFT
Các phần tử bắt buộc (`M [1..1]`) và tùy chọn (`O [0..1]`) trong lớp tiêu đề thông điệp ISO 20022 (`head.001.001.01`):

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `BICFI` | Text | Mã định danh tổ chức tài chính gửi/nhận (`<BICFI>`) | Chuẩn `BICFIDec2014Identifier` ($8$ hoặc $11$ ký tự); phải khớp Instructed Agent trong phần thân |
| `LEI` | Text | Mã định danh pháp nhân toàn cầu (`<LEI>`) | Tùy chọn `[0..1]`, chuẩn `LEIIdentifier` |
| `BizMsgIdr` | Text | Mã định danh duy nhất của thông điệp nghiệp vụ (`<BizMsgIdr>`) | `Max35Text`, bắt buộc, khớp với `Message Identification` của phần thân điện |
| `MsgDefIdr` | Text | Mã phiên bản định nghĩa thông điệp (`<MsgDefIdr>`) | `Max35Text`, vd: `pacs.008.001.09`, `seev.035.002.08` |
| `BizSvc` | Text | Mã dịch vụ nghiệp vụ trao đổi (`<BizSvc>`) | `apn.hvcs.01`, `apn.hvcs.xbrdr.01`, `apn.hvcs.cov.01`, `apn.hvcs.xbrdr.cov.01`, `apn.hvcs.inv.01` |
| `CreDt` | Date/Time | Ngày giờ khởi tạo BAH (`<CreDt>`) | Bắt buộc, chuẩn `HVPSPlus_DateTime` |
| `BizPrcgDt` | Date/Time | Ngày giờ xử lý nghiệp vụ do bên gửi chỉ định | Tùy chọn `[0..1]`, chuẩn `ISODateTime` |
| `CpyDplct` | Text | Cờ chỉ báo điện sao chép hoặc trùng lặp (`<CpyDplct>`) | Tùy chọn `[0..1]`: `COPY`, `CODU`, `DUPL` |
| `PssblDplct` | True/False | Cờ cảnh báo điện có khả năng bị gửi trùng (`<PssblDplct>`) | `YesNoIndicator` (`True`/`False`) |

### 2.2 Dữ liệu lệnh SEPA (PAIN.001 / PAIN.002) & Sự kiện DTCC ISO 20022
Các trường định danh và số dư cốt lõi phục vụ đối soát lệnh chuyển tiền SEPA và phân bổ quyền DTCC Reorganization:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `EndToEndId` | Text | Mã định danh xuyên suốt giao dịch (PAIN.001) | Bắt buộc, duy nhất trong Batch; không bắt đầu/kết thúc bằng `/` và không chứa `//` |
| `PmtInfId` | Text | Mã định danh lô thông tin thanh toán (Payment Info ID) | Bắt buộc, duy nhất trong tệp XML; cấm `/` ở đầu/cuối và `//` |
| `RemittanceInfo` | Text | Thông tin nội dung thanh toán đối soát hóa đơn (SEPA ERI) | Có cấu trúc (Structured Creditor Reference) hoặc phi cấu trúc, tối đa $140$ ký tự |
| `Event_Code` | Text | Mã sự kiện doanh nghiệp DTCC / ISO 20022 | Gắn với nhóm `DTCC Event Group` (Distributions, Redemptions, Reorganizations) |
| `MAND_CHOS_VOLU` | Text | Tính chất bắt buộc hay tự nguyện của sự kiện | Miền giá trị: `MAND`, `CHOS`, `VOLU` |
| `TtlUcvrdPrtctBal` | Decimal Number | Tổng số dư bảo vệ chưa được phủ (CAST Extension) | Số lượng đơn vị (`Unit`) hoặc mệnh giá (`FaceAmt`) $\ge 0$ |
| `OptnDalyInstdBal` | Decimal Number | Số dư chỉ thị hằng ngày theo từng lựa chọn (`Option`) | `Unit` hoặc `FaceAmt` $\ge 0$ |
| `OptnOvrsbcptQty` | Decimal Number | Số lượng đăng ký vượt mức (Oversubscription Quantity) | `Unit` $\ge 0$ |
| `EntitledAmount` | Fixed Decimal Number | Số tiền/quyền được hưởng khi phân bổ (CACO) | Giá trị tài chính chính xác $\ge 0$ |

## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)

### 3.1 Quy tắc kiểm định cấu trúc tệp, ký tự cấm và xử lý Null
- **Quy tắc bỏ thẻ rỗng XML (Unused Optional Tags):** Trong điện `PAIN.001` và ISO 20022, nếu phần tử tùy chọn `[0..1]` không có dữ liệu thì toàn bộ thẻ con và thẻ cha của nó phải bị lược bỏ khỏi XML. Khi nạp vào bảng phẳng, các cột tùy chọn vắng mặt mang giá trị `NULL` hợp lệ (áp dụng `impute_unknown` cho nhãn phân loại, không tự ý suy diễn giá trị tài chính).
- **Trường bắt buộc (`M [1..1]`):** Thiếu `BICFI`, `BizMsgIdr`, `EndToEndId`, `PmtInfId` hoặc `CreDt` là lỗi cấu trúc nghiêm trọng dẫn đến từ chối lệnh/lô thanh toán; áp dụng `drop_rows` khỏi tập thanh toán thành công và đẩy sang bảng ngoại lệ (`FactRejectedPayments`).
- **Quy tắc định dạng mã định danh & tên tệp:** Kiểm tra và loại bỏ lỗi cú pháp các mã tham chiếu bắt đầu/kết thúc bằng `/` hoặc chứa hai dấu gạch chéo liên tiếp `//`. Tên tệp `PAIN001` bắt buộc chứa chuỗi `"PAIN001"`, đuôi `.xml`, độ dài $\le 50$ ký tự, chỉ gồm chữ/số và dấu gạch dưới `_`, không chứa khoảng trắng. Tên tệp STEP2 tuân thủ cấu trúc `EEVVSSSBBBBBBBBX...X.Z` (với `EE="S2"`, `VV="03"`, `SSS="SCT"`, `Z="I"`).

### 3.2 Xử lý Điện trùng lặp, Giao dịch lùi ngày và Phân trang (Pagination)
- **Chống đếm trùng lặp (Deduplication):** Kiểm tra kết hợp `CpyDplct` (`COPY`, `CODU`, `DUPL`) và `PssblDplct`. Khi `CpyDplct` có giá trị, bắt buộc kiểm tra khối `<Rltd>` chứa thông tin BAH của lệnh gốc. Các điện bản sao phải được gắn `Attention_Tag = "Duplicate_Or_Copy"` để tránh tính trùng tổng giá trị thanh toán.
- **Điều chỉnh ngày thanh toán lùi (Backdated Settlement):** Theo quy tắc SEPA/FLEXCUBE, nếu giao dịch có ngày chỉ thị lùi về quá khứ (`back-dated`), ngày quyết toán (`settlement_date`) tự động dịch chuyển về ngày hiện tại (`current_date`).
- **Ghép nối điện phân trang DTCC (Pagination):** Do giới hạn dung lượng mạng SWIFT là $100\text{KB}$, các điện `CAST` và `CACO` tự nguyện có nhiều chỉ thị (ví dụ $50$ chỉ thị tách thành trang $1$ gồm $30$ chỉ thị và trang $2$ gồm $20$ chỉ thị) sẽ lặp lại các trường định danh bắt buộc (`Corporate Action Event ID`, `Official Corporate Action Event ID`, `Event Type`) nhưng **không lặp lại** chi tiết số dư tổng (`Balance Details`). Khi làm sạch, tuyệt đối không cộng dồn (`SUM`) phần thông tin lặp ở cấp Event mà chỉ tổng hợp ở cấp chi tiết giao dịch (`Transaction Sequence Number`).

### 3.3 Ngoại lai nghiệp vụ vs Sai lệch thống kê Kiều hối
- **Ngoại lai bản chất nghiệp vụ (Giữ nguyên + `Attention_Tag`):** Giao dịch thanh toán giá trị cao liên ngân hàng (`HVCS`), các lệnh bù trừ tổng hợp theo lô (`Bulk entries` của R-messages), hoặc dòng kiều hối tăng vọt theo mùa. Giữ nguyên giá trị thực và phân tầng phân tích theo loại dịch vụ (`BizSvc`).
- **Lỗi ngưỡng báo cáo (Reporting Threshold Bias):** Trong dữ liệu kiều hối ITRS, việc áp đặt ngưỡng báo cáo tối thiểu giúp giảm tải xử lý nhưng gây mất mát dữ liệu giao dịch nhỏ lẻ và sai lệch tổng lượng kiều hối. Ngoài ra, nhân viên giao dịch hoặc khách hàng có thể phân loại nhầm mục đích chuyển tiền; cần đối chiếu chéo (Cross-check) dữ liệu ITRS với dữ liệu di cư và dữ liệu tiền tệ để gắn cờ các bất thường.

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Chỉ số Đối soát, Tỷ lệ R-Message và Hiệu suất Thanh toán
- **Tỷ lệ lệnh bị từ chối / hoàn trả (R-Message Return/Rejection Rate):**
  Dựa trên báo cáo `PAIN.002.001.03` (phát hành hằng ngày lúc 19:00 khi phát sinh R-message trước hoặc sau quyết toán cho tệp `PAIN.001` gốc):
  $$\text{R-Message Rate} = \frac{\text{Count of Rejected/Returned Transactions (PAIN.002)}}{\text{Total Submitted Transactions (PAIN.001)}} \times 100\%$$
- **Tỷ lệ đối soát tự động (Automated Reconciliation Rate):** Đo lường tỷ lệ giao dịch SEPA sử dụng `Structured Creditor Reference` (tối đa $140$ ký tự chuẩn ISO) khớp tự động giữa công nợ phải thu và thanh toán nhận được.
- **Tỷ lệ phủ bảo vệ quyền (Uncovered Protect Ratio - DTCC CAST):**
  $$\text{Uncovered Protect Ratio} = \frac{\sum \text{OptnUcvrdPrtctBal}}{\sum \text{OptnDalyInstdBal}} \times 100\%$$
- **SQL kiểm tra trùng lặp theo `BizMsgIdr` và `CpyDplct`:**
  ```sql
  SELECT BizMsgIdr, COUNT(*) AS msg_count,
         SUM(CASE WHEN CpyDplct IN ('COPY', 'CODU', 'DUPL') THEN 1 ELSE 0 END) AS copy_count
  FROM iso20022_bah_messages
  GROUP BY BizMsgIdr
  HAVING COUNT(*) > 1;
  ```

### 4.2 Khung tiêu chí đánh giá Chất lượng dữ liệu Thanh toán & Kiều hối (DQAF)
Khi kiểm định chất lượng tập dữ liệu thanh toán và thống kê kiều hối, áp dụng 4 nhóm kiểm tra định lượng từ khung DQAF:
1. **Tính đầy đủ phạm vi (Coverage):** Tỷ trọng dòng tiền thu thập được từ ITRS/MTO so với ước tính mô hình tổng kiều hối.
2. **Tính kịp thời & Định kỳ (Timeliness & Periodicity):** Tuân thủ chu kỳ cắt sổ (Cut-off time, ví dụ xuất `PAIN.002` đúng 19:00 hằng ngày) và lịch công bố định kỳ.
3. **Tính nhất quán (Consistency):** Đối khớp nội bộ giữa Header (`BAH`) và Body (`Message Identification`, `Instructed Agent`), nhất quán chuỗi thời gian và đối khớp giữa các nguồn dữ liệu (ITRS vs MTO vs Khảo sát).
4. **Độ tin cậy điều chỉnh (Revision Analysis):** Theo dõi biên độ sai lệch giữa số liệu sơ bộ (`Preliminary`) và số liệu đã hiệu chỉnh (`Revised`).

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Kiến trúc Star Schema cho Thanh toán & Bù trừ ISO 20022
- **Các bảng Fact:**
  - `FactPaymentTransactions`: Hạt mịn (Grain) ở mức giao dịch (`EndToEndId` / `BizMsgIdr`), lưu giá trị giao dịch, cờ `CpyDplct`, `PssblDplct`, trạng thái thanh toán/R-message, nối `DimDate` theo `CreationDateKey` và `SettlementDateKey`.
  - `FactCorporateActionAllocations`: Hạt mịn ở mức chỉ thị/giao dịch (`Transaction Sequence Number`), lưu `TransactionQuantity`, `EntitledAmount`, `OptnDalyInstdBal`, `OptnOvrsbcptQty`, nối `DimDate` theo `TransactionDateKey` và `ApprovedDateKey`.
- **Các bảng Dim đặc thù:**
  - `DimFinancialInstitution`: Lưu `BICFI`, `LEI`, tên ngân hàng/PSP (Originator PSP, Beneficiary PSP, Direct Participant STEP2) và mã quốc gia chuẩn ISO 3166-1.
  - `DimMessageType`: Lưu `MsgDefIdr` (`pacs.008`, `pacs.009`, `pain.001`, `seev.035`, `seev.036`), mã nghiệp vụ (`BizSvc`), phiên bản tương thích (`002` tương thích ngược ISO 15022).
  - `DimCorporateActionEvent`: Lưu `Event_Code`, `DTCC Event Group`, `MAND_CHOS_VOLU`, `AssetClass`, `AssetType`, `ActiveUntilDate`.

### 5.2 Góc nhìn EDA ưu tiên cho AI Data Analyst Agent
1. **Phân tích luồng thanh toán nội địa vs xuyên biên giới:** Tách biểu đồ khối lượng và giá trị giao dịch theo `BizSvc` (`apn.hvcs.01` vs `apn.hvcs.xbrdr.01`) theo khung giờ trong ngày để phát hiện điểm nghẽn thanh khoản.
2. **Giám sát lỗi và R-Message:** Thống kê xu hướng số lượng tệp `PAIN.002` phát sinh hằng ngày, phân loại theo nhóm ngân hàng đối tác (`BICFI`) và nguyên nhân trả lệnh trước/sau quyết toán.
3. **Kiểm toán phân trang và trùng lặp:** Biểu đồ phát hiện sớm các cụm điện `CAST`/`CACO` bị phân trang và tỷ lệ điện gắn cờ `COPY`/`DUPL`/`PssblDplct` nhằm bảo đảm tính toàn vẹn khi tổng hợp báo cáo tài chính.