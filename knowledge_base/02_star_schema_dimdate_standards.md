---
title: Quy chuẩn Thiết kế Star Schema (Dim - Fact), DimDate & Model Relationship
domain: global
applies_to: [star_schema, data_modeling]
datasets: [all]
tags: [star_schema, dimdate, dim, fact, model_relationship, powerbi]
---

# Quy chuẩn Thiết kế Star Schema (Dim - Fact), DimDate & Model Relationship cho Power BI

## 1. Bảng DimDate bắt buộc
Mọi mô hình Dim-Fact đều **BẮT BUỘC** phải sinh bảng `DimDate` phủ liên tục từ ngày nhỏ nhất đến ngày lớn nhất trong dữ liệu (khuyến nghị phủ trọn năm dương lịch `01-01` đến `12-31` để dùng Time Intelligence trong DAX như `TOTALYTD`, `SAMEPERIODLASTYEAR`).

### Cấu trúc chính xác của `DimDate`:
| Tên cột | Định dạng / Ví dụ | Kiểu Power BI | Ghi chú |
|---|---|---|---|
| `Date` | `YYYY-MM-DD` (vd: `2026-01-15`) | `Date` | Khóa chính (One-side key), duy nhất, không có khoảng trống ngày |
| `Year` | `2026` | `Whole Number` | Năm dương lịch |
| `Quarter` | `Q1`, `Q2`, `Q3`, `Q4` | `Text` | Quý trong năm |
| `MonthNo` | `1` đến `12` | `Whole Number` | Số thứ tự tháng (dùng để Sort by Column cho `MonthName`) |
| `MonthName` | `Jan`, `Feb`, ..., `Dec` hoặc `January`... | `Text` | Tên tháng, cấu hình Sort by `MonthNo` |
| `YearMonth` | `YYYY-MM` (vd: `2026-01`) | `Text` | Nhãn trục thời gian theo tháng |
| `YearMonthSort` | `YYYYMM` (vd: `202601`) | `Whole Number` | Dùng làm Sort by Column cho `YearMonth` trong Power BI |
| `DayofWeek` | 3 ký tự đầu: `Mon`, `Tue`, `Wed`, `Thu`, `Fri`, `Sat`, `Sun` | `Text` | Thứ trong tuần viết tắt 3 ký tự |

## 2. Nguyên tắc thiết kế Dimension & Fact
- **Bảng Fact (`Fact<NghiệpVụ>`)**:
  - Chứa các chỉ số định lượng (Measures: doanh thu, số lượng, thời gian xử lý, chi phí, điểm hài lòng...).
  - Chứa các khóa ngoại (`...Key` kiểu `Whole Number`, và cột ngày `...Date` kiểu `Date` nối tới `DimDate`).
  - Không để các thuộc tính mô tả văn bản dài lặp lại trong bảng Fact.
- **Bảng Dimension (`Dim<ĐốiTượng>`)**:
  - Gom các cột thuộc tính có liên hệ nghiệp vụ chặt chẽ thành từng bảng Dim hợp lý (ví dụ: `DimProduct`, `DimCustomerProfile`, `DimIssue`, `DimSupportRoute`, `DimLocation`, `DimEmployee`).
  - Mỗi bảng Dim có 1 **Surrogate Key** kiểu `Whole Number` tăng dần từ 1 (`ProductKey`, `ProfileKey`, `IssueKey`, `RouteKey`...).
  - Tránh tách quá vụn thành quá nhiều bảng Dim 1 cột; có thể gom các thuộc tính phân khúc nhỏ (ví dụ Channel + Path thành `DimSupportRoute` để mô hình gọn nhẹ).

## 3. Bảng cấu trúc Model Relationship bắt buộc
Phải xuất đầy đủ 7 cột sau:
1. `Dimension` (tên bảng Dim, vd: `DimDate`, `DimProduct`)
2. `One-side key` (khóa chính bên Dim, vd: `Date`, `ProductKey`)
3. `Fact` (tên bảng Fact, vd: `FactSupportTickets`)
4. `Many-side key` (khóa ngoại bên Fact, vd: `CreatedDate`, `ProductKey`)
5. `Cardinality` (luôn ưu tiên `1 → *`)
6. `Status / direction` (mặc định `Active; Single`; nếu có nhiều cột ngày nối `DimDate` thì 1 quan hệ `Active; Single`, các cột ngày phụ là `Inactive; Single` dùng với `USERELATIONSHIP`)
7. `Setup notes` (vd: `Date; mark DimDate as date table`, `Whole number`, hoặc ghi chú giải thích logic gom bảng)
