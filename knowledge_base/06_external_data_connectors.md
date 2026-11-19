---
title: Hướng dẫn Kết nối Dữ liệu ngoài CSV (PostgreSQL, SQL Server, Google Sheets) & Xuất báo cáo Word
domain: global
applies_to: [connectors, reporting]
datasets: [all]
tags: [postgresql, sqlserver, google_sheets, docx, connectors]
---

# Hướng dẫn Kết nối Dữ liệu ngoài CSV (PostgreSQL, SQL Server, Google Sheets) & Xuất báo cáo Word (.docx)

## 1. Kết nối cơ sở dữ liệu quan hệ (PostgreSQL & SQL Server)
- **PostgreSQL (`load_postgres_data`)**:
  - Hỗ trợ chuỗi kết nối chuẩn `postgresql://user:password@host:5432/dbname` (tự động ánh xạ sang driver `pg8000` thuần Python).
  - Nếu người dùng không truyền `connection_url`, công cụ sẽ dùng mặc định biến `POSTGRES_URL` trong `.env`.
  - Hỗ trợ truyền tên bảng (`public.orders`) hoặc câu lệnh `SELECT` / `WITH` chỉ đọc.
- **SQL Server (`load_sqlserver_data`)**:
  - Hỗ trợ chuỗi SQLAlchemy `mssql+pyodbc://user:password@host:1433/dbname?driver=ODBC+Driver+17+for+SQL+Server` hoặc chuỗi ODBC thô (`DRIVER={ODBC Driver 17 for SQL Server};SERVER=...;DATABASE=...;Trusted_Connection=yes;`).
  - Nếu không truyền `connection_url`, dùng mặc định biến `SQLSERVER_URL` trong `.env`.
- **Khám phá danh sách bảng (`list_external_db_tables`)**:
  - Trước khi kéo dữ liệu từ PostgreSQL hoặc SQL Server nếu chưa rõ tên bảng, hãy gọi `list_external_db_tables` để xem danh sách bảng/view khả dụng.

## 2. Kết nối Google Sheets (`load_google_sheet_data`)
- **Trang tính chia sẻ công khai (Anyone with the link - Viewer)**: Chỉ cần dán trực tiếp URL Google Sheets (`https://docs.google.com/spreadsheets/d/<ID>/edit#gid=<GID>`) hoặc Sheet ID, không cần file credentials.
- **Trang tính nội bộ (Private)**: Cấu hình `GOOGLE_SERVICE_ACCOUNT_FILE` trỏ tới file JSON Service Account trong `.env` và chia sẻ Google Sheet cho địa chỉ email của Service Account đó.

## 3. Quy chuẩn sau khi nạp dữ liệu ngoài CSV
- Dữ liệu kéo về từ PostgreSQL / SQL Server / Google Sheets sẽ được lưu thành snapshot CSV trong phiên làm việc và đăng ký vào DuckDB (`raw_data`).
- Sau đó AI Agent tiếp tục quy trình chuẩn như với CSV: `profile_dataset` -> `clean_dataset` -> `generate_data_dictionary` -> `classify_feature_groups` -> `build_star_schema_model` (bắt buộc có `DimDate`) -> `generate_standard_eda_charts` -> `export_complete_report`.

## 4. Xuất báo cáo đa định dạng (bao gồm Word `.docx`)
Công cụ `export_complete_report` xuất đồng thời 4 định dạng:
1. **`report.docx`** (Microsoft Word): Trình bày chuyên nghiệp chuẩn báo cáo lãnh đạo, có đầy đủ bảng biểu định dạng màu Power BI và nhúng trực tiếp các hình ảnh biểu đồ EDA kèm insights.
2. **`report.html`**: Báo cáo web tự chứa (base64 PNG).
3. **`report.md`**: Báo cáo Markdown.
4. **`powerbi_data_model_docs.xlsx`**: File Excel chứa các sheet Data Dictionary, Model Relationship, Feature Groups, DimDate, Cleaning Log và EDA Describe.
