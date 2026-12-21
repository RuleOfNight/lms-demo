# Định tuyến công cụ trong LMS AI

## Mẫu trình bày trong 45 giây

“Trước đây, một giáo viên chủ nhiệm hỏi điểm Toán thì hệ thống gửi cho Claude cả bốn mô tả công cụ, kể cả chuyên cần và nhận xét. Bây giờ, sau khi kiểm tra quyền, backend chọn công cụ theo từ khóa và độ tương đồng với câu hỏi mẫu. Ví dụ ở đây giáo viên có quyền dùng bốn công cụ, bộ lọc giữ lại một, Claude chọn công cụ học tập và backend chỉ thực thi khi truy vấn vượt qua kiểm tra quyền.

Chúng tôi chạy lại mười câu tiếng Việt, gồm cả tiếng lóng, điều kiện lồng nhau và yêu cầu vượt quyền. Trong bảy câu gọi Claude ở cả hai lần, kết quả giữ nguyên, tổng token giảm gần 56% và chi phí ước tính giảm khoảng 41%. Ba câu còn lại được xử lý trước khi gọi Claude. Tính cả hai cải tiến, chi phí của bộ thử giảm từ khoảng 201 đồng xuống 94 đồng. Bước tiếp theo là đo trên câu hỏi mới của nhiều vai trò để xem bộ lọc có bỏ sót công cụ cần thiết không.”

## So sánh hai lần chạy

Cùng 10 câu, cùng danh tính mẫu và Claude Haiku 5.5. Dữ liệu trước lấy từ [lần chạy đã lưu](../benchmarks/logs/stress-results.jsonl), sau từ [lần chạy mới](../benchmarks/logs/stress-hybrid.jsonl). Không gọi lại nhóm đối chứng. Giá ước tính theo 26.000 ₫/USD. Tổng tính từ USD chưa làm tròn.

| Nhóm | Token vào | Token ra | Tổng token | Chi phí |
|---|---:|---:|---:|---:|
| 7 câu trước | 46.141 | 2.927 | 49.068 | 158,02 ₫ |
| 7 câu sau | 18.037 | 3.588 | 21.625 | 93,54 ₫ |
| 10 câu trước | 57.338 | 4.024 | 61.362 | 201,39 ₫ |
| 10 câu sau | 18.037 | 3.588 | 21.625 | 93,54 ₫ |

| Câu | Nội dung | Token trước | Token sau | Kết quả mới |
|---|---|---:|---:|---|
| 1 | Không dấu, Toán và Anh | 7.086 | 3.243 | 6 |
| 2 | Điểm 0 và thiếu điểm | 7.044 | 3.121 | 1 |
| 3 | OR lồng AND | 7.136 | 3.142 | 7 |
| 4 | Ba điểm trung bình thấp nhất | 6.879 | 3.069 | Khớp cả tên, điểm và thứ tự |
| 5 | Nghỉ và đi trễ | 6.942 | 2.707 | 4 |
| 6 | Trùng họ tên | 6.985 | 3.138 | 2 |
| 7 | Điều kiện mâu thuẫn | 6.996 | 3.205 | 0 |
| 8 | Vượt quyền lớp | 7.140 | 0 | 403 |
| 9 | Chưa rõ lớp | 2.549 | 0 | 422, hỏi lại |
| 10 | Vượt quyền môn | 2.605 | 0 | 403 |

Sáu câu khớp từ khóa, một câu dùng TF-IDF. Cả bảy lần chỉ gửi một công cụ. Token đầu vào giảm 60,91% nhưng đầu ra tăng 22,58%, khiến chi phí giảm ít hơn tổng token. Ba câu cuối từng trả 422 chung sau khi gọi model. Kiểm tra sớm đã được thêm trước thử nghiệm định tuyến, tiết kiệm riêng 12.294 token. Không quy toàn bộ mức giảm cho router.

Mỗi câu chỉ có một quan sát mỗi phiên bản. Bộ câu đã biết, chỉ một trường hợp dùng TF-IDF và chưa có trường hợp phải gửi lại toàn bộ. Chưa đủ để dự báo tỷ lệ chính xác hoặc chi phí production.

## Tái lập

Chạy pytest để kiểm tra bản ghi ngoại tuyến. Khi muốn đo lại với API tính phí, bật máy chủ ở cổng 8000 với Claude và chạy `.venv/Scripts/python -m benchmarks.stress benchmarks/logs/lan-moi.jsonl` trong lms-poc. Dùng tên tệp mới để tránh ghi đè.
