---
title: Quy chuẩn Thiết kế Star Schema, Mô hình Dữ liệu, DAX và Quản trị Metadata Power BI
domain: global
applies_to: [cleaning, data_dictionary, star_schema, sql]
datasets: [all, Internet Sales, Reseller Sales, Annual Sales and Margin Plan, Product, Sales Territory, Date]
tags: [star_schema, power_bi, dax, fact_table, dimension_table, grain, internet_sales, gross_margin, dmv_metadata, null_handling]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Mục tiêu kiến trúc dữ liệu & Đối tượng áp dụng
Tài liệu này quy chuẩn hóa quy trình thiết kế mô hình dữ liệu (Data Modeling), định nghĩa KPI bằng DAX, chuẩn hóa định dạng và quản trị metadata cho hệ thống phân tích trên Microsoft Power BI và SQL Data Warehouse. Các quy tắc áp dụng chung cho toàn doanh nghiệp (Global), lấy bộ dữ liệu bán hàng mẫu (Internet Sales, Reseller Sales, Annual Sales and Margin Plan) làm chuẩn tham chiếu triển khai. Mục tiêu là đảm bảo hiệu năng truy vấn, tính nhất quán của chỉ số tài chính và khả năng mở rộng lâu dài cho AI Data Analyst Agent.

### 1.2 Phân định quyền sở hữu Data Model & Cô lập Dataset
Trong quản trị dữ liệu Power BI, nhóm IT và Data Architect chịu trách nhiệm xây dựng, vận hành các mô hình phức tạp có dung lượng lớn, biến đổi dữ liệu nâng cao và phân quyền bảo mật cấp dòng (Row-Level Security - RLS). Nhóm nghiệp vụ chỉ nên xây dựng phiên bản thử nghiệm cho các mô hình nhỏ, đơn giản. Chỉ nên hợp nhất nhiều quy trình vào một dataset khi chúng liên quan chặt chẽ; với các nghiệp vụ độc lập (như Sales-Marketing và Inventory-Shipment), nên tách dataset riêng để giảm độ phức tạp và tối ưu quyền truy cập.

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Từ điển dữ liệu chuẩn cho Mô hình Bán hàng & Quan hệ
Bảng dưới đây chuẩn hóa tên cột gốc, kiểu dữ liệu Power BI và quy ước giá trị được trích xuất từ mô hình tham chiếu trong tài liệu nguồn:

| Tên cột | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `ProductKey` | Whole Number | Khóa đại diện (Surrogate Key) bảng sản phẩm | Duy nhất, không Null, khóa nối `1:*` |
| `ProductAlternateKey` | Text | Mã sản phẩm nghiệp vụ từ hệ thống nguồn | Chuỗi ký tự định danh sản phẩm |
| `EnglishProductName` | Text | Tên sản phẩm hiển thị trên báo cáo | Chuỗi văn bản, đổi bí danh `Product Name` |
| `EnglishProductSubcategoryName` | Text | Tên tiểu mục sản phẩm (`Product Subcategory`) | Không để Null; thay Null bằng `'Undefined'` |
| `Product Category` | Text | Nhóm danh mục sản phẩm cấp cao | Giá trị định danh (vd: Accessories, Bikes, Clothing) |
| `Order Quantity` | Whole Number | Số lượng đặt hàng trên dòng đơn hàng | Số nguyên dương, đặt `Do not Summarize` |
| `Unit Price` | Fixed Decimal Number | Đơn giá bán trên mỗi đơn vị sản phẩm | Tiền tệ 2 chữ số thập phân, có dấu phân tách nghìn |
| `Sales Amount` | Fixed Decimal Number | Giá trị doanh thu gộp trên dòng giao dịch | Tiền tệ 2 chữ số thập phân (dùng cho DirectQuery) |
| `Sales fact` / `Sales plan` | Fixed Decimal Number | Doanh thu thực tế và doanh thu kế hoạch | Đơn vị tiền tệ đồng nhất; định dạng K/M trên visual |
| `Date` / `Due Date` / `Ship Date` | Date | Các mốc thời gian đơn hàng, đáo hạn, giao hàng | Định dạng gọn `mm/dd/yyyy`; nối tới `DimDate` |
| `Calendar Yr-Mo` | Text | Nhãn Năm-Tháng dùng hiển thị chuỗi thời gian | Định dạng `YYYY-MMM` (vd: `2018-Apr`), cần Custom Sort |
| `Sales Territory Region` / `Country` | Text | Khu vực địa lý và quốc gia bán hàng | Tên chuẩn (vd: Northwest, USA, France, Germany) |
| `Manager` | Text | Quản lý phụ trách kinh doanh theo khu vực | Tên đầy đủ của quản lý bán hàng |

### 2.2 Quy chuẩn Định dạng Dữ liệu & Tóm tắt Mặc định
Mọi cột số trong bảng Fact của Power BI phải chuyển thuộc tính `Default Summarization` sang `Do not Summarize` nhằm ngăn người dùng kéo thả cộng dồn sai ngữ cảnh, đồng thời bắt buộc sử dụng DAX Measures tường minh. Định dạng mặc định của Power BI phải được chuẩn hóa lại theo tiêu chuẩn doanh nghiệp: cột ngày tháng chuyển từ dạng văn bản dài (vd: `Friday July 1, 2011`) sang dạng gọn `mm/dd/yyyy`; chỉ số tiền tệ hiển thị cố định 2 chữ số thập phân kèm dấu phân tách hàng nghìn (thousands separator).

## 3. Quy tắc Data Cleaning, Null & Ngoại lai (Bản chất vs Lỗi nhập liệu)

### 3.1 Quy tắc Xử lý Null ở tầng SQL & ETL
Để tránh mất bản ghi khi thực hiện phép nối (Join) hoặc xuất hiện nhãn `(Blank)` gây nhiễu trên báo cáo Power BI, các cột thuộc tính phân loại (Dimension attributes) bị thiếu giá trị phải được gán giá trị thay thế mặc định (`impute_unknown`) ngay tại câu truy vấn SQL đầu vào. Quy tắc chuẩn trong tài liệu nguồn đối với thuộc tính tiểu mục sản phẩm là dùng hàm `ISNULL(S.EnglishProductSubcategoryName, 'Undefined') AS 'Product Subcategory'`, đảm bảo mọi sản phẩm đều được phân nhóm rõ ràng khi phân tích.

### 3.2 Quy tắc Làm sạch & Lưu ý về Ngoại lai (Outliers)
Tài liệu nguồn không quy định ngưỡng ngoại lai định lượng cứng (như ngưỡng tuổi hay mức lương) để xóa hay gán `Attention_Tag`, mà nhấn mạnh phương pháp kiểm tra ngoại lai bằng trực quan hóa đa chiều (như Scatterplots và Star Glyphs sắp xếp theo hình dạng) trong bước khám phá dữ liệu (EDA). Ở bước tiền xử lý dữ liệu cho các visual đặc thù như Sankey Chart, dữ liệu bắt buộc phải được chuẩn hóa về dạng bảng phẳng (flattened format), trong đó mỗi dòng biểu diễn đúng một luồng liên kết gồm 3 cột: `Source`, `Destination` và `Weight`.

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Công thức DAX chuẩn cho Doanh thu (Import vs DirectQuery)
Tùy chế độ lưu trữ dữ liệu trong Power BI, công thức tính doanh thu cơ sở (Base Measures) được định nghĩa khác nhau để tối ưu hiệu năng truy vấn:
```dax
Internet Sales Amount (Import) = 
SUMX('Internet Sales', 'Internet Sales'[Order Quantity] * 'Internet Sales'[Unit Price])

Internet Sales Amount (DirectQuery) = 
SUM('Internet Sales'[Sales Amount])
```
Trong hệ thống KPI bán hàng, cần phân biệt rạch ròi giữa **Gross Sales** (tổng `Unit Price` nhân `Order Quantity`, không tính chiết khấu) và **Net Sales** (doanh thu thuần đã khấu trừ các khoản chiết khấu).

### 4.2 Hệ thống KPI Lợi nhuận, Tăng trưởng & So sánh Kế hoạch
Các chỉ số hiệu suất cốt lõi dùng cho phân tích kênh trực tuyến (`Internet Sales`) và kênh đại lý (`Reseller Sales`) bao gồm:
- **Net Sales Margin %**: Tỷ suất lợi nhuận thuần trên doanh thu thuần, tính theo công thức $\text{Net Sales Margin \%} = \frac{\text{Net Sales} - \text{Cost of Sales}}{\text{Net Sales}} \times 100\%$.
- **Gross Product Margin**: Lợi nhuận gộp sản phẩm, xác định dựa trên `Internet Gross Sales` trừ `Internet Sales Product Cost`.
- **Year-over-Year (YoY) Growth %**: Tỷ lệ tăng trưởng so với cùng kỳ năm trước (`PY`), tính bằng $\frac{\text{Sales Actual} - \text{Sales PY}}{\text{Sales PY}} \times 100\%$.
- **Sales vs. Plan %**: Phần trăm chênh lệch thực tế so với kế hoạch, tính bằng $\frac{\text{Sales Actual} - \text{Sales Plan}}{\text{Sales Plan}} \times 100\%$.

### 4.3 Quy chuẩn Quản trị Mô tả Measure (Field Descriptions)
Khi mô hình phát triển lên hàng trăm DAX Measures, kiến trúc sư dữ liệu phải điền mô tả (`Description`) trong mục `Field Properties` cho tất cả các Base Measures quan trọng (những measure được tái sử dụng cho chuỗi hàm Date Intelligence như MTD, YoY). Mô tả phải ngắn gọn, dùng thuật ngữ nghiệp vụ dễ hiểu (vd: ghi rõ `Net Sales` bao gồm chiết khấu còn `Gross Sales` thì không) và viết đúng quy tắc hoa-thường (proper casing) khi tham chiếu tên các measure thành phần khác để người làm báo cáo tra cứu chính xác.

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Quy trình 4 bước Thiết kế Star Schema & Nguyên tắc Chọn Grain
Dựa trên Data Warehouse Bus Matrix, thiết kế mô hình Star Schema tuân thủ nghiêm ngặt 4 bước: (1) Chọn quy trình nghiệp vụ (Business Process), (2) Khai báo độ chi tiết (Grain), (3) Xác định các bảng chiều (Dimensions), và (4) Định nghĩa các chỉ số (Facts). Mỗi quy trình nghiệp vụ ở mức chi tiết thấp phải tương ứng với một bảng Fact riêng biệt (tách riêng `Internet Sales`, `Reseller Sales`, `Annual Sales and Margin Plan`, không gộp chung). Nên ưu tiên Grain chi tiết cao (mức dòng đơn hàng thay vì mức tiêu đề đơn hàng) để bảo toàn năng lực phân tích dài hạn.

### 5.2 Thiết kế Quan hệ Fact-Dim, Conformed Dimensions & Inactive Date Roles
Trong Star Schema, các bảng Fact nối với bảng Dimension theo quan hệ nhiều-một (`*:1`), trong đó bảng Fact nằm ở phía `From Table`. Các bảng chiều dùng chung (Conformed Dimensions) như `Product`, `Sales Territory` và `Date` được thiết kế để lọc đồng thời trên tất cả các bảng Fact liên quan. Khi một bảng Fact (như `Internet Sales`) chứa nhiều cột ngày, chỉ giữ 1 quan hệ kích hoạt (`Active Flag = True`) tới bảng `Date` (vd: Order Date) và thiết lập các quan hệ còn lại (`Due Date`, `Ship Date`) ở trạng thái không kích hoạt (Inactive). Ngoài ra, tổ chức rõ Hierarchies, Custom Sort, Bridge Tables, Parameter Tables và Measure Groups.

### 5.3 Quản trị Bộ nhớ (DMV), Giới hạn Dung lượng & Làm mới Dữ liệu
Khi vận hành thực tế trên Power BI, cần tuân thủ các giới hạn hạ tầng và quy chuẩn giám sát metadata sau:
- **Giới hạn dung lượng & lưu trữ**: Gói Pro giới hạn file `.pbix` Import mode tối đa **1 GB** (thường lưu 3–4 năm dữ liệu); gói Premium hỗ trợ dataset lớn **10 GB+** (hàng trăm triệu dòng). Tránh trùng lặp dữ liệu bằng cách gom nhiều nhu cầu vào ít file PBIX dùng chung qua nhiều trang, slicer và bookmark.
- **Tần suất làm mới & Streaming**: Refresh tối đa **8 lần/ngày** (Pro) hoặc **48 lần/ngày** (Premium). Power BI REST API giới hạn **5.000.000 dòng/bảng** (hoặc **200.000 dòng/bảng** với FIFO dataset), tốc độ streaming **1 triệu dòng/giờ**.
- **Giám sát DMV**: Bảng trên 1 triệu dòng sẽ tách thành nhiều segment (~1 triệu dòng/segment). Truy vấn SSAS DMVs (nhóm theo cột, dùng `SUM`/`AVG` trên `Used_Size`) để tối ưu bộ nhớ và xây trang Metadata Report kiểm soát quan hệ bảng, `Active Flag` và `Bidirectional Cross-filtering`.