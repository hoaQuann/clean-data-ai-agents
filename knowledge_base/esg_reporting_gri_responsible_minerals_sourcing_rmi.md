---
title: Chuẩn hóa Dữ liệu Báo cáo ESG (GRI) & Truy xuất Nguồn cung Khoáng sản (RMI)
domain: global
applies_to: [cleaning, data_dictionary, star_schema, eda, reporting]
datasets: [esg_gri_disclosures, rmi_supply_chain_due_diligence]
tags: [esg, gri, materiality, rmi, rmap, sustainability, environmental, social, governance, supply_chain]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Phạm vi Báo cáo Bền vững theo Chuẩn GRI (Global Reporting Initiative)
Tài liệu này áp dụng cho các tập dữ liệu công bố phát triển bền vững (`esg_gri_disclosures`) của doanh nghiệp theo khung **Global Reporting Initiative (GRI)**—hệ thống tiêu chuẩn tự nguyện tập trung vào các chủ đề trọng yếu xã hội (`material topics`) tác động đến các bên liên quan (`stakeholders`) trên ba trụ cột: **Môi trường (Environmental)**, **Xã hội (Social)** và **Quản trị (Governance)**, kết hợp liên kết với các Mục tiêu Phát triển Bền vững Liên Hợp Quốc (**UN SDGs**).

### 1.2 Phạm vi Truy xuất Chuỗi cung ứng Khoáng sản Có trách nhiệm (RMI / RMAP)
Tài liệu bao phủ dữ liệu thẩm định chuỗi cung ứng khoáng sản (`rmi_supply_chain_due_diligence`) theo sáng kiến **Responsible Minerals Initiative (RMI)** và chương trình chứng nhận **Responsible Minerals Assurance Process (RMAP)**. Phạm vi áp dụng cho các nhà luyện kim, tinh luyện (smelters/refiners) và doanh nghiệp thu mua nguyên liệu thô (thiếc, đồng, vàng...) nhằm bảo đảm tính minh bạch và tuân thủ tìm nguồn cung không đến từ khu vực xung đột hoặc rủi ro cao (**CAHRAs**).

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Cấu trúc dữ liệu Công bố Chủ đề Trọng yếu theo Chuẩn GRI
Các trường dữ liệu dùng để quản lý danh mục chỉ tiêu công bố theo hai tầng Tiêu chuẩn Phổ quát (`Universal Standards`) và Tiêu chuẩn Theo chủ đề (`Topic-specific Standards`):

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `esg_pillar` | Text | Trụ cột ESG của chỉ tiêu báo cáo | `Economic`, `Environmental`, `Social`, `Governance` |
| `gri_standard_type` | Text | Phân loại nhóm tiêu chuẩn GRI | `Universal` (Foundation, General Disclosures, Management Approach) hoặc `Topic-Specific` |
| `material_topic_name` | Text | Tên chủ đề trọng yếu được công bố | Vd: `Water and Effluents`, `Emissions`, `Energy`, `OHS`, `Anti-corruption`, `Customer Privacy` |
| `reporting_option` | Text | Mức độ tuân thủ báo cáo GRI của tổ chức | Miền giá trị chuẩn: `Core` hoặc `Comprehensive` |
| `water_stress_area_flag` | True/False | Cờ xác định hoạt động khai thác nước tại vùng thiếu nước | `True` / `False` (áp dụng cho chủ đề `Water and Effluents`) |
| `disclosure_value` | Decimal Number | Giá trị định lượng thực tế của chỉ tiêu công bố | Số thực kèm đơn vị đo chuẩn hóa theo từng chủ đề |
| `un_sdg_alignment` | Text | Mục tiêu UN SDG tương ứng với chỉ tiêu công bố | Mã mục tiêu SDG liên kết |
| `accountable_owner` | Text | Cá nhân/đơn vị chịu trách nhiệm tổng hợp và giải trình | Bắt buộc xác định rõ để bảo đảm trách nhiệm giải trình |

### 2.2 Cấu trúc dữ liệu Thành viên & Kiểm toán Chuỗi cung ứng RMI / RMAP
Các trường dữ liệu theo dõi tuân thủ thẩm định 5 bước chuỗi cung ứng và chứng nhận RMAP:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `rmi_member_type` | Text | Hạng mục thành viên tham gia RMI | `Partner Members`, `Upstream Members`, `Association Members`, `Partners`, `Vendor Members` |
| `mineral_sector` | Text | Nhóm khoáng sản trong chuỗi cung ứng | Vd: `Tin`, `Copper`, `Gold` |
| `smelter_refiner_id` | Text | Mã định danh nhà máy luyện kim / tinh luyện | Chuỗi duy nhất trong hệ thống truy xuất |
| `rmap_certified_flag` | True/False | Trạng thái đạt chứng nhận kiểm toán độc lập RMAP | `True` / `False` |
| `third_party_audit_status` | Text | Kết quả kiểm toán độc lập bên thứ ba (Bước 4) | `Passed`, `In Progress`, `Non-Compliant`, `Not Audited` |
| `public_dd_report_flag` | True/False | Đã công khai báo cáo chính sách & thực hành thẩm định (Bước 5) | `True` / `False` |

## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)

### 3.1 Quy tắc kiểm soát Toàn vẹn Dữ liệu và Xử lý Null
Trước khi xuất bản báo cáo ESG tự nguyện, tổ chức phải xác định rõ nguồn thu thập, tần suất công bố, đơn vị chịu trách nhiệm và cơ chế bảo đảm tính toàn vẹn dữ liệu (`data integrity`).
- **Xử lý Null theo mức độ trọng yếu (Materiality):** Nếu một chỉ tiêu nằm trong danh sách `material_topics` đã xác định nhưng bị thiếu giá trị `disclosure_value`, tuyệt đối **không tự ý điền bù bằng giá trị trung bình (`impute_mean`)** vì sẽ làm sai lệch báo cáo bền vững và vi phạm minh bạch với các bên liên quan. Thay vào đó, áp dụng `tag_attention = "Missing_Material_Disclosure"` để bổ sung giải trình hoặc yêu cầu đơn vị chịu trách nhiệm cập nhật.
- **Kiểm tra điều kiện hợp lệ thành viên RMI:** Tài liệu quy định `Vendor Members` không đủ điều kiện tham gia RMI thông qua nhóm `Association Members`; bất kỳ bản ghi nào vi phạm quy tắc quan hệ này cần gắn cờ lỗi dữ liệu (`Invalid_Membership_Path`).

### 3.2 Ngoại lai bản chất nghiệp vụ vs Lỗi nhập liệu
- **Ngoại lai bản chất nghiệp vụ (Giữ nguyên + `Attention_Tag`):** Lượng khai thác nước tăng cao đột biến tại khu vực đang chịu áp lực thiếu nước (`water_stress_area_flag = True`), hoặc các nhà cung cấp thượng nguồn (`Upstream Members`) hoạt động tại khu vực rủi ro cao/xung đột (**CAHRAs**). Giữ nguyên dữ liệu và gắn cờ ưu tiên kiểm toán thực địa.
- **Lỗi nhập liệu / Phân loại:** Nhầm lẫn phân loại giữa tiêu chuẩn `Universal` và `Topic-Specific`, hoặc ghi nhận `reporting_option` nằm ngoài hai giá trị chuẩn (`Core`, `Comprehensive`). Áp dụng chuẩn hóa danh mục ánh xạ (Lookup mapping) và kiểm tra chéo với danh sách chủ đề GRI chính thức.

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Bộ chỉ số Độ phủ Công bố GRI & Tuân thủ Chuỗi cung ứng RMI
- **Tỷ lệ hoàn tất Công bố Trọng yếu (Material Disclosure Completion Rate):**
  $$\text{Completion Rate} = \frac{\text{Count of Disclosed Material Topics}}{\text{Total Identified Material Topics}} \times 100\%$$
- **Tỷ lệ nhà luyện kim đạt chứng nhận RMAP (RMAP Compliance Rate):**
  $$\text{RMAP Compliance Rate} = \frac{\text{Count of Certified Smelters/Refiners (RMAP = True)}}{\text{Total Active Smelters/Refiners in Supply Chain}} \times 100\%$$
- **Tỷ lệ kiểm toán độc lập bên thứ ba (Independent Audit Coverage):** Phần trăm điểm trọng yếu trong chuỗi cung ứng đã hoàn thành Bước 4 (Independent Third-Party Audit) và Bước 5 (Public Reporting on Due Diligence) của quy trình thẩm định.
- **DAX tham khảo cho RMAP Compliance Rate:**
  ```dax
  RMAP Compliance Rate =
  DIVIDE(
      CALCULATE(DISTINCTCOUNT(FactSupplyChainAudit[smelter_refiner_id]), FactSupplyChainAudit[rmap_certified_flag] = TRUE()),
      DISTINCTCOUNT(FactSupplyChainAudit[smelter_refiner_id]),
      0
  )
  ```

### 4.2 Danh mục Chủ đề Cốt lõi theo 3 Trụ cột GRI cần theo dõi
Hệ thống báo cáo ESG phân loại các nhóm chỉ tiêu chính bắt buộc ánh xạ đúng trụ cột:
- **Kinh tế (Economic):** Hiệu quả kinh tế, Hiện diện thị trường, Tác động kinh tế gián tiếp, Thực hành mua sắm, Chống tham nhũng (`Anti-corruption`), Chống hành vi cạnh tranh không lành mạnh.
- **Môi trường (Environmental):** Nguyên vật liệu (`Materials`), Năng lượng (`Energy`), Nước và nước thải (`Water and Effluents`), Đa dạng sinh học (`Biodiversity`), Phát thải (`Emissions`), Chất thải (`Effluents and Waste`), Tuân thủ môi trường, Đánh giá môi trường nhà cung cấp.
- **Xã hội (Social):** Việc làm, Quan hệ lao động, An toàn sức khỏe nghề nghiệp (`OHS`), Đào tạo, Đa dạng & Cơ hội bình đẳng, Không phân biệt đối xử, Lao động trẻ em/cưỡng bức, Quyền con người, Cộng đồng địa phương, Quyền riêng tư khách hàng (`Customer Privacy`).

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Kiến trúc Star Schema cho Báo cáo ESG & Chuỗi cung ứng
- **Các bảng Fact:**
  - `FactESGDisclosures`: Hạt mịn theo kỳ báo cáo, đơn vị vận hành và chủ đề trọng yếu GRI (`disclosure_value`, trạng thái hoàn thành, `water_stress_area_flag`), nối `DimDate` qua `ReportingPeriodDateKey`.
  - `FactRMISupplyChainAudits`: Hạt mịn theo đợt kiểm toán và `smelter_refiner_id` (`rmap_certified_flag`, `third_party_audit_status`, `public_dd_report_flag`), nối `DimDate` qua `AuditDateKey`.
- **Các bảng Dim đặc thù:**
  - `DimGRITopic`: Lưu `esg_pillar`, `gri_standard_type`, `material_topic_name`, `reporting_option`, `un_sdg_alignment`.
  - `DimSupplierSmelter`: Lưu `smelter_refiner_id`, `rmi_member_type`, `mineral_sector`, mức độ rủi ro địa lý (CAHRAs).
  - `DimOrganizationUnit`: Cơ cấu đơn vị kinh doanh và `accountable_owner` phụ trách tổng hợp dữ liệu.

### 5.2 Góc nhìn EDA ưu tiên cho AI Data Analyst Agent
1. **Bản đồ Trọng yếu & Độ phủ Công bố GRI:** Biểu đồ Stacked Bar phân rã tỷ lệ hoàn tất công bố theo 4 nhóm (`Economic`, `Environmental`, `Social`, `Governance`) và so sánh phạm vi `Core` vs `Comprehensive`.
2. **Giám sát Rủi ro Nguồn cung Khoáng sản:** Biểu đồ theo dõi tỷ lệ đạt chuẩn `RMAP` phân theo từng nhóm khoáng sản (`Tin`, `Copper`, `Gold`) và loại thành viên (`Partner`, `Upstream`, `Vendor`).
3. **Phân tích Tác động Môi trường theo Khu vực Nhạy cảm:** So sánh cường độ sử dụng nước tại khu vực `water_stress_area_flag = True` so với khu vực thông thường qua nhiều kỳ báo cáo.