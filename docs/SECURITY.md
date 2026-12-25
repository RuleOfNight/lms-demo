# Ranh giới an toàn của bản mẫu

Chỉ chạy trên localhost với dữ liệu giả. Bất kỳ ai truy cập được máy chủ đều có thể chọn quản trị viên. Danh tính do máy chủ định nghĩa sẵn, độc lập với các bản ghi phân công giả lập. Không có xác thực thật.

| user | Phạm vi mặc định | Quyền |
|---|---|---|
| home1, home2 | my_homeroom | 10A1 hoặc 10A2 trường 1, mọi môn và tập dữ liệu |
| other | my_homeroom | 10A1 trường 2 |
| math | my_teaching_classes | 10A1–10A3 trường 1, chỉ điểm Toán, không sum |
| school | my_school | Quản trị trường, mọi lớp trường 1, mọi kỳ |
| admin | my_school | Như school, thêm bảng điều khiển, debug và quản lý dataset |

Giáo viên chỉ xem hai kỳ năm 2025–2026. Mọi vai trò dùng được selected_class trong danh sách đã cấp. Máy chủ từ chối lớp ngoài phạm vi, kiểm tra quyền đối với mọi trường tham chiếu kể cả lọc, nhóm, thứ tự và chỉ số. Biểu thức bắt buộc về trường, lớp và kỳ luôn kết hợp AND với toàn bộ nhóm người dùng. Các giá trị lọc được liên kết bằng tham số. Không có API thực thi SQL.

Chỉ gửi câu hỏi, tên lớp được phép và lược đồ nghiệp vụ đến mô hình. Khóa dịch vụ chỉ nằm trong tiêu đề HTTP của yêu cầu tới đầu cuối cấu hình. Không gửi SQL hay thông tin đăng nhập cơ sở dữ liệu. Câu tra cứu không gửi kết quả. Câu phân tích gửi số liệu tổng hợp của lớp và số liệu của tối đa 6 học sinh, thay tên bằng mã HS1, HS2. Số liệu này vẫn là dữ liệu học sinh, cần được nhà trường đồng ý trước khi dùng dữ liệu thật. Không nhập bí mật hoặc dữ liệu thật vào câu hỏi hay JSON vì trình kiểm tra hiển thị đầu vào. Phản hồi văn bản tự do của mô hình bị bỏ qua, trừ câu phân tích đã qua bước đối chiếu số liệu. Mọi đối số đều không đáng tin cậy.

Giới hạn thân yêu cầu 16 KiB, câu hỏi 1.500 ký tự. SQLite mở mode=ro và kiểm tra thời hạn sau từng 500 lệnh máy ảo. Ngữ cảnh hội thoại ghi vào tệp SQLite riêng. Lịch sử, bảng kết quả và chi tiết truy vấn của Admin lưu trong IndexedDB trên trình duyệt. Ai dùng chung hồ sơ trình duyệt cũng có thể chuyển vai trò để mở lịch sử. Thời hạn này không phải hạn cứng cho toàn bộ HTTP.

## Quyền trong PostgreSQL

Khi `DATABASE=postgres`, quyền được đọc từ database ở mỗi yêu cầu. Ứng dụng vẫn kiểm tra trước để từ chối rõ ràng và để AI chỉ thấy công cụ được phép. RLS là lớp chặn cuối, có hiệu lực cả khi ứng dụng lọc sai.

- Tài khoản `lms_chatbot` không tự đọc được bảng nào. Chatbot từ chối chạy nếu tài khoản là superuser, có `BYPASSRLS`, sở hữu bảng, hoặc nếu có bảng dữ liệu học sinh chưa bật RLS.
- Role và `app.user_id` chỉ có hiệu lực trong một transaction, nên không lẫn giữa hai người dùng chung kết nối. Role không khớp tài khoản thì không có dòng nào.
- Database tin `app.user_id` do máy chủ đặt. Vì vậy danh tính phải lấy từ phiên đăng nhập LMS đã xác thực. Bản mẫu chưa có bước này.
- RLS ẩn dòng mà không báo lỗi. Nếu policy thật ẩn riêng một số nhận xét hoặc buổi nghỉ của học sinh vẫn thấy được, số đếm sẽ thấp hơn thực tế. Cần đối chiếu policy thật trước khi dùng các phép đếm.
- Mỗi tài khoản demo có một vai trò. Giáo viên vừa chủ nhiệm vừa dạy môn ở lớp khác chưa được hỗ trợ.

## Trước khi triển khai

Trước khi triển khai thật cần xác thực, phân quyền theo lịch sử phân công, tài khoản DB chỉ đọc, hạn mức và nhật ký kiểm toán, kiểm soát đầu cuối mô hình, ẩn SQL và tham số, chính sách bảo vệ dữ liệu học sinh và đánh giá sai lệch ý định. Câu hợp lệ vẫn có thể khác ý người hỏi. Cơ chế phát hiện lớp mơ hồ chỉ bao phủ mẫu tiếng Việt thông dụng.
