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
6. **Xuất Báo cáo hoàn chỉnh**: `report.docx` (Microsoft Word định dạng chuẩn Power BI, nhúng sẵn 5 biểu đồ EDA + insights), `report.html` (nhúng sẵn hình biểu đồ base64), `report.md`, và `powerbi_data_model_docs.xlsx`.
7. **Kết nối dữ liệu đa nguồn ngoài CSV**:
   - **PostgreSQL** (`pg8000` + `SQLAlchemy`), **Microsoft SQL Server** (`pyodbc` + `SQLAlchemy`), và **Google Sheets** (link công khai hoặc private qua Service Account JSON).
   - Hỗ trợ nạp trực tiếp trong Web App, qua CLI (`run-postgres`, `run-sqlserver`, `run-gsheet`), cho AI Agent tự kéo qua LangChain Tools, và tự động kéo mỗi sáng qua `data/morning_sources.json`.
8. **SQL (DuckDB) + Python Sandbox + RAG Knowledge Base + Persistent Memory**:
   - Truy vấn SQL trực tiếp trên dữ liệu gốc, dữ liệu sạch và toàn bộ bảng `Dim*`/`Fact*`.
   - Kho tri thức **RAG** (`knowledge_base/`) hướng dẫn Agent luôn tuân thủ chuẩn Power BI, DimDate, Cleaning, EDA và kết nối nguồn ngoài.
   - Lưu **lịch sử chat (SQLite + LangGraph Checkpointer)** và **bộ nhớ dài hạn** qua nhiều phiên làm việc.
9. **Tự động chạy mỗi sáng**: Quét thư mục cố định `data/inbox/` và các nguồn DB/Google Sheets cấu hình trong `data/morning_sources.json` theo lịch sáng (`APScheduler` hoặc `Windows Task Scheduler`).

---

## Kiến trúc Phân vai LLM & Công cụ (Tools)

| Thành phần | Model / Công nghệ | Vai trò cụ thể |
|---|---|---|
| **Fast / Orchestrator LLM** | `GEMINI_FAST_MODEL` (mặc định `gemini-4-hydrogen`, tùy chỉnh qua `.env`) | Điều phối ReAct Agent, gọi tool, sinh câu lệnh SQL DuckDB, hỏi đáp nhanh, tra cứu RAG |
| **Pro / Reasoning LLM** | `GEMINI_PRO_MODEL` (mặc định `gemini-4-neon`, tùy chỉnh qua `.env`) | Viết mô tả Data Dictionary nghiệp vụ, phân nhóm cột ngữ nghĩa, thiết kế Star Schema Dim-Fact, tổng hợp Executive Insights |
| **RAG Knowledge Base** | LangChain `InMemoryVectorStore` (lưu đĩa) + `GoogleGenerativeAIEmbeddings` (fallback offline) | Cung cấp quy chuẩn Power BI, DimDate, Cleaning, EDA cho Agent qua tool `search_knowledge_base` |
| **Chat History & Memory** | LangGraph `SqliteSaver` + `SQLite` (`data/memory/`) | Ghi nhớ toàn bộ lịch sử từng cuộc trò chuyện và các quy ước người dùng dạy qua nhiều phiên |
| **SQL & Python Tools** | `DuckDB` + `Python/Pandas/Matplotlib/Seaborn` Sandbox | Truy vấn phân tích, kiểm chứng JOIN Star Schema và vẽ biểu đồ tùy chỉnh |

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

### 5. (Tùy chọn) Đăng ký Windows Task Scheduler tự chạy mỗi sáng
```powershell
.\scripts\register_windows_task.ps1 -Time "07:00"
```
Mỗi sáng bạn chỉ cần thả file `.csv` vào `data/inbox/`, hệ thống sẽ tự xử lý, chuyển file đã chạy sang `data/processed/`, và lưu toàn bộ báo cáo + bảng Dim-Fact vào `data/outputs/`.
