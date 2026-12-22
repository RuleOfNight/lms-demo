# LMS AI · Phòng thử nghiệm truy vấn

Ứng dụng độc lập dùng dữ liệu giả lập. Chạy trên máy cá nhân với Python 3.11+ và Node.js 22.12+ hoặc 24. Không cần khóa API cho chế độ mô phỏng.

[V5 · So sánh với V4 trên 100 câu](benchmarks/reports/V5_vs_V4.md)

[V4 · Truy vấn liên nghiệp vụ và so sánh 10 câu với V3](docs/V4.md)

## Tìm code trong IDE

| Thư mục | Nội dung |
|---|---|
| [backend/app.py](backend/app.py) | FastAPI và 12 bước xử lý. [main.py](main.py) giữ lệnh khởi động cũ. |
| [backend/llm](backend/llm) | [Định tuyến](backend/llm/routing.py), [kiểm tra ý định](backend/llm/cross.py), [tạo tool Optimized](backend/llm/optimized.py), [gọi mô hình](backend/llm/providers.py) và tính phí |
| [backend/policy.py](backend/policy.py) | Schema JSON, phân quyền và kế hoạch truy vấn |
| [backend/query](backend/query) | [Query Builder](backend/query/compiler.py) và thực thi SQL chỉ đọc |
| [backend/studio.py](backend/studio.py) | Scan database, duyệt mapping và publish |
| [backend/storage](backend/storage) | Khai báo bảng SQLite và tạo dữ liệu |
| [data](data) | demo.db, demo.catalog.json cục bộ và [từ điển nghiệp vụ](data/glossary.json) |
| [frontend/src](frontend/src) | [Dashboard](frontend/src/main.tsx), [quản lý dataset](frontend/src/Studio.tsx) và CSS |
| [examples/tools](examples/tools) | So sánh [tool học phí](examples/tools/tool_query_tuition_only.json) với [tool có chuyên cần](examples/tools/tool_query_tuition.json) |
| [tests](tests) | Kiểm thử tự động bằng pytest |
| [benchmarks](benchmarks) | Script đo, [đề và đáp án](benchmarks/cases), [log gốc](benchmarks/logs), [báo cáo](benchmarks/reports) |
| [docs](docs) | Tài liệu kiến trúc, DSL, bảo mật và các bản demo |

Chạy các lệnh từ thư mục `lms-poc`. Khi đã có dữ liệu và bản build, chỉ cần chạy `.venv/Scripts/python -m uvicorn main:app --port 8000`. Các thư mục `.venv`, `node_modules`, `dist` và cache được tạo tự động.

## Cài đặt lần đầu trên PowerShell

Từ thư mục lms-poc, chạy

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
.venv/Scripts/python -m uvicorn main:app --port 8000
```

Mở http://127.0.0.1:8000. Lần sau chỉ cần lệnh cuối. Trên Linux hoặc macOS, dùng .venv/bin/python và npm. Khi phát triển giao diện, chạy thêm `npm run dev` ở cửa sổ khác. Vite chuyển /api về cổng 8000. Sau khi biên dịch lại giao diện, khởi động lại API nếu trước đó chưa có dist.

## Triển khai trên Render

- Build Command `pip install -r requirements.txt && npm ci && npm run build`
- Start Command `uvicorn main:app --host 0.0.0.0 --port $PORT`

Khi thiếu `data/demo.db`, FastAPI tự tạo dữ liệu mẫu và bảng học phí trước khi nhận truy vấn. Nếu file đã tồn tại, ứng dụng giữ nguyên dữ liệu. Không cần đưa DB hay `.env` lên GitHub. Đặt biến môi trường mô hình trên Render nếu dùng AI.

Kiểm tra `/api/health` trả `"ready": true`, chọn mô phỏng và chạy câu mẫu thứ hai với GVCN 10A1. Kết quả gồm 10 học sinh.

**Dataset V3** · [Quét, duyệt và publish dữ liệu học phí](docs/V3.md). Trên bản triển khai mới, cần duyệt và publish trước khi tra cứu học phí. Nếu không có bộ nhớ bền vững, thay đổi cục bộ và mapping đã duyệt có thể mất sau khi triển khai lại. Muốn tạo mới DB, dừng máy chủ rồi lưu riêng data/demo.db và data/demo.catalog.json trước khi khởi động lại.

**Khởi tạo lại khi chỉ có bảng lõi** bằng cách dừng máy chủ rồi chạy lại db.py. Lệnh này xóa và tạo lại toàn bộ bảng mẫu trong demo.db. Hạt giống 625 tạo 1.200 học sinh, 30 lớp, 3 trường, 4 học kỳ và 38.400 bản ghi điểm cho 8 môn. Học kỳ hiện tại cố định là kỳ 2 năm 2025–2026.

**Kiểm thử** bằng `.venv/Scripts/python -m pytest -q`. Bộ kiểm thử tạo cơ sở dữ liệu tạm, đọc dữ liệu gốc và tính kết quả tham chiếu bằng Python. Không cần dịch vụ ngoài.

## Dùng thử

Màn hình chính mở thẳng vào chat. Nhập câu hỏi hoặc chọn **Câu mẫu**, sau đó nhấn mũi tên gửi hay Enter. Shift + Enter để xuống dòng. Chế độ ngoại tuyến hỗ trợ câu mẫu và hỏi tiếp.

Khi chờ, giao diện hiển thị bước xử lý do máy chủ gửi. **Dừng chờ** ngắt kết nối ở trình duyệt và khôi phục câu hỏi. Yêu cầu đã gửi đến nhà cung cấp vẫn có thể hoàn tất và tính phí. Khi chữ đang hiện dần, nhấn **Hiện toàn bộ** để đọc ngay. Nếu thiết bị bật giảm chuyển động, câu trả lời hiện ngay từ đầu.

Chat tự hiển thị thời gian xử lý, dữ liệu đã tra và phép tính hoặc cách sắp xếp. Bảng kết quả nằm ngay dưới câu trả lời, mỗi trang tối đa 5 dòng. Số thứ tự học sinh được giữ liên tục qua các trang để hỏi tiếp. Bấm tiêu đề bảng để thu gọn. **Mở trong bảng điều khiển** đưa bạn đến kết quả mới nhất, 12 bước kỹ thuật và phần so sánh chế độ. Bấm **Mở chat** để quay lại hội thoại.

API trả thêm `answer` cùng `rows` sau khi thực thi. [Bước tạo câu trả lời](backend/query/answer.py) diễn đạt kết quả bằng tiếng Việt theo mẫu, không gọi thêm mô hình. Chat và bảng hiển thị điểm với hai chữ số sau dấu phẩy. Dữ liệu trong `rows`, điều kiện lọc và thứ tự xếp hạng vẫn dùng giá trị gốc.

## Hỏi tiếp

Thử với GVCN 10A1 ở chế độ ngoại tuyến hoặc Optimized V5.

1. “Học sinh nào điểm thấp nhất lớp?” sẽ tìm học sinh có điểm trung bình chung thấp nhất.
2. “Thế điểm Toán của bạn ấy bao nhiêu?” sẽ tra điểm Toán của đúng học sinh đó, kể cả khi trùng tên.
3. “Còn môn Văn?” sẽ đổi môn. “Còn học kỳ trước?” sẽ giữ môn và đổi kỳ.

Sau một danh sách, có thể hỏi “Điểm Toán của bạn thứ 2?”. Nếu chỉ nói “bạn ấy”, chatbot sẽ hỏi lại số thứ tự. Sau thống kê “Lớp tôi học kỳ này có bao nhiêu học sinh điểm Toán dưới 5?”, thử “Còn môn Văn?” để giữ lớp, kỳ và điều kiện dưới 5.

Giao diện hiển thị tối đa 30 lượt. Chatbot dùng ngữ cảnh gần nhất còn hiệu lực cho các mẫu hỏi tiếp được hỗ trợ. **Bỏ ngữ cảnh** giữ lịch sử trên màn hình. Tải lại trang, đổi người dùng, đổi nhà cung cấp, chuyển sang Dataset hoặc mở cuộc trò chuyện mới sẽ xóa lịch sử và ngữ cảnh trên trình duyệt.

## Kết nối mô hình

Sao chép .env.example thành .env trong thư mục này. Chọn một cấu hình rồi khởi động lại máy chủ.

| Biến | API tương thích OpenAI | Ollama cục bộ |
|---|---|---|
| LLM_PROVIDER | openai | ollama |
| LLM_BASE_URL | https://api.openai.com/v1 hoặc địa chỉ tương thích | http://127.0.0.1:11434/v1 |
| LLM_API_KEY | Khóa riêng của dịch vụ | Để trống nếu không cần |
| LLM_MODEL | Tên mô hình hỗ trợ gọi hàm | Tên mô hình đã cài hỗ trợ gọi hàm |

Máy chủ nối thêm /chat/completions. Chỉ nhà cung cấp đã cấu hình và mock dùng được. Nếu đầu cuối không hỗ trợ khai báo công cụ, lược đồ đệ quy hoặc không trả đúng một lời gọi, ứng dụng báo lỗi. Có thể chọn lại mô phỏng hoặc JSON thủ công. Mọi lần gọi thật có thể tính phí. Kiểm thử tích hợp mô hình dùng phản hồi giả, chưa xác nhận với dịch vụ thật.

Đọc [kiến trúc](docs/ARCHITECTURE.md), [cú pháp](docs/QUERY_DSL.md), [phân quyền](docs/SECURITY.md) và [câu mẫu](docs/EXAMPLES.md).

## Chi phí mỗi lượt

Trường cost trả chi phí ước tính của lần gọi hiện tại, kể cả khi JSON bị từ chối sau khi API trả số token. Áp dụng [giá chuẩn Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview) trực tiếp qua Anthropic. Mỗi triệu token đầu vào, đầu ra và đọc bộ nhớ đệm lần lượt có giá 0,10 USD, 0,50 USD và 0,01 USD. Trên 100.000 token đầu vào, cả ba đơn giá tăng gấp 5. Nếu không có số token đệm riêng, toàn bộ đầu vào tính giá thường. Không yêu cầu ghi bộ nhớ đệm. Không gồm thuế, ưu đãi hoặc phụ phí. USD_VND trong .env mặc định 26000, là tỷ giá minh họa cố định. Khởi động lại sau khi sửa. Thiếu dữ liệu hoặc chưa hỗ trợ bảng giá trả null. JSON thủ công và mô phỏng có chi phí API bằng 0.

## Ba chế độ truy vấn

Mở dashboard, chọn câu hỏi và chạy từng chế độ. Bảng so sánh giữ lượt gần nhất của từng chế độ cho cùng câu hỏi, người dùng và nhà cung cấp. Đổi câu hoặc danh tính sẽ xóa bảng. Mỗi lần bấm chạy có thể phát sinh phí. Mô phỏng dùng mẫu cố định nên chỉ kiểm tra luồng và định tuyến, không dùng để đo token thật.

POST /api/query/natural nhận thêm mode. Giao diện chọn optimized mặc định, API thiếu mode dùng hybrid để tương thích.

- baseline gửi toàn bộ công cụ đã cấp quyền.
- hybrid dùng bộ lọc từ khóa và TF-IDF gốc.
- optimized xử lý thêm một số từ tiếng Việt dễ nhầm khi bỏ dấu và dùng hợp đồng JSON gọn. Các mẫu đơn giản khớp toàn câu được xử lý cục bộ. Bộ nhớ đệm tối đa 256 mẫu trong 10 phút mỗi tiến trình, khóa theo câu nguyên văn, ngữ cảnh, nhà cung cấp, model, địa chỉ và danh sách công cụ. Chỉ lưu lời gọi đã qua kiểm tra và thực thi thành công. Luôn kiểm tra lại quyền và đọc lại DB. Không lưu kết quả học sinh trong cache. Một câu đúng cú pháp vẫn có thể sai ý và được dùng lại. Khởi động lại tiến trình để làm trống cache.

Xem [báo cáo 50 câu](benchmarks/reports/BENCHMARK.md). Chạy `.venv/Scripts/python -m benchmarks.report` để tạo lại báo cáo từ dữ liệu đã lưu, không mất phí. Chạy `.venv/Scripts/python -m benchmarks.benchmark benchmarks/logs/lan-thu-moi.jsonl http://127.0.0.1:8000` để đo lại cả ba chế độ trên máy chủ mới với API thật (có phí). Thêm optimized ở cuối để chỉ đo chế độ Optimized hiện tại. Dùng đường dẫn tệp mới. Tệp đo có cả câu hỏi và kết quả, chỉ dùng dữ liệu giả.
