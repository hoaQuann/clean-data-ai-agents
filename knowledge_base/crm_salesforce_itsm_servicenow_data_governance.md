---
title: Chuẩn hóa Dữ liệu CRM (Salesforce), ITSM (ServiceNow) & Quản trị Chất lượng Dữ liệu
domain: customer_support
applies_to: [cleaning, data_dictionary, star_schema, eda, sql, reporting]
datasets: [salesforce_cases_entitlements, salesforce_leads_opportunities, servicenow_incidents, servicenow_catalog_tasks]
tags: [salesforce, servicenow, crm, itsm, incident, case_milestone, data_governance, mdm, deduplication, index_selectivity]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Phạm vi Hệ thống CRM Dịch vụ Khách hàng & ITSM
Tài liệu này áp dụng cho tập dữ liệu quản lý quan hệ khách hàng **Salesforce Service/Sales Cloud** (vòng đời từ `Lead` chuyển đổi sang `Account`, `Contact`, `Opportunity`, `Quote`, `Contract`, và quy trình hỗ trợ `Case`, `CaseHistory`, `CaseMilestone`, `Entitlement`, `ServiceContract`) và dữ liệu vận hành sự cố CNTT **ServiceNow ITSM** (`incident`, `interaction_log`, `sc_req_item` / RITM, `sc_task` / SCTASK). Mục tiêu là chuẩn hóa mô hình dữ liệu quan hệ, kiểm soát chất lượng dữ liệu trùng lặp và tối ưu hóa truy vấn/báo cáo quy mô lớn (LDV).

### 1.2 Khung Quản trị Dữ liệu (Data Governance), Stewardship & MDM
Hoạt động phân tích dữ liệu CRM/ITSM tuân thủ 3 tầng quản trị cốt lõi từ tài liệu:
- **Data Governance:** Quy trình bảo đảm tính khả dụng, chất lượng và tuân thủ chính sách của tài sản dữ liệu (quy định thu thập gì, bảo mật thế nào, ai có quyền CRUD, quy tắc chất lượng).
- **Data Stewardship:** Vai trò chiến thuật liên phòng ban theo dõi chất lượng dữ liệu, quy trình xử lý và bảo trì định kỳ.
- **Master Data Management (MDM):** Xây dựng một nguồn tham chiếu chuẩn duy nhất (Single Master Reference) cho dữ liệu trọng yếu dựa trên 3 trụ cột: Quản trị dữ liệu chủ (**Mastering Data**), Quản trị quan hệ (**Mastering Data Relationships**) và Quản trị sự kiện (**Mastering Events**).

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Thực thể cốt lõi CRM (Salesforce Service & Sales Model)
Các khóa liên kết và thuộc tính chính trích xuất trực tiếp từ lược đồ đối tượng Salesforce:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `CaseId` | Text | Mã định danh yêu cầu hỗ trợ khách hàng (`Case`) | Khóa chính liên kết `CaseHistory`, `CaseComment`, `CaseSolution`, `CaseMilestone` |
| `EntitlementId` | Text | Mã quyền lợi hỗ trợ gắn với tài khoản/hợp đồng | Liên kết `AccountId`, `ServiceContractId`, `AssetId`, `ContractLineItemId` |
| `StartDate` / `EndDate` | Date | Ngày hiệu lực bắt đầu và kết thúc của `ServiceContract` / `Entitlement` | Bắt buộc `EndDate >= StartDate` |
| `TargetDate` | Date/Time | Mốc thời gian mục tiêu hoàn thành SLA (`CaseMilestone`) | Dùng so sánh với thời điểm xử lý thực tế |
| `LeadId` | Text | Mã khách hàng tiềm năng (`Lead`) | Chứa các khóa chuyển đổi: `ConvertedAccountId`, `ConvertedContactId`, `ConvertedOpportunityId` |
| `OpportunityId` | Text | Mã cơ hội bán hàng (`Opportunity`) | Liên kết `AccountId`, `ContractId`, `Pricebook2Id`, `OwnerId`, `StageName` |
| `Status` / `StageName` | Text | Trạng thái xử lý Case, Lead, Contract hoặc giai đoạn Opportunity | Giá trị thuộc danh mục Picklist chuẩn (`CaseStatus`, `LeadStatus`) |

### 2.2 Bảng Sự cố và Yêu cầu Dịch vụ (ServiceNow ITSM)
Các cột tiêu chuẩn trong bảng `incident`, `sc_req_item` (RITM) và `sc_task` (SCTASK) của ServiceNow:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `Number` | Text | Mã định danh phiếu ghi nhận | Tiền tố chuẩn: `INC...` (Incident), `RITM...` (Requested Item), `SCTASK...` (Catalog Task) |
| `Opened` | Date/Time | Thời điểm mở phiếu sự cố | Định dạng `YYYY-MM-DD HH:MM:SS`, không Null |
| `Short_description` | Text | Mô tả ngắn gọn nội dung sự cố/yêu cầu | Chuỗi văn bản tóm tắt |
| `Caller` / `Opened_by` | Text | Người báo sự cố hoặc người khởi tạo yêu cầu | Tham chiếu bảng `sys_user` |
| `Priority` | Text | Mức độ ưu tiên xử lý sự cố | Thang mức ưu tiên (vd: `4 - Low`) kết hợp từ `Impact` (vd: `3 - Low`) |
| `State` | Text | Trạng thái hiện tại của phiếu | Vd: `Open`, `In Progress`, `Resolved`, `Closed` |
| `Active` | True/False | Cờ xác định phiếu đang còn hiệu lực xử lý | `true` / `false` (dùng lọc báo cáo tồn đọng) |
| `Assignment_group` | Text | Nhóm kỹ thuật được phân công xử lý | Vd: `Frontend IT team`, `Procurement` |
| `Assigned_to` | Text | Nhân sự cụ thể phụ trách phiếu | Có thể trống `(empty)` khi phiếu đang chờ nhận việc |
| `Actual_start` / `Actual_end` | Date/Time | Thời điểm bắt đầu và kết thúc thực tế của Catalog Task | `Actual_end >= Actual_start` khi hoàn tất |

## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)

### 3.1 Sáu thuộc tính Chất lượng Dữ liệu & Quy tắc Chống trùng lặp (Deduplication)
Quy trình làm sạch dữ liệu CRM/ITSM tuân thủ chuỗi **Standardize $\rightarrow$ Cleanse $\rightarrow$ Validate $\rightarrow$ Enrich $\rightarrow$ Dedupe**, kiểm định theo 6 thuộc tính: **Age** (độ cũ), **Completeness** (đầy đủ), **Accuracy** (chính xác), **Consistency** (nhất quán), **Duplication** (trùng lặp) và **Usage** (mức độ sử dụng).
- **6 cặp đối tượng bắt buộc quét trùng lặp:** (1) Accounts vs Accounts, (2) Contacts trong cùng Account, (3) Contacts giữa các Account khác nhau, (4) Leads vs Leads, (5) Leads vs Contacts, và (6) Đối tượng tùy chỉnh (Custom Objects).
- **Quy trình xóa dữ liệu an toàn 6 bước (Safe Data Deletion):** Không xóa cứng trực tiếp bản ghi nghi ngờ; phải thực hiện tuần tự: (1) Cô lập bản ghi nghi ngờ (`Isolate suspects`) $\rightarrow$ (2) Gắn cờ chờ loại bỏ & tô mã màu (`Flag & color code`) $\rightarrow$ (3) Ẩn bằng phân quyền bảo mật (`Hide with security`) $\rightarrow$ (4) Chờ khoảng $3$ tháng $\rightarrow$ (5) Sao lưu (`Backup`) $\rightarrow$ (6) Xóa chính thức (`Delete`).

### 3.2 Xử lý Null, Giới hạn Nền tảng và Chiến lược Lưu trữ (Archiving)
- **Xử lý Null nghiệp vụ:** Trong ServiceNow, `Assigned_to` để trống `(empty)` là trạng thái bình thường của phiếu mới mở đang chờ phân công (`Unassigned Queue`)—áp dụng `impute_unknown` thành `"Unassigned"` khi vẽ biểu đồ, tuyệt đối không `drop_rows`. Trường `Actual_start` và `Actual_end` Null khi `State = Open` là hợp lệ.
- **Ngoại lai giới hạn hệ thống (Platform Allocation Alerts):** Gắn `Attention_Tag` khi dữ liệu tiệm cận ngưỡng giới hạn kiến trúc để phòng ngừa lỗi vận hành hoặc suy giảm hiệu năng:
  - Quan hệ Master-Detail vượt ngưỡng $10,000$ bản ghi con (`child records`) gây nghẽn khóa dữ liệu (Data Skew).
  - Hàng đợi **Omni-Channel** vượt quá $10,000$ yêu cầu chờ định tuyến (bắt đầu suy giảm hiệu năng giám sát), giới hạn cứng là $200,000$ (Standard) / $300,000$ (Enhanced) hoặc $45,000$ mục/giờ.
  - Lượng phiếu **Web-to-Case** vượt $5,000$ phiếu/24 giờ (bản chuẩn) hoặc $55,500$ phiếu/24 giờ (bản mở rộng), hàng đợi chờ tối đa $50,000$ yêu cầu.
- **Lưu trữ dữ liệu lớn (LDV Archival):** Áp dụng lưu trữ tại chỗ (`In-place archiving` bằng cờ `record_archived_indicator` hoặc `BigObject`) hoặc lưu trữ bên ngoài (`External DWH`, Cloud, Flat file, Weekly Export).

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Ngưỡng Chọn lọc Chỉ mục Truy vấn (Force.com Index Selectivity Thresholds)
Khi thiết kế truy vấn SQL/SOQL trên bảng CRM khối lượng lớn (LDV), cần tuân thủ ngưỡng chọn lọc để bộ tối ưu hóa sử dụng được chỉ mục (Index) thay vì quét toàn bảng:
- **Standard Index:** Bộ lọc phải nhắm vào ít hơn $30\%$ của $1$ triệu bản ghi đầu tiên và $15\%$ cho phần bản ghi sau $1$ triệu đầu tiên, với trần tuyệt đối là $1,000,000$ bản ghi.
- **Custom Index:** Bộ lọc phải nhắm vào ít hơn $10\%$ của $1$ triệu bản ghi đầu tiên và $5\%$ cho phần bản ghi sau $1$ triệu đầu tiên, với trần tuyệt đối là $333,333$ bản ghi (đạt mốc từ tổng quy mô $\ge 5.6$ triệu bản ghi).
- **Phép toán kết hợp:** Phép `AND` cho phép ngưỡng gấp đôi từng bộ lọc đơn và phần giao nhỏ hơn ngưỡng chọn lọc; phép `OR` yêu cầu từng bộ lọc và tổng cộng phải nhỏ hơn ngưỡng chọn lọc.

### 4.2 Chỉ số Vận hành Phiếu Hỗ trợ (Ticket & Incident KPIs)
Dựa trên các thước đo vận hành sự cố và yêu cầu hỗ trợ trong tài liệu gốc:
- **Tỷ trọng phiếu theo phân loại / nhóm khách hàng:**
  $$\text{Category Ticket Share} = \frac{\text{Count of Tickets in Category } X}{\text{Total Tickets}} \times 100\%$$
  $$\text{Customer Group Ticket Share} = \frac{\text{Count of Tickets from Customer Group } Y}{\text{Total Tickets}} \times 100\%$$
- **Số lượng sự cố tồn đọng đang mở theo nhóm kỹ thuật (Weekly Active Incident Count):** Đếm bản ghi thỏa mãn `Active = true` theo từng `Assignment_group` (ví dụ báo cáo `Frontend_IT_team_weekly_incident_count`).
- **Tỷ lệ hoàn thành đúng mốc SLA (`CaseMilestone`):** Tỷ lệ bản ghi có thời điểm đóng phiếu $\le$ `TargetDate`.
- **Giới hạn dung lượng Thùng rác (Recycle Bin Capacity):**
  $$\text{Max Recycle Bin Records} = 25 \times \text{Storage Capacity (MB)}$$
  (Ví dụ: dung lượng $2,000\text{ MB}$ tương ứng tối đa $50,000$ bản ghi).

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Kiến trúc Star Schema cho CRM & ITSM
- **Các bảng Fact:**
  - `FactSupportCases`: Hạt mịn theo `CaseId` (Salesforce) hoặc `Number` (ServiceNow `incident`), chứa chỉ số thời gian xử lý, cờ `Active`, cờ đạt `TargetDate`, nối `DimDate` theo `OpenedDateKey` và `TargetDateKey`.
  - `FactSalesOpportunities`: Hạt mịn theo `OpportunityId`, theo dõi chuyển đổi từ `LeadId`, trạng thái `StageName`, liên kết `AccountId`, `ContractId`, `QuoteId`.
- **Các bảng Dim đặc thù:**
  - `DimAccountEntitlement`: Thông tin `AccountId`, `ServiceContractId`, `EntitlementId`, `AssetId`, phạm vi hỗ trợ (`StartDate`, `EndDate`).
  - `DimAssignmentGroup`: Nhóm xử lý (`Assignment_group`), nhân sự phụ trách (`Assigned_to`, `OwnerId`), và phân cấp vai trò (`Role Hierarchy`).
  - `DimTicketCategory`: Phân loại `Category`, `Priority`, `Impact`, `State`, đối thủ cạnh tranh (`OpportunityCompetitor`) và thẻ chủ đề (`Topics` — tối đa $100$ topics/bản ghi).
- **Xử lý quan hệ Nhiều–Nhiều (Many-to-Many):** Bắt buộc tạo bảng trung gian (**Junction Object**) với $2$ quan hệ Master-Detail hoặc Lookup (ví dụ liên kết nhiều `Contact` vào cùng `Shared Activities`, tối đa $50$ contacts với $1$ primary contact).

### 5.2 Định dạng Báo cáo Chuẩn & Góc nhìn EDA khuyến nghị
Lựa chọn đúng định dạng báo cáo theo nhu cầu phân tích dữ liệu CRM/ITSM:
- **Tabular Report:** Xuất danh sách phẳng đơn giản hoặc tổng cộng duy nhất (không dùng tạo biểu đồ/nhóm trừ khi giới hạn dòng).
- **Summary Report:** Nhóm theo dòng để tính tổng phụ (ví dụ: tổng hợp `Opportunities` theo `Stage` và `Owner`), làm nguồn cho Dashboard.
- **Matrix Report:** Nhóm đồng thời theo cả hàng và cột để đối chiếu đa chiều (ví dụ: số lượng `Incidents` theo Tháng $\times$ `Assignment_group` hoặc `Priority`).
- **Joined Report:** Kết hợp nhiều khối báo cáo từ các loại đối tượng khác nhau trong cùng một khung nhìn phân tích.