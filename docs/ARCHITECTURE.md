# Kiến trúc

- db.py định nghĩa 13 bảng và tạo dữ liệu. Mỗi học sinh có một lượt ghi danh mỗi kỳ. Một số học sinh đổi lớp giữa hai năm. Mã môn và mã kỳ khi biên dịch phụ thuộc thứ tự tạo dữ liệu cố định.
- policy.py chứa danh mục nghiệp vụ, ngữ cảnh mẫu, mô hình Pydantic, kiểm tra ý nghĩa, quyền và Plan. Danh mục dùng chung cho bộ kiểm tra và mô tả công cụ.
- providers.py tạo công cụ lõi và công cụ đã publish từ Query.model_json_schema(), thu hẹp theo quyền và dùng chung trình xử lý truy vấn trong backend/app.py. examples.py ghép câu với JSON cố định.
- routing.py ưu tiên từ khóa nghiệp vụ. Khi nhiều nhóm khớp, công cụ học tập có thể kết hợp các chỉ số đã cấp quyền. Nếu thiếu từ khóa, so sánh cosine trên vector TF-IDF của từ đơn và cặp từ từ mô tả, từ đồng nghĩa, câu mẫu. Giữ tối đa hai công cụ có điểm ít nhất bằng 60% điểm cao nhất. Nếu điểm cao nhất dưới 0,10 thì giữ toàn bộ danh sách hợp lệ. Chưa dùng mô hình embedding huấn luyện sẵn. Các ngưỡng thử nghiệm cần hiệu chỉnh khi mở rộng danh mục.
- Phản hồi natural dành cho Admin có routing.authorized, retrieved, selected và executed. selected có thể khác executed nếu lời gọi bị từ chối. Chỉ ghi executed sau khi truy vấn thành công. JSON thủ công bỏ qua định tuyến. Xem [báo cáo thử nghiệm](ROUTING.md).
- backend/app.py giới hạn kích thước, xác định người dùng, chọn công cụ và kiểm tra tên công cụ khớp tập dữ liệu. Hai đường vào dùng chung các bước 5–12. Bước bỏ qua không ghi thời gian giả. Số đo phía máy chủ dùng perf_counter, không gồm thời gian truyền về trình duyệt.
- compiler.py dựng Select từ lượt ghi danh nối học sinh và lớp. Mọi phép lọc nghiệp vụ được ghép sau các ràng buộc bắt buộc. Truy vấn con tương quan đọc điểm theo lượt và môn, đếm nhận xét hoặc sự kiện chuyên cần riêng. Chỉ khi nhóm theo môn mới kết hợp với danh sách môn được phép. COUNT DISTINCT dùng mã học sinh. Bản xem trước dùng tham số có tên, khi chạy SQLAlchemy tự chuyển sang kiểu tham số của trình điều khiển.
- executor.py mở SQLite chỉ đọc cho mỗi lần chạy. Với PostgreSQL, [postgres.py](../backend/query/postgres.py) đọc quyền của người hỏi và chạy truy vấn dưới role của họ, xem [SECURITY.md](SECURITY.md). main.tsx hiển thị bảng, số tổng hợp và nhật ký. Không có máy chủ MCP.

## Giao diện HTTP

GET /api/health và /api/demo/users công khai trong bản mẫu. GET /api/tools, /api/catalog, /api/examples cần tham số user. POST /api/query/natural?user=home1 nhận {"prompt":"…","provider":"mock"}. Chỉ Admin được dùng /api/tools, /api/studio và thay natural bằng validate, compile hoặc execute để gửi trực tiếp đối tượng DSL. Các vai trò khác nhận câu trả lời, kết quả và mô tả hiển thị mà không kèm SQL, tham số hay nhật ký kỹ thuật. Validate dừng sau kế hoạch. Compile chỉ tạo câu lệnh và tham số. Execute luôn kiểm tra lại từ đầu. Mã 403 từ chối quyền, 422 báo truy vấn sai, 413 báo quá dài.

## Tiến trình trực tiếp

Giao diện chat gọi `POST /api/query/natural?user=home1&stream=true` và đọc từng dòng NDJSON. Mỗi khi một bước bắt đầu hoặc xong, máy chủ gửi mô tả của bước đó, ví dụ `{"at":2,"step":{"icon":"read","text":"Đọc điểm Hóa học","detail":"15 học sinh khớp điều kiện","ms":5}}`. `at` là vị trí trong danh sách, tin sau thay tin trước ở cùng vị trí. Câu chữ do [trace.py](../backend/trace.py) viết từ truy vấn đã kiểm tra và kết quả thật, không chứa SQL, tên công cụ hay tên học sinh lấy từ kết quả. Danh sách đầy đủ nằm trong trường `trace` của kết quả. Dòng cuối chứa `status` và `result` tương ứng với mã HTTP và nội dung của API thông thường. Nếu kết nối đã mở, lỗi truy vấn được trả trong dòng cuối. Lỗi trước khi mở luồng dùng HTTP và JSON như cũ.

Trình duyệt hiển thị dần văn bản trong `result.answer` sau khi có kết quả đã kiểm tra quyền. Thời gian hiển thị trên mỗi lượt là thời gian xử lý tại máy chủ, không gồm hiệu ứng gõ chữ. Bỏ tham số `stream` để nhận một phản hồi JSON như trước.

## Ngữ cảnh hội thoại

Nếu phản hồi có `context`, gửi mã này cùng `prompt` ở lượt natural tiếp theo. Khi cần xác định vị trí trong danh sách, API trả 422 kèm câu hỏi làm rõ và mã mới để dùng cho câu trả lời như “bạn thứ 2”. Khi truy vấn mới thành công mà không có mã, bỏ mã cũ. JSON thủ công không dùng mã hội thoại.

Trình duyệt tạo mã `thread` ngẫu nhiên gồm 32 ký tự hex cho từng cuộc trò chuyện. [conversation.py](../backend/conversation.py) lưu tham chiếu trong `data/conversation.db` theo người dùng, trường, thread và mã context. Giữ mã mới cùng mã vừa nhận từ trình duyệt để khôi phục khi dừng chờ. `DELETE /api/conversations/{thread}/context?user=home1` xóa tham chiếu. Lời gọi thiếu thread dùng bộ nhớ tạm tối đa 512 mã trong 30 phút mỗi tiến trình.

Máy chủ lưu mã học sinh theo thứ tự kết quả, lớp, kỳ và chỉ số hoặc truy vấn thống kê lõi không dùng tên học sinh. Mã ngữ cảnh và kết quả cũ không đi vào yêu cầu mô hình. Riêng câu phân tích gửi số liệu đã ẩn tên của chính câu đó. Các mẫu hỏi tiếp được xử lý cục bộ, kiểm tra quyền và đọc lại dữ liệu. Ràng buộc mã học sinh được ghép bằng AND khi biên dịch. Cột nội bộ được gỡ khỏi kết quả, mã học sinh được ẩn ở bước xem tham số.

## Phân tích lớp

[insight.py](../backend/insight.py) xử lý câu cần nhận định, tách khỏi luồng tra cứu một truy vấn.

1. Mẫu câu nhận ra bốn dạng overview, compare, change và attention. Câu có dấu hiệu nhưng chưa rõ được mô hình phân loại một lần, kết quả lưu đệm. Câu còn lại đi theo luồng tra cứu như cũ.
2. Tạo các truy vấn list thông thường cho từng môn và kỳ. Mỗi truy vấn đi qua cùng bước kiểm tra ngữ nghĩa, phân quyền, biên dịch và thực thi chỉ đọc.
3. Python tính trung bình, chênh lệch và thứ tự từ các danh sách đó, rồi tạo bảng.
4. Mô hình nhận câu hỏi và số liệu dạng chữ, học sinh mang mã HS1, HS2. `rejected()` đối chiếu từng câu trước khi máy chủ thay mã bằng tên.

Phản hồi có `operation` và `table` thay cho `rows` và `display`. Dạng change và attention trả thêm `context` để hỏi tiếp về “bạn thứ 2”.

## Mở rộng

Dùng [quản lý dataset](V3.md) cho bảng chỉ số theo lượt ghi danh. [backend/studio.py](../backend/studio.py) xác nhận khóa ngoại và tính duy nhất trước khi công bố. [backend/llm/cross.py](../backend/llm/cross.py) kiểm tra phạm vi, chỉ số và môn học. [backend/llm/optimized.py](../backend/llm/optimized.py) tạo tool rút gọn trước khi gọi mô hình.

Với dữ liệu cần phép tính lõi mới, làm theo các bước sau.

1. Thêm trường trong owners và labels, xác định kiểu, miền giá trị, phép so sánh và tổng hợp trong metadata và semantic. Bổ sung ánh xạ expression và kiểm thử cả quyền lọc lẫn kết quả.
2. Thêm tập vào datasets, khai báo quyền rõ ràng cho từng vai trò, kiểm tra các danh sách quyền sinh tự động. Khai báo trường, liên kết được phép và câu mẫu. Kiểm tra công cụ không xuất hiện với người thiếu quyền.
3. Khi thêm phép tính, cập nhật ops, quy tắc vai trò, metadata, semantic, build và tên tiếng Việt. Giữ thứ tự nhóm phép tổng hợp hoặc thay cách phân nhóm trước khi thêm.
4. ClickHouse dùng chung Query, Plan và compiler.py với SQLite. Khi thêm phép tính, kiểm tra NULL, đếm phân biệt và kết quả tương đương bằng tests/test_clickhouse.py. Chưa triển khai CDC.
