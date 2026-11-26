# 📊 AI Data Analyst & Power BI Modeling Agent

Hệ thống **AI Agent đa công cụ** xây dựng bằng **LangChain + LangGraph + Google Gemini**, tự động hóa quy trình:
1. **Làm sạch dữ liệu (Data Cleaning)**: kiểm tra & xử lý null, null giả (`N/A`, `-`, `""`), trùng lặp, chuẩn hóa ngày tháng (`YYYY-MM-DD`), phát hiện ngoại lai (**IQR & Z-Score**).
2. **Profiling & Phân nhóm cột EDA**: chạy `.info()`, `.describe()`, `.describe(include='O')` của Python và gom nhóm cột theo ngữ nghĩa nghiệp vụ để dễ phân tích.
3. **Data Dictionary chuẩn Power BI**: xuất đúng 4 cột (`Tên cột - Column Name`, `Kiểu dữ liệu (Power BI) - Data Type`, `Mô tả - Description`, `Ghi chú / Quy ước - Encoding / Notes`).
4. **Thiết kế Star Schema (Dim - Fact) & Model Relationship**:
   - **Bắt buộc tạo `DimDate`** đủ 8 trường: `Date (YYYY-MM-DD)`, `Year`, `Quarter`, `MonthNo`, `MonthName`, `YearMonth (YYYY-MM)`, `YearMonthSort (YYYYMM)`, `DayofWeek (Mon, Tue, ...)`.
   - Tự động gom cột thuộc tính thành các bảng `Dim*` (với Surrogate Key `Whole Number`) và bảng `Fact*`, xuất CSV sẵn sàng nạp Power BI.
   - Xuất bảng **Model Relationship** đủ 7 cột (`Dimension`, `One-side key`, `Fact`, `Many-side key`, `Cardinality`, `Status / direction`, `Setup notes`).
5. **EDA bằng Python (5 biểu đồ chuẩn)**:
   - Correlation Heatmap (biểu đồ nhiệt tương quan)
   - Bar Chart (so sánh phân bổ chỉ số theo feature)
   - Line Chart (biến động & xu hướng theo thời gian)
   - Boxplot (phát hiện ngoại lai - outliers)
   - Combo Bar + Line Chart (tương quan 2 chỉ số trên cùng 1 feature)
6. **Xuất Báo cáo hoàn chỉnh (Font `Adelaide`, đơn sắc tối giản sang trọng)**:
   - `report.docx` (Microsoft Word trình bày đơn sắc Editorial Monochrome, bullet vuông `▪`, nhúng sẵn 5 biểu đồ EDA + insights)
   - `report.html` (báo cáo web tự chứa, nhúng sẵn biểu đồ base64)
   - `report.md` & `powerbi_data_model_docs.xlsx` (Excel font `Adelaide` đơn sắc gồm Data Dictionary, Model Relationship, Feature Groups, DimDate, Cleaning Log, EDA Describe).
7. **Kết nối dữ liệu đa nguồn ngoài CSV**:
   - **PostgreSQL** (`pg8000` + `SQLAlchemy`), **Microsoft SQL Server** (`pyodbc` + `SQLAlchemy`), và **Google Sheets** (link công khai hoặc private qua Service Account JSON).
   - Hỗ trợ nạp trực tiếp trong Web App, qua CLI (`run-postgres`, `run-sqlserver`, `run-gsheet`), cho AI Agent tự kéo qua LangChain Tools, và tự động kéo mỗi sáng qua `data/morning_sources.json`.
8. **SQL (DuckDB) + Python Sandbox + RAG Knowledge Base + Persistent Memory**:
   - Truy vấn SQL trực tiếp trên dữ liệu gốc, dữ liệu sạch và toàn bộ bảng `Dim*`/`Fact*`.
   - Kho tri thức **RAG** (`knowledge_base/`) hướng dẫn Agent luôn tuân thủ chuẩn Power BI, DimDate, Cleaning, EDA và kết nối nguồn ngoài.
   - Lưu **lịch sử chat (SQLite + LangGraph Checkpointer)** và **bộ nhớ dài hạn** qua nhiều phiên làm việc.
9. **Tự động chạy mỗi sáng**: Quét thư mục cố định `data/inbox/` và các nguồn DB/Google Sheets cấu hình trong `data/morning_sources.json` theo lịch sáng (`APScheduler` hoặc `Windows Task Scheduler`).

---

## Kiến trúc Tổng thể 6 Lớp (Master Code-Based Blueprint)

Hệ thống được chuẩn hóa theo đủ **6 lớp tách biệt** để dễ mở rộng, thay đổi LLM, kết nối MCP/A2A và kiểm soát chất lượng:

| Lớp | Thành phần trong Project | Công nghệ & Vai trò |
|---|---|---|
| **Lớp 1: Giao diện & Kích hoạt** | `app.py`, `api/main.py`, `src/cli.py`, `src/scheduler/morning_runner.py` | Web App (Streamlit), **FastAPI (REST + SSE Streaming + Webhooks)**, CLI, Lịch sáng APScheduler / Windows Task Scheduler |
| **Lớp 2: Điều phối Đa tác nhân** | `src/graphs/analyst_workflow.py`, `src/agent/qa_critic.py`, `src/agent/orchestrator.py` | **LangGraph `StateGraph`** (`Boss Planner` → `Specialists` ↔ `QA Critic` giới hạn `max_retries=3`), **Human-in-the-Loop (HITL)** pause/duyệt clean, LangGraph ReAct Chat Agent |
| **Lớp 3: Lõi Suy luận & Đa phương thức** | `configs/models.yaml`, `src/core/llm_router.py`, `src/llm/factory.py` | Role-based Model Router (`boss`/`qa_critic` → `gemini-4-neon`, `worker`/`vision` → `gemini-4-hydrogen`), Auto-Fallback `503/429`, **Gemini Vision QA** kiểm tra ảnh biểu đồ |
| **Lớp 4: Bộ nhớ & Agentic Hybrid RAG** | `src/rag/knowledge_base.py`, `src/memory/store.py` | **Agentic Hybrid RAG** (Query Expansion + **Vector Search + BM25 RRF** + Reranking + Hard YAML/Domain Filter cho `.md/.txt/.docx/.pdf`), SQLite Short-term Checkpointer + Long-term Memory |
| **Lớp 5: Giao thức & Thực thi an toàn** | `src/protocols/mcp_server.py`, `src/protocols/a2a_server.py`, `src/analytics/python_sandbox.py`, `src/connectors/sources.py` | **MCP Server (`stdio`)**, **A2A Protocol (`/.well-known/agent.json` & JSON-RPC)**, **Python AST + Subprocess Timeout Sandbox**, DuckDB SQL, PostgreSQL / SQL Server / Google Sheets |
| **Lớp 6: Giám sát, An toàn & Đánh giá** | `src/core/guardrails.py`, `src/core/observability.py`, `evals/golden_eval_suite.py` | **Guardrails** (chống Prompt Injection, che PII Email/SĐT VN/CCCD, AST code guard, Token/Iteration Budget), **Observability JSONL Tracing**, **Golden Evaluation Suite (6 benchmarks)** |

---

### Lệnh bổ sung cho Kiến trúc 6 Lớp
```powershell
# Khởi chạy FastAPI Gateway (REST, SSE Streaming, Webhook, A2A AgentCard tại /.well-known/agent.json)
uv run analyst-agent serve-api --port 8000

# Khởi chạy MCP Server qua stdio (kết nối Claude Desktop / Cursor / Antigravity)
uv run analyst-agent serve-mcp

# Chạy bộ kiểm định tự động Golden Evaluation Suite cho toàn bộ 6 lớp
uv run analyst-agent run-evals
```

---

## Cài đặt & Chạy nhanh

### 1. Cài đặt dependencies bằng `uv`
```powershell
uv sync --extra dev
```

### 2. Cấu hình Google Gemini API Key & tên Model
Sao chép `.env.example` thành `.env` và điền `GOOGLE_API_KEY`:
```powershell
Copy-Item .env.example .env
```
Mở `.env` và cập nhật:
```env
GOOGLE_API_KEY=AIza...
GEMINI_FAST_MODEL=gemini-4-hydrogen   # Hoặc đổi sang mã model hiển thị từ lệnh list-models
GEMINI_PRO_MODEL=gemini-4-neon        # Hoặc đổi sang mã model hiển thị từ lệnh list-models
# Tự động chuyển sang model dự phòng khi model chính quá tải (503 UNAVAILABLE / 429)
GEMINI_FALLBACK_MODELS=gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash
MORNING_SCHEDULE_TIME=07:00
```
Kiểm tra danh sách model chính xác mà API key của bạn hỗ trợ:
```powershell
uv run analyst-agent list-models
```

### 3. Khởi chạy Web App (Streamlit — Khuyến nghị)
```powershell
uv run streamlit run app.py
```

### 4. Chạy qua CLI
```powershell
# Chạy trọn bộ pipeline trên dữ liệu mẫu (xuất .docx, .html, .md, .xlsx + Dim-Fact CSVs)
uv run analyst-agent run-pipeline sample_data/support_tickets_sample.csv

# Kéo trực tiếp từ PostgreSQL / SQL Server / Google Sheets
uv run analyst-agent run-postgres "public.orders" --url "postgresql://user:pass@localhost:5432/mydb" --name orders
uv run analyst-agent run-sqlserver "dbo.SupportTickets" --url "mssql+pyodbc://user:pass@localhost:1433/mydb?driver=ODBC+Driver+17+for+SQL+Server" --name tickets
uv run analyst-agent run-gsheet "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit#gid=0" --name gsheet_sales

# Chat tương tác với Agent (có lưu lịch sử)
uv run analyst-agent chat --csv sample_data/support_tickets_sample.csv

# Xử lý ngay tất cả CSV đang chờ trong data/inbox/
uv run analyst-agent run-morning

# Khởi chạy lịch tự động quét data/inbox/ mỗi sáng lúc 07:00
uv run analyst-agent start-scheduler --time 07:00
```

---

## Hướng dẫn thiết lập chạy tự động mỗi sáng (CSV, Google Sheets, PostgreSQL, SQL Server)

Để hệ thống tự động chạy trọn bộ (**Clean → Profiling → Data Dictionary → Star Schema có `DimDate` → 5 biểu đồ EDA → Xuất `.docx`, `.html`, `.md`, `.xlsx`**) vào mỗi sáng, thực hiện theo **3 bước** sau:

### Bước 1: Đặt nguồn dữ liệu đúng vị trí

#### Cách 1 — Tự động xử lý file CSV
- Chép hoặc thả **1 hoặc nhiều file `.csv`** vào thư mục cố định:
  ```text
  data/inbox/
  ```
- Sau khi chạy xong, hệ thống tự động chuyển file CSV gốc sang `data/processed/` (kèm ngày giờ) để hôm sau không bị chạy trùng.

#### Cách 2 — Tự động kéo từ Google Sheets / PostgreSQL / SQL Server
1. Sao chép file mẫu `data/morning_sources.example.json` thành `data/morning_sources.json`:
   ```powershell
   Copy-Item data/morning_sources.example.json data/morning_sources.json
   ```
2. Mở `data/morning_sources.json`, bật `"enabled": true` ở những nguồn muốn tự động kéo mỗi sáng:
   ```json
   {
     "sources": [
       {
         "enabled": true,
         "name": "daily_gsheet_sales",
         "type": "gsheet",
         "sheet_url_or_id": "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit#gid=0",
         "worksheet_name": ""
       },
       {
         "enabled": true,
         "name": "daily_postgres_orders",
         "type": "postgres",
         "connection_url": "postgresql://user:password@localhost:5432/ten_database",
         "table_or_query": "SELECT * FROM public.orders WHERE order_date >= CURRENT_DATE - INTERVAL '30 days'"
       },
       {
         "enabled": true,
         "name": "daily_sqlserver_tickets",
         "type": "sqlserver",
         "connection_url": "mssql+pyodbc://user:password@localhost:1433/ten_database?driver=ODBC+Driver+17+for+SQL+Server",
         "table_or_query": "dbo.SupportTickets"
       }
     ]
   }
   ```

**Lưu ý cấu hình từng nguồn:**
- **Google Sheets**:
  - *Link chia sẻ công khai* (**Anyone with the link → Viewer**): chỉ cần dán nguyên URL vào `sheet_url_or_id` (điền tên tab vào `worksheet_name`, hoặc để trống `""` để lấy theo `gid` trong link).
  - *Google Sheet nội bộ (Private)*: cấu hình đường dẫn file JSON Service Account vào biến `GOOGLE_SERVICE_ACCOUNT_FILE` trong `.env` và chia sẻ quyền *Viewer* cho email của Service Account.
- **PostgreSQL & SQL Server**:
  - Có thể điền trực tiếp `connection_url` trong `data/morning_sources.json`, **hoặc để trống `""`** rồi lưu chuỗi kết nối bảo mật trong `.env` (`POSTGRES_URL`, `SQLSERVER_URL`).
  - Với SQL Server dùng Windows Authentication (không cần mật khẩu), dùng chuỗi ODBC:
    ```text
    DRIVER={ODBC Driver 17 for SQL Server};SERVER=TEN_MAY\SQLEXPRESS;DATABASE=TenDB;Trusted_Connection=yes;TrustServerCertificate=yes;
    ```
  - Trường `table_or_query` hỗ trợ cả **tên bảng** (`public.orders`, `dbo.SupportTickets`) lẫn **câu lệnh `SELECT` / `WITH`** chỉ đọc.
- Bạn có thể kết hợp **đồng thời cả CSV trong `data/inbox/` và các nguồn trong `data/morning_sources.json`**.

### Bước 2: Bật lịch tự chạy mỗi sáng (Chọn 1 trong 2 cách)

#### Cách A — Windows Task Scheduler (Khuyên dùng, chạy ngầm không cần mở terminal)
Chạy 1 lần duy nhất trong PowerShell tại thư mục project:
```powershell
.\scripts\register_windows_task.ps1 -Time "07:00"
```
Windows sẽ tự kích hoạt `uv run analyst-agent run-morning` đúng `07:00` mỗi sáng. Muốn đổi giờ (ví dụ `08:30`), chỉ cần chạy lại lệnh với `-Time "08:30"`.

#### Cách B — Bộ lập lịch Python (`APScheduler`)
```powershell
uv run analyst-agent start-scheduler --time 07:00
```
*(Cần giữ cửa sổ PowerShell đang chạy).*

### Bước 3: Chạy thử ngay & Kiểm tra thư mục kết quả
- **Chạy test ngay không cần chờ đến sáng**:
  ```powershell
  uv run analyst-agent run-morning
  ```
  *(Hoặc mở Web App Streamlit → tab **Lịch quét buổi sáng & Kho tri thức RAG** → bấm **Chạy Morning Batch ngay bây giờ**).*
- **Nơi lưu kết quả sau mỗi lần chạy**:
  - Thư mục đầu ra: `data/outputs/<ten_nguon>_<YYYYMMDD_HHMMSS>/` gồm:
    - `report.docx` (Word font `Adelaide` đơn sắc, nhúng sẵn 5 biểu đồ EDA)
    - `report.html` & `report.md`
    - `powerbi_data_model_docs.xlsx`
    - `dim_fact/` (`DimDate.csv`, `Dim*.csv`, `Fact*.csv`, `Model_Relationship.csv`)
    - `charts/` (5 biểu đồ PNG)
  - Lịch sử mọi lần chạy tự động: `data/outputs/morning_runs_log.jsonl`.

---

## Hướng dẫn xây dựng Kho Tri Thức RAG & Câu lệnh AI chuẩn hóa mọi loại tài liệu

### 1. Các định dạng & cách tổ chức thư mục `knowledge_base/`
Kho tri thức RAG (`src/rag/knowledge_base.py`) hỗ trợ nạp trực tiếp **4 định dạng**: `.md`, `.txt`, `.docx` (đọc cả đoạn văn lẫn bảng biểu Word) và `.pdf`.

Bạn có **2 cách gắn nhãn phòng ban (`domain`)** để AI Agent lọc cứng chính xác, không bị lẫn quy ước giữa các phòng ban:
- **Cách 1 — Đặt vào thư mục con theo phòng ban** (đặc biệt tiện cho file `.docx` và `.pdf`):
  ```text
  knowledge_base/
  ├── 01_powerbi_data_types_and_dictionary.md   # domain: global (quy chuẩn chung)
  ├── hr/
  │   ├── chinh_sach_luong_thuong.pdf           # tự động gắn domain: hr
  │   └── quy_uoc_nhan_su.md                    # domain: hr
  ├── sales/
  │   └── dinh_nghia_kpi_doanh_thu.docx         # tự động gắn domain: sales
  └── finance/
      └── quy_tac_chi_phi_va_bien_loi_nhuan.md  # domain: finance
  ```
- **Cách 2 — Khai báo YAML Frontmatter ngay đầu file `.md` / `.txt`** (ưu tiên cao hơn tên thư mục):
  ```yaml
  ---
  title: Quy ước nghiệp vụ Dữ liệu Nhân sự (HR)
  domain: hr
  applies_to: [cleaning, data_dictionary, star_schema, eda, sql]
  datasets: [Employee, Payroll, Attendance]
  tags: [salary, age, attrition, kpi, attention_tag]
  ---
  ```

**Ý nghĩa các trường Metadata dùng để lọc cứng trong RAG:**
| Trường YAML | Giá trị mẫu | Vai trò khi AI Agent gọi `search_knowledge_base` |
|---|---|---|
| `title` | Tên tài liệu ngắn gọn | Gắn vào header từng chunk để LLM hiểu ngay bối cảnh |
| `domain` | `global`, `hr`, `sales`, `finance`, `operations`, `marketing`... | Lọc cứng theo phòng ban (mặc định luôn ghép thêm chuẩn chung `global`) |
| `applies_to` | `cleaning`, `data_dictionary`, `star_schema`, `eda`, `sql`, `connectors`, `reporting`, hoặc `all` | Lọc đúng tài liệu theo bước Agent đang làm (vd: khi clean chỉ lấy rule `cleaning`) |
| `datasets` | Tên bảng / file CSV thực tế (`Employee`, `FactOrders`) | Giúp LLM nhận diện ngay tài liệu khớp với dataset đang mở |
| `tags` | Danh sách tên cột & KPI quan trọng | Tăng độ chính xác truy xuất ngữ nghĩa |

> **Cập nhật sau khi thả file**: Chạy `uv run analyst-agent reindex-kb`, hoặc upload trực tiếp file `.md`/`.txt`/`.docx`/`.pdf` trong Web App Streamlit (**Tab 3 → 📤 Upload file tài liệu vào RAG**).

---

### 2. Quy chuẩn cấu trúc tài liệu để RAG tiếp thu tốt nhất
1. **Chia mục bằng `##` và `###` rõ ràng**: Bộ tách chunk cắt ưu tiên theo tiêu đề `##` / `###` với độ dài ~900 ký tự (overlap 150 ký tự). Mỗi mục nhỏ nên tập trung trọn vẹn **1 chủ đề** (300–800 ký tự) để không bị cắt đứt giữa chừng.
2. **Dùng đúng tên cột / tên bảng gốc** (bọc trong backtick `` `Salary` ``, `` `OrderDate` ``, `` `CSATScore` ``) thay vì nói chung chung.
3. **Tách rõ 5 phần nghiệp vụ**: (1) Phạm vi áp dụng → (2) Từ điển cột & kiểu Power BI → (3) Luật Cleaning / Ngoại lai bản chất vs Lỗi nhập liệu → (4) Công thức KPI & DAX → (5) Quy tắc Star Schema Dim-Fact.
4. **Không để đoạn văn dài lan man hay thuật ngữ mơ hồ**: Luôn viết theo dạng bảng hoặc gạch đầu dòng *"Điều kiện → Ý nghĩa → Hành động bắt buộc"*.

---

### 3. Câu lệnh AI (Master Prompt) chuyển BẤT KỲ file nào thành tài liệu RAG chuẩn

Khi bạn có bất kỳ tài liệu thô nào (**PDF chính sách, Word SOP, bảng quy định Excel, slide, ghi chú họp, quy trình phòng ban**), hãy **đính kèm file đó** cùng câu lệnh dưới đây vào Google Gemini / ChatGPT / Antigravity để AI tự động tách, phân tích và chuẩn hóa thành file `.md` tối ưu nhất cho kho tri thức RAG:

````markdown
Bạn là chuyên gia Kiến trúc Dữ liệu (Data Architect) & Kỹ sư RAG (Retrieval-Augmented Generation).
Hãy đọc kỹ tài liệu tôi đính kèm (có thể là PDF, Word, Excel, slide hoặc ghi chú thô) và chuyển đổi toàn bộ tri thức nghiệp vụ trong đó thành tài liệu chuẩn hóa định dạng **Markdown (.md) tối ưu cho hệ thống RAG của AI Data Analyst Agent**.

### YÊU CẦU BẮT BUỘC VỀ CẤU TRÚC ĐẦU RA:
1. **Mở đầu bằng khối YAML Frontmatter chính xác** (không thay đổi tên key):
   ```yaml
   ---
   title: <Tên tài liệu rõ ràng, ngắn gọn>
   domain: <Chọn 1 mã phòng ban viết thường không dấu: global | hr | sales | finance | operations | marketing | customer_support | logistics>
   applies_to: [<Chọn các tác vụ liên quan trong danh sách: cleaning, data_dictionary, star_schema, eda, sql, reporting, all>]
   datasets: [<Liệt kê tên bảng/file dữ liệu liên quan nếu có, hoặc để all>]
   tags: [<5-10 từ khóa/tên cột/KPI quan trọng viết thường>]
   ---
   ```
2. **Tối ưu kích thước đoạn cho RAG Chunking (~500–850 ký tự mỗi mục `##` / `###`)**:
   - Chia nhỏ nội dung bằng tiêu đề `##` và `###` rõ ràng, mỗi mục chỉ nói về 1 chủ đề độc lập, đủ ngữ cảnh tự thân (khi tách rời chunk ra khỏi bài vẫn hiểu trọn vẹn ý nghĩa).
   - Loại bỏ hoàn toàn lời chào, thông tin hành chính thừa, phần lặp lại không mang giá trị phân tích dữ liệu.
3. **Bắt buộc tổ chức thành các phần sau (chỉ giữ phần nào có dữ liệu trong tài liệu gốc, không tự bịa thêm)**:
   - `## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ`: Tài liệu này áp dụng cho loại dữ liệu/bảng nào, mục tiêu phân tích là gì.
   - `## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI`: Xuất bảng 4 cột (`Tên cột`, `Kiểu Power BI`, `Mô tả`, `Quy ước giá trị / Miền hợp lệ`). Giữ nguyên tên cột gốc nếu tài liệu có nêu.
   - `## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)`:
     - Liệt kê rõ cột nào có **ngoại lai bản chất nghiệp vụ** (giữ nguyên + gắn `Attention_Tag`, vd: lương cấp quản lý, đơn hàng VIP).
     - Liệt kê rõ cột nào có **ngưỡng vật lý / lỗi nhập liệu** (vd: tuổi hợp lệ 18–65, không được âm → lấy `abs()` hoặc thay Q2 Median).
     - Ghi rõ cách xử lý Null cho từng cột (`drop_rows`, `impute_mean`, `impute_median`, `impute_mode`, `impute_unknown`, hoặc `tag_attention`).
   - `## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá`: Trình bày rõ công thức toán học / logic SQL / DAX, đơn vị đo và ngưỡng phân loại (Low/Medium/High, đạt/vi phạm SLA...).
   - `## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị`: Đề xuất bảng Fact, các bảng Dim đặc thù của phòng ban, khóa nối với `DimDate`, và các góc nhìn / biểu đồ EDA quan trọng cần ưu tiên.
4. **Gợi ý đặt tên file & vị trí lưu**:
   - Ở cuối câu trả lời, đề xuất tên file `.md` chuẩn (vd: `knowledge_base/hr/07_hr_salary_and_attrition_rules.md`).
   - Nếu tài liệu gốc quá dài (> 3.000 từ hoặc phủ nhiều phòng ban khác nhau), hãy **tự động tách thành nhiều file `.md` riêng biệt theo từng chủ đề/phòng ban**, mỗi file đều có đủ YAML Frontmatter riêng.

Hãy xuất kết quả trực tiếp trong khối code Markdown để tôi có thể lưu thẳng vào thư mục `knowledge_base/`.
````

