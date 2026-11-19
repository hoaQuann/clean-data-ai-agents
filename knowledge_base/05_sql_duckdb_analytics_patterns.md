---
title: Hướng dẫn sử dụng SQL (DuckDB) & Python kết hợp trong AI Data Analyst Agent
domain: global
applies_to: [sql, python, eda]
datasets: [all]
tags: [sql, duckdb, python, star_schema_join, analytics]
---

# Hướng dẫn sử dụng SQL (DuckDB) & Python kết hợp trong AI Data Analyst Agent

## 1. Khi nào dùng SQL (`run_sql_query`)?
- Kiểm tra nhanh chất lượng dữ liệu: đếm dòng, đếm null từng cột, tìm giá trị trùng lặp, phân bổ Top-N danh mục.
- Tổng hợp đa chiều (GROUP BY, HAVING, ROLLUP), tính tỷ trọng %, xếp hạng bằng Window Functions (`RANK()`, `LAG()`, `AVG() OVER()`).
- Kiểm chứng mô hình Star Schema sau khi sinh các bảng `Dim*` và `Fact*`: chạy `JOIN` giữa `Fact` và `DimDate` / các `Dim` khác để đảm bảo tổng chỉ số khớp 100% với dữ liệu cleaned gốc (referential integrity check).

## 2. Khi nào dùng Python (`run_python_analysis`)?
- Thực hiện kiểm định thống kê sâu (IQR, Z-score, skewness, correlation matrix, hypothesis tests).
- Vẽ biểu đồ trực quan nâng cao bằng `matplotlib` / `seaborn` theo yêu cầu tùy biến của người dùng.
- Biến đổi dữ liệu phức tạp (regex, parsing JSON/text, feature engineering).

## 3. Nguyên tắc chọn công cụ cho AI Agent
1. Trước khi thiết kế Data Dictionary, Dim-Fact hoặc làm sạch dữ liệu -> **Luôn gọi `search_knowledge_base`** để đọc đúng quy chuẩn.
2. Khi nhận file CSV mới -> Gọi `profile_dataset` trước để có `.info()`, `.describe()`, `.describe('O')`, null và outliers.
3. Khi cần làm sạch -> Gọi `clean_dataset`.
4. Khi cần thiết kế Power BI Data Model -> Gọi `build_star_schema` (tự động tạo `DimDate` chuẩn 8 cột, các bảng `Dim`/`Fact`, và bảng `Model Relationship`).
5. Khi cần vẽ bộ 5 biểu đồ EDA chuẩn -> Gọi `generate_eda_charts`.
6. Khi cần trả lời câu hỏi phân tích cụ thể từ người dùng -> Kết hợp `run_sql_query` (DuckDB) và/hoặc `run_python_analysis`.
7. Khi xuất báo cáo hoàn chỉnh -> Gọi `export_analysis_report` để sinh Markdown, HTML nhúng biểu đồ, và Excel Power BI Documentation.
8. Khi người dùng đưa ra quy ước nghiệp vụ mới -> Gọi `save_user_memory` để ghi nhớ cho các phiên trò chuyện sau.
