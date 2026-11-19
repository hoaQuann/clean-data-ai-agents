---
title: Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI
domain: global
applies_to: [data_dictionary, profiling]
datasets: [all]
tags: [powerbi, data_type, data_dictionary, encoding, primary_key]
---

# Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

## 1. Cấu trúc bảng Data Dictionary bắt buộc
Mỗi bảng dữ liệu (raw hoặc cleaned) phải có một bảng Data Dictionary gồm đúng 4 cột sau:
1. **Tên cột - Column Name**: Tên chuẩn của cột trong dữ liệu.
2. **Kiểu dữ liệu (Power BI) - Data Type**: Phải sử dụng chính xác tên kiểu dữ liệu của Power BI Desktop.
3. **Mô tả - Description**: Giải thích ngắn gọn, rõ ràng ý nghĩa nghiệp vụ của cột bằng tiếng Việt.
4. **Ghi chú / Quy ước - Encoding / Notes**: Ghi rõ khóa chính/khóa ngoại, không được null/trùng lặp, miền giá trị dự kiến (vd: Male/Female, thang điểm 1–5, Low/Moderate/High), định dạng ngày (`YYYY-MM-DD`), hoặc lưu ý chuẩn hóa dữ liệu.

## 2. Bảng ánh xạ kiểu dữ liệu sang Power BI
| Nguồn dữ liệu / Pandas dtype | Kiểu dữ liệu Power BI chuẩn | Khi nào sử dụng |
|---|---|---|
| `int64`, `Int64`, số nguyên không có phần thập phân | `Whole Number` | ID dạng số, số lượng (quantity, count), năm, tháng, điểm số nguyên (1-5), surrogate keys (`...Key`). |
| `float64`, số thực có phần thập phân | `Decimal Number` | Tỷ lệ, điểm trung bình, chỉ số đo lường liên tục (duration, score, ratio). |
| Tiền tệ / tài chính cần độ chính xác 4 chữ số thập phân | `Fixed Decimal Number` | Doanh thu, giá bán, chi phí, lương, lợi nhuận (`Revenue`, `Cost`, `Price`, `Salary`). |
| `object`, `string`, `category` | `Text` | Tên, mã chuỗi (SKU, Email, TicketCode), phân loại (Category, Department, Gender, Channel). |
| Ngày không có giờ (`YYYY-MM-DD`) | `Date` | `Date`, `OrderDate`, `CreatedDate`, `DateHired`. |
| Ngày kèm giờ phút giây | `Date/Time` | `CreatedTimestamp`, `UpdatedAt`. Nếu dùng để nối với `DimDate`, cần tách thêm cột `Date` (`YYYY-MM-DD`). |
| `bool`, nhị phân True/False | `True/False` | Trạng thái đúng/sai (`Still_Employed`, `IsSLA_Breached`, `IsActive`). |

## 3. Quy ước ghi chú nghiệp vụ quan trọng
- **Khóa chính (Primary Key)**: Ghi rõ `Khóa chính (Primary Key). Tuyệt đối không được null hay trùng lặp.`
- **Cột phân loại (Categorical)**: Liệt kê các giá trị mẫu phổ biến và nhắc kiểm tra chuẩn hóa (ví dụ: `"HR"` vs `"Human Resources"`, viết hoa/thường, khoảng trắng thừa).
- **Cột ngày tháng**: Ghi rõ định dạng `YYYY-MM-DD` và lưu ý kiểm tra tính hợp lệ (ví dụ: ngày tạo không lớn hơn ngày hiện tại, ngày kết thúc >= ngày bắt đầu).
- **Cột chỉ số / thang đo**: Ghi rõ khoảng giá trị hợp lệ (min-max), đơn vị đo, và lưu ý ngoại lai (outliers).
