---
title: Quy chuẩn Thiết kế Dashboard Power BI, Trực quan hóa Dữ liệu, AI Visuals và Data Storytelling
domain: global
applies_to: [eda, reporting]
datasets: [all]
tags: [dashboard_design, data_storytelling, mece, kpi_card, cross_filtering, sankey_chart, word_cloud, decomposition_tree, key_influencers, eda]
---

## 1. Phạm vi áp dụng & Ngữ cảnh nghiệp vụ

### 1.1 Phạm vi áp dụng cho Báo cáo & Khám phá Dữ liệu (EDA)
Tài liệu này thiết lập bộ quy chuẩn toàn diện về thiết kế bố cục Dashboard Power BI, lựa chọn biểu đồ, cấu hình các visual nâng cao/AI, và phương pháp kể chuyện bằng dữ liệu (Data Storytelling) theo chuẩn tư vấn chiến lược. Các nguyên tắc này áp dụng cho mọi phòng ban (`global`) khi AI Data Analyst Agent thực hiện phân tích khám phá (EDA), đề xuất biểu đồ trực quan, hoặc xây dựng báo cáo trình bày cho lãnh đạo. Mục tiêu là chuyển hóa dữ liệu thô thành hành động kinh doanh dựa trên nguyên tắc "nhìn và hiểu ngay".

### 1.2 Chuẩn hóa Quy trình Tái lập (Reproducible Analysis) & Kiểm chứng AI
Khi thực hiện phân tích bằng ngôn ngữ lập trình như R (`tidyverse`, `ggplot2`), chỉ nên dùng file script thuần (`.R`) cho dự án cực ngắn; với báo cáo cần ghi chú và tái lập lặp lại trên nhiều lát cắt dữ liệu, nên dùng RMarkdown (`.Rmd`) kết hợp `knitr` và `Pandoc` để đóng gói chung mã phân tích và lập luận thành HTML, PDF hoặc Word đồng nhất. Đối với mọi nội dung do Generative AI hỗ trợ tạo sinh, không được tin mặc định kết quả đầu ra mà bắt buộc tinh chỉnh prompt và đối chiếu chéo (cross-check) với nguồn dữ liệu gốc để đảm bảo không sai lệch số liệu.

## 2. Quy chuẩn Data Dictionary & Kiểu dữ liệu Power BI

### 2.1 Cấu trúc Trường dữ liệu Đầu vào cho Biểu đồ Nâng cao & AI Visuals
Để các visual nâng cao và phân tích tự động trong Power BI hoạt động chính xác, dữ liệu đầu vào phải được ánh xạ đúng vai trò trường dữ liệu theo bảng quy chuẩn dưới đây:

| Tên cột / Vai trò trường | Kiểu Power BI | Mô tả | Quy ước giá trị / Miền hợp lệ |
| :--- | :--- | :--- | :--- |
| `Source` (Sankey Chart) | Text | Nút nguồn bắt đầu của luồng dữ liệu | Chuỗi danh mục; dữ liệu phải ở dạng bảng phẳng (flattened) |
| `Destination` (Sankey Chart) | Text | Nút đích đến của luồng dữ liệu | Chuỗi danh mục tương ứng từng liên kết trên mỗi dòng |
| `Weight` (Sankey Chart) | Decimal / Whole Number | Độ lớn (trọng số) của luồng liên kết | Giá trị số dương quyết định độ dày đường nối |
| `Analyze` (Key Influencers / Tree) | Decimal / Whole Number | Chỉ số mục tiêu cần phân tích tác động/phân rã | Bắt buộc là chỉ số định lượng (vd: `Sales fact`) |
| `Explain by` (Key Influencers / Tree) | Text | Các chiều phân loại giải thích biến động chỉ số | Các cột Dimension (vd: `Country`, `Product category`, `Manager`) |

## 4. Định nghĩa KPI, Công thức tính & Ngưỡng đánh giá

### 4.1 Quy chuẩn Hiển thị KPI Cards & Giá trị Tham chiếu
Tầng thông tin đầu tiên của mọi dashboard bắt buộc là các **KPI Cards** (hoặc New Card / KPI visual / Multi-Target KPI). Một KPI Card đạt chuẩn không bao giờ chỉ đứng trơ trọi một con số tổng (Callout Value) mà phải đi kèm giá trị tham chiếu (Reference Value) để đánh giá trạng thái đạt hay không đạt mục tiêu, chẳng hạn như `Sales Actual` kèm `% plan` hoặc `vs target` (vd: `506K` kèm `-25% vs target` tô đỏ cảnh báo). Với chỉ số có chuỗi thời gian, sử dụng KPI visual có đường xu hướng (trendline) nền và mã màu trạng thái trực quan.

### 4.2 Quy chuẩn Định dạng Số liệu & Quy tắc Tiêu đề "SO WHAT?"
Khi hiển thị giá trị định lượng trên KPI Cards, bảng và biểu đồ (như Decomposition Tree hoặc Bar Chart), bắt buộc định dạng rút gọn theo hàng nghìn (`K`) hoặc hàng triệu (`M`) thay vì để chế độ `Auto` gây ra nhãn dài 5–7 chữ số khó đọc. Mọi biểu đồ và trang báo cáo phải áp dụng nguyên tắc **"SO WHAT?"**: tiêu đề không được chỉ mô tả tên cột khô khan (như "Doanh thu theo sản phẩm") mà phải nêu thẳng phát hiện cốt lõi (insight), kết luận hoặc khuyến nghị hành động gắn liền với tác động kinh doanh đo lường được.

## 5. Quy tắc Thiết kế Star Schema (Dim - Fact) & EDA khuyến nghị

### 5.1 Kiến trúc Bố cục Dashboard 3 Tầng (Từ Tổng quan đến Chi tiết)
Mỗi trang báo cáo Power BI phải được phân vùng rõ ràng từ trên xuống dưới, đi từ khái quát đến chi tiết để tối ưu luồng đọc của người dùng:
- **Header (Level 0)**: Đặt tiêu đề trang báo cáo, nút điều hướng (navigation buttons), bộ lọc dạng danh sách thả xuống (drop-down slicers) và các nút bấm gọn.
- **Level 1 — KPIs**: Quy tắc bắt buộc luôn mở đầu phần nội dung dashboard bằng các thẻ KPI Cards ở trên cùng, và chỉ đặt Cards ở tầng này.
- **Level 2 — Visualized Subtotals & Trends**: Nửa trên vùng làm việc đặt biểu đồ tổng hợp cấp cao và xu hướng thời gian; các visual này đồng thời đóng vai trò bộ lọc tương tác (cross-filtering).
- **Level 3 — Details**: Nửa dưới trình bày biểu đồ phân rã chi tiết theo tiểu mục hoặc bảng dữ liệu. Tận dụng kín không gian canvas, tránh khoảng trắng thừa lớn, dùng nền trắng hoặc xám rất nhạt để tạo tương phản tự nhiên.

### 5.2 Quy chuẩn Phông chữ, Thiết kế Tối giản & Thông tin Phụ trợ
Áp dụng một kiểu phông chữ thống nhất cho toàn bộ dashboard với cỡ chữ chuẩn: **14 pt** cho tiêu đề biểu đồ, **12 pt** cho nhãn dữ liệu (Data Labels) và giá trị (Values), và **9 pt** cho nhãn danh mục (Category labels) trên cây phân rã. Tuân thủ 3 quy tắc tối giản khi trình bày: (1) giảm tối đa văn bản mô tả thừa; (2) bỏ chú giải (Legend) nếu biểu đồ chỉ hiển thị 1 measure duy nhất; (3) tắt trục tọa độ (Axes) trên biểu đồ cột/thanh gọn đã bật sẵn Data Labels. Chỉ cần khoảng 7 loại visual cơ bản là đủ xây dựng báo cáo phức tạp. Khi nâng cấp biểu đồ từ mức khám phá (EDA) lên báo cáo xuất bản (Explanatory), bắt buộc bổ sung đầy đủ thông tin phụ trợ (Side Information): Title & Subtitle diễn giải bằng chữ, tên trục X/Y, Legend (nếu có nhiều chuỗi), nguồn dữ liệu (Source), người tạo (Creator), chú thích ngữ cảnh (Annotations), đường tham chiếu (target/min/max/average) và Tooltips.

### 5.3 Nguyên tắc Chọn Biểu đồ, Lỗi Cần Tránh & Kiểm soát Cross-Filtering
Lựa chọn đúng loại biểu đồ theo mục tiêu phân tích và tuyệt đối tránh các lỗi biểu diễn sai bản chất dữ liệu:
- **Xu hướng theo thời gian (Dynamics)**: Dùng **Line Chart** hoặc **Column Chart** với trục thời gian nằm trên trục X. **Cấm** dùng Bar Chart nằm ngang hoặc Pie/Donut Chart để thể hiện biến động theo thời gian.
- **Xếp hạng (Ranking)**: Dùng **Bar Chart** hoặc **Column Chart**, sắp xếp giảm dần theo measure (chỉ áp dụng cho danh mục định danh không có thứ tự cố định). **Cấm** dùng Line Chart để xếp hạng danh mục.
- **Cơ cấu (Structure) & Phân phối (Distribution)**: Dùng Pie/Donut Chart (tinh chỉnh Inner Radius), Stacked Bar/Column, Treemap cho cơ cấu; dùng Scatterplot (kết hợp kích thước bong bóng hoặc Hexbin Scatterplot khi nhiều điểm) cho phân phối và tương quan.
- **Kiểm soát Cross-Filtering**: Sau khi lắp ráp dashboard, bắt buộc bật chế độ **Edit interactions** kiểm tra từng visual để xác lập đúng hành vi lọc (`Filter`), làm nổi bật (`Highlight`) hoặc không tương tác (`None`) đối với các KPI Card và biểu đồ khác.

### 5.4 Checklist Cấu hình Sankey Chart & Word Cloud
Đối với các biểu đồ chuyên biệt trong Power BI (từ Microsoft / AppSource), tuân thủ đúng quy chuẩn cấu hình để giữ độ rõ nét:
- **Sankey Chart**: (1) Chuẩn bị dữ liệu dạng phẳng gồm `Source`, `Destination`, `Weight`; (2) Điều chỉnh vị trí node thủ công để các luồng chảy hài hòa, mật độ đều, tránh rối như mạng nhện ("spaghetti"); (3) Chỉnh màu node và link thủ công. Hạn chế dùng khi số lượng node, liên kết và cấp bậc quá lớn vì sẽ mất khả năng quan sát.
- **Word Cloud**: Không dùng để so sánh định lượng chính xác, chỉ dùng tạo tổng quan chủ đề văn bản và làm bộ lọc chéo (vd: lọc nhận xét tích cực/tiêu cực của khách tham dự sự kiện). Checklist bắt buộc: (1) Tắt xoay chữ để 100% từ nằm ngang; (2) Tắt tính năng tách cụm từ (remove word splitting); (3) Đặt cỡ chữ tối thiểu **30 pt** và tối đa **80 pt**; (4) Giới hạn tối đa **20 từ/cụm từ**; (5) Dùng các sắc độ trong cùng một bảng màu cho các danh mục.

### 5.5 Quy tắc Sử dụng Decomposition Tree & AI Visuals trong EDA
Các công cụ phân tích thông minh như **Decomposition Tree**, **Key Influencers** và **Q&A** có giá trị cao trong giai đoạn **EDA nội bộ** cho chuyên viên phân tích nhưng không nên đưa trực tiếp lên dashboard kinh doanh chính thức thay thế biểu đồ truyền thống:
- **Decomposition Tree**: Đưa chỉ số cần phân tích vào `Analyze` và các chiều phân rã vào `Explain by`; bật tùy chọn `Subtitles` để hiển thị nhánh đang mở; định dạng `Values` ở cỡ 12 pt theo K/M.
- **Key Influencers**: Dùng tab `Key influencers` và `Top segments` để thuật toán AI tự phát hiện nhân tố ảnh hưởng mạnh nhất và nhóm phân khúc có trung bình vượt trội (kèm tỷ trọng mẫu). Do khả năng tùy biến giao diện rất hạn chế, sau khi tìm thấy insight cần **xây dựng lại bằng biểu đồ chuẩn** khi lên dashboard.
- **Q&A**: Chỉ dùng làm công cụ phụ trợ làm quen dữ liệu và dựng biểu đồ nháp vì yêu cầu đặt câu hỏi theo cấu trúc "ngôn ngữ máy" (hiểu đúng quan hệ bảng nguồn) thay vì ngôn ngữ kinh doanh tự nhiên.

### 5.6 Khung Tư duy Kể chuyện bằng Dữ liệu (Data Storytelling & MECE)
Khi tổng hợp kết quả EDA thành bài thuyết trình hoặc báo cáo khuyến nghị cho lãnh đạo, tuân thủ khung kể chuyện chuẩn tư vấn quản trị:
1. **Khung câu chuyện 4-5 bước**: Bối cảnh (**Situation/Context**) $\rightarrow$ Vấn đề cốt lõi được đóng khung chặt chẽ theo nguyên tắc **MECE** (Mutually Exclusive, Collectively Exhaustive - Không trùng lặp, không bỏ sót) (**Problem**) $\rightarrow$ Giải pháp và luận điểm có bằng chứng dữ liệu (**Solution**) $\rightarrow$ Tác động đo lường được (**Impact**) $\rightarrow$ Bước tiếp theo (**Next steps**).
2. **4 trụ cột thiết kế thông điệp**: Xác định rõ `WHAT` (thông điệp chính & tác động tới doanh nghiệp), `HOW`, `WHY` và `WHO` (đối tượng ra quyết định).
3. **Tiêu chuẩn "Zero-defect"**: Rà soát triệt để lỗi chính tả, cỡ chữ, nguồn trích dẫn; ưu tiên mở rộng loại biểu đồ phù hợp ngoài bar/pie thông thường khi ngữ cảnh cho phép, và chuẩn bị sẵn phương án phản biện (bullet-proofing) các câu hỏi tiềm năng từ phía người nghe.