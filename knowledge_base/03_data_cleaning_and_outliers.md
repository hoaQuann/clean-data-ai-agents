# Quy trình Data Cleaning & Phát hiện Ngoại lai (Outliers)

## 1. Thứ tự làm sạch dữ liệu chuẩn
1. **Kiểm tra cấu trúc ban đầu**: Chạy `.info()`, `.describe()`, `.describe(include='O')`, đếm số dòng/cột, kiểm tra kiểu dữ liệu thực tế so với dự kiến.
2. **Chuẩn hóa chuỗi & tên cột**:
   - Loại bỏ khoảng trắng thừa ở đầu/cuối tên cột và giá trị chuỗi (`str.strip()`).
   - Chuẩn hóa các giá trị rỗng giả (`""`, `"N/A"`, `"null"`, `"None"`, `"-"`, `"?"`) về `NaN` chuẩn trước khi tính tỷ lệ thiếu.
3. **Loại bỏ bản ghi trùng lặp (Duplicates)**:
   - Xóa các dòng trùng hoàn toàn (`drop_duplicates()`).
   - Nếu có cột ID khóa chính, kiểm tra trùng lặp trên cột ID và ghi nhận vào Cleaning Log.
4. **Chuẩn hóa kiểu ngày tháng (Dates)**:
   - Chuyển đổi các cột ngày sang định dạng chuẩn `YYYY-MM-DD`.
   - Ghi nhận các giá trị ngày lỗi không parse được.
5. **Xử lý giá trị thiếu (Missing / Null values)**:
   - Nếu tỷ lệ null > 50% trên 1 cột không bắt buộc: cảnh báo trong báo cáo (không tự ý xóa mất thông tin nghiệp vụ nếu chưa có chỉ định).
   - Với biến định lượng (Numeric): điền bằng **Median** (trung vị) để chống ảnh hưởng của ngoại lai, đồng thời lưu lại số lượng giá trị đã điền.
   - Với biến phân loại (Categorical): điền bằng `"Unknown"` hoặc Mode tùy ngữ cảnh, ưu tiên `"Unknown"` khi tỷ lệ thiếu đáng kể để không làm méo phân bổ.
6. **Phát hiện và xử lý ngoại lai (Outliers)**:
   - Sử dụng phương pháp **IQR (Interquartile Range)**:
     - $Q_1 = 25\%$, $Q_3 = 75\%$, $IQR = Q_3 - Q_1$
     - Ngưỡng dưới: $Q_1 - 1.5 \times IQR$; Ngưỡng trên: $Q_3 + 1.5 \times IQR$
   - Kết hợp kiểm tra **Z-score** ($|z| > 3$) cho các biến có phân phối gần chuẩn.
   - **Chiến lược xử lý**:
     - Không xóa bừa bãi dữ liệu thực (nhất là giao dịch giá trị cao hoặc sự cố nghiêm trọng).
     - Mặc định tạo cột cờ `is_outlier_<col>` hoặc áp dụng **Winsorization (capping)** ở ngưỡng hợp lý khi được yêu cầu, đồng thời báo cáo rõ số lượng, tỷ lệ % và min/max ngoại lai trong Cleaning Log và vẽ **Boxplot** để kiểm chứng trực quan.
