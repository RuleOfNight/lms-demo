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

Màn hình chính mở thẳng vào chat, kèm vài con số của lớp. Bấm vào một dòng để xem danh sách. Nhập câu hỏi hoặc chọn **Câu mẫu**, sau đó nhấn mũi tên gửi hay Enter. Shift + Enter để xuống dòng. Chế độ ngoại tuyến hỗ trợ câu mẫu và hỏi tiếp.

Khi chờ, giao diện hiển thị bước xử lý do máy chủ gửi. **Dừng chờ** ngắt kết nối ở trình duyệt và khôi phục câu hỏi. Yêu cầu đã gửi đến nhà cung cấp vẫn có thể hoàn tất và tính phí. Khi chữ đang hiện dần, nhấn **Hiện toàn bộ** để đọc ngay. Nếu thiết bị bật giảm chuyển động, câu trả lời hiện ngay từ đầu.

Trong lúc chờ, các bước hiện dần theo đúng việc máy chủ đang làm, ví dụ đọc điểm môn nào và có bao nhiêu học sinh khớp. Trả lời xong, các bước thu gọn thành một dòng, bấm vào để xem lại. Bảng kết quả nằm ngay dưới câu trả lời, mỗi trang tối đa 10 dòng, điểm dưới 5 được tô đỏ. Số thứ tự học sinh được giữ liên tục qua các trang để hỏi tiếp. Bấm tiêu đề bảng để thu gọn. Chọn **Admin** ở cuối thanh bên để mở **Bảng điều khiển**, xem 12 bước kỹ thuật, SQL, chi phí, thử JSON hoặc quản lý Dataset V5. **Quản trị trường** là vai trò tra cứu riêng. Bấm **Mở chat** để quay lại hội thoại.

API trả thêm `answer` cùng `rows` sau khi thực thi. [Bước tạo câu trả lời](backend/query/answer.py) diễn đạt kết quả bằng tiếng Việt theo mẫu, không gọi thêm mô hình. Chat và bảng hiển thị điểm với hai chữ số sau dấu phẩy. Dữ liệu trong `rows`, điều kiện lọc và thứ tự xếp hạng vẫn dùng giá trị gốc.

Khi ô chat trống, một câu gợi ý hiện mờ trong ô. Nhấn **Tab** (hoặc chạm nút Tab trên điện thoại) để điền câu đó, sửa nếu cần rồi nhấn Enter để gửi. Gợi ý được tạo theo quy tắc, không gọi mô hình. Danh sách lọc theo điều kiện hiện thêm các chỉ số dùng để lọc, và có mã học sinh khi trùng tên.

## Phân tích, so sánh, gợi ý

Ngoài tra cứu, chatbot trả lời các câu cần nhận định về **một lớp**.

| Dạng câu | Ví dụ |
|---|---|
| Tình hình lớp | “Tình hình lớp tôi kỳ này thế nào?” |
| So với kỳ trước | “Lớp tôi so với kỳ trước ra sao?”, “So sánh 2025-1 và 2025-2 của lớp tôi” |
| Học sinh thay đổi nhiều | “Bạn nào tiến bộ nhất?”, “Bạn nào tụt điểm nhiều nhất?” |
| Học sinh cần quan tâm | “Tôi nên quan tâm bạn nào trước?”, “Em nào cần kèm thêm Toán?” |

Code lấy số, tính và xếp thứ tự. AI chỉ viết lời nhận định, kèm bảng số liệu để đối chiếu. Tên học sinh được thay bằng mã trước khi gửi số liệu cho AI. Câu AI viết bị loại nếu có số không khớp với môn hoặc học sinh đang nói tới, sai chiều tăng giảm, kết luận nguyên nhân hoặc dán nhãn học sinh. Bị loại hai lần thì dùng câu trả lời theo mẫu. Chế độ ngoại tuyến luôn dùng mẫu. Bộ kiểm tra không bắt được mọi nhận định sai, nên giáo viên vẫn cần đọc lại.

Thứ tự “cần quan tâm” dựa trên số dấu hiệu, gồm điểm trung bình dưới 5, từ 3 môn dưới 5, giảm từ 1 điểm, nghỉ từ 4 buổi, đi muộn từ 3 lần và văn minh dưới 70. Các mốc này tạm đặt ở đầu [insight.py](backend/insight.py), cần trường xác nhận. Chưa phân tích riêng một học sinh, so sánh hai lớp hoặc dùng dữ liệu học phí.

## Nhúng vào LMS

Chạy máy chủ rồi mở http://127.0.0.1:8000/demo.html để xem một trang LMS giả đã nhúng chatbot, có cả chế độ Web và App.

**Web** dán hai dòng trước thẻ đóng `body`.

```html
<script src="https://MAY-CHU-CHATBOT/widget.js"></script>
<script>LmsChat.init({ user: "home1" });</script>
```

| Lệnh | Tác dụng |
|---|---|
| `LmsChat.init({ user, position, label })` | Hiện nút chat. `position` là `"right"` hoặc `"left"`, `label` là chữ trên nút |
| `LmsChat.open()`, `close()`, `toggle()` | Mở, đóng, đảo trạng thái khung chat |
| `LmsChat.ask("câu hỏi")` | Mở khung chat và gửi luôn câu hỏi |
| `LmsChat.destroy()` | Gỡ chatbot, dùng khi đăng xuất hoặc đổi tài khoản |

**App** mở `https://MAY-CHU-CHATBOT/embed.html?user=home1` trong WebView.

`user` chỉ dùng cho demo và ai cũng sửa được. Trước khi dùng dữ liệu thật, LMS phải gửi token đã ký để máy chủ chatbot kiểm tra. Mã nguồn nằm ở [widget.js](frontend/public/widget.js), [Embed.tsx](frontend/src/Embed.tsx) và [demo.html](frontend/demo.html).

## Demo gợi ý nhận xét

Chạy máy chủ rồi mở http://127.0.0.1:8000/nhan-xet.html. Đây là bảng nhập điểm của một lớp 3A giả, có ba môn.

- **Gợi ý nhận xét:** AI viết nháp từ mức đạt và những ghi nhận giáo viên đã chọn. Bản nháp nằm riêng, chỉ vào ô nhận xét khi giáo viên bấm dùng. Tên, mã học sinh và điểm số không được gửi đi. Tên bạn cùng lớp trong phần ghi thêm được thay bằng “em”.
- **Kiểm tra trước khi lưu:** mã thường, không gọi AI. Phát hiện điểm và mức mâu thuẫn, nhận xét giống nhau, quá ngắn, nhầm môn, lẫn “em” với “con” và từ ngữ nặng. Các mốc 5 và 7 điểm trong [checks.ts](frontend/src/comments/checks.ts) là tạm đặt, cần trường xác nhận.

Dữ liệu lưu trong trình duyệt, chưa ghi vào LMS. Khi `LLM_PROVIDER=mock`, câu nháp được ghép từ ghi nhận và có nhãn “mô phỏng”. API nằm ở [comments.py](backend/comments.py) và chưa có đăng nhập.

## Thử với ClickHouse

Cần Docker Desktop. Hai lệnh đầu bật ClickHouse rồi chép dữ liệu giả sang. Ba lệnh sau chạy chatbot với ClickHouse ở cổng 8001. Mặc định chatbot vẫn đọc SQLite.

```powershell
docker compose -f clickhouse/docker-compose.yml up -d
.venv/Scripts/python clickhouse/load.py
$env:DATABASE = "clickhouse"
$env:CLICKHOUSE_PASSWORD = "lms-demo-reader"
.venv/Scripts/python -m uvicorn main:app --port 8001
```

`/api/health` cho biết đang dùng database nào. Có thể đặt các biến này trong `.env` theo mẫu `.env.example`. [compiler.py](backend/query/compiler.py) tạo cùng một dạng SQL cho cả hai database, [clickhouse.py](backend/query/clickhouse.py) gửi SQL kèm tham số qua HTTP. Tài khoản phải có `readonly = 1` và `join_use_nulls = 1`, nếu không chatbot từ chối chạy. [test_clickhouse.py](tests/test_clickhouse.py) so kết quả hai bên và tự bỏ qua khi ClickHouse chưa bật. Trang quản lý Dataset vẫn đọc cấu trúc bảng từ SQLite, vì ClickHouse không khai báo khóa ngoại.

Mở http://127.0.0.1:8123/play để gõ SQL, đăng nhập bằng `lms_reader` / `lms-demo-reader` (chỉ đọc). Cổng chỉ mở cho máy này và mật khẩu chỉ dùng cho demo. Mỗi lần chạy, [load.py](clickhouse/load.py) xóa và tạo lại database `lms_demo`.

## Thử với PostgreSQL và RLS

Cần Docker Desktop. Ở chế độ này PostgreSQL quyết định ai đọc được gì, thay cho phần khai báo trong [policy.py](backend/policy.py).

```powershell
docker compose -f postgres/docker-compose.yml up -d
.venv/Scripts/python postgres/load.py
$env:DATABASE = "postgres"
$env:POSTGRES_URL = "postgresql+psycopg://lms_chatbot:lms-demo-chatbot@127.0.0.1:5433/lms"
.venv/Scripts/python -m uvicorn main:app --port 8003
```

- **Table permission:** mỗi vai trò là một role PostgreSQL, được `GRANT` từng bảng. Thiếu quyền trên bảng nào thì công cụ tương ứng không được đưa cho AI.
- **RLS:** policy lọc theo trường, lớp, kỳ và môn dựa trên bảng phân công giáo viên.
- **Mỗi truy vấn** chạy trong một transaction chỉ đọc, đặt `app.user_id` và role của người hỏi rồi mới đọc dữ liệu. Xem [postgres.py](backend/query/postgres.py).

Thử thu hồi quyền khi chatbot đang chạy, rồi hỏi “Những học sinh nào có từ 2 lần đi học muộn trở lên?” bằng GVCN 10A1. Chatbot sẽ từ chối. Đổi thành `GRANT ... TO` để trả lại quyền.

```powershell
docker exec lms-postgres psql -U lms_admin -d lms -c "REVOKE SELECT ON attendance FROM lms_homeroom"
```

Toàn bộ quyền nằm trong [security.sql](postgres/security.sql). Đây là policy giả định, cần thay bằng policy thật của công ty. [test_postgres.py](tests/test_postgres.py) kiểm tra database tự chặn khi bỏ bộ lọc của ứng dụng, và tự bỏ qua khi PostgreSQL chưa bật. Mỗi lần chạy, [load.py](postgres/load.py) xóa và tạo lại dữ liệu demo. Cổng chỉ mở cho máy này và mật khẩu chỉ dùng cho demo.

## Hỏi tiếp

Thử với GVCN 10A1 ở chế độ ngoại tuyến.

1. “Học sinh nào điểm thấp nhất lớp?” sẽ tìm học sinh có điểm trung bình chung thấp nhất.
2. “Thế điểm Toán của bạn ấy bao nhiêu?” sẽ tra điểm Toán của đúng học sinh đó, kể cả khi trùng tên.
3. “Còn môn Văn?” sẽ đổi môn. “Còn học kỳ trước?” sẽ giữ môn và đổi kỳ.

Sau một danh sách, có thể hỏi “Điểm Toán của bạn thứ 2?”. Nếu chỉ nói “bạn ấy”, chatbot sẽ hỏi lại số thứ tự. Sau thống kê “Lớp tôi học kỳ này có bao nhiêu học sinh điểm Toán dưới 5?”, thử “Còn môn Văn?” để giữ lớp, kỳ và điều kiện dưới 5.

Chọn **Cuộc trò chuyện mới** trên thanh bên trái để bắt đầu. Lịch sử lưu trong IndexedDB của trình duyệt, tách theo vai trò, trường và phạm vi truy cập. Tìm theo tiêu đề hoặc nội dung, chọn đoạn chat cũ để hỏi tiếp, dùng nút **…** để đổi tên hoặc xóa. **Bỏ ngữ cảnh** giữ nguyên tin nhắn và bảng. Ngữ cảnh hỏi tiếp lưu riêng trong `data/conversation.db`. Không đồng bộ lịch sử giữa các thiết bị.

Trên điện thoại, mở thanh bên từ góc trên bên trái. Chọn hồ sơ ở cuối thanh để đổi vai trò. Có sáu giao diện là **Tối giản** (nền giấy, không cảnh nền), **Bùng nổ** (vụ nổ màu kiểu mở màn phim), **Ban ngày** (mặc định), **Ban đêm**, **Cực quang tối** và **Cực quang sáng**. Đổi bằng sáu ô nhỏ cuối thanh bên hoặc trong **Cài đặt** (nút bánh răng), nơi cũng đổi nguồn trả lời. Cảnh nền dừng lại khi đang đọc hội thoại, khi máy yếu hoặc khi bật giảm chuyển động. Trình duyệt ghi nhớ lựa chọn này.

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

Trong phản hồi Admin, trường cost trả chi phí ước tính của lần gọi hiện tại, kể cả khi JSON bị từ chối sau khi API trả số token. Áp dụng [giá chuẩn Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview) trực tiếp qua Anthropic. Mỗi triệu token đầu vào, đầu ra và đọc bộ nhớ đệm lần lượt có giá 0,10 USD, 0,50 USD và 0,01 USD. Trên 100.000 token đầu vào, cả ba đơn giá tăng gấp 5. Nếu không có số token đệm riêng, toàn bộ đầu vào tính giá thường. Không yêu cầu ghi bộ nhớ đệm. Không gồm thuế, ưu đãi hoặc phụ phí. USD_VND trong .env mặc định 26000, là tỷ giá minh họa cố định. Khởi động lại sau khi sửa. Thiếu dữ liệu hoặc chưa hỗ trợ bảng giá trả null. JSON thủ công và mô phỏng có chi phí API bằng 0.

## Optimized V5

`POST /api/query/natural` chỉ hỗ trợ `mode: "optimized"`. Có thể bỏ trường này. Các mẫu đơn giản khớp toàn câu được xử lý cục bộ. Bộ nhớ đệm lưu tối đa 256 lời gọi hợp lệ trong 10 phút mỗi tiến trình. Mỗi lượt đều kiểm tra lại quyền và đọc lại dữ liệu.

[Báo cáo 50 câu](benchmarks/reports/BENCHMARK.md) ghi lại phép so sánh trước đây. Các vai trò ngoài Admin hiện chỉ nhận kết quả nghiệp vụ, nên tệp đo mới của những vai trò này không có chi phí, token và chi tiết định tuyến.
