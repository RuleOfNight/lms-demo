# Cú pháp truy vấn JSON

```json
{
  "dataset":"student_performance",
  "operation":"list",
  "scope":"my_homeroom",
  "period":"current_semester",
  "fields":["student_name","behavior_score"],
  "filters":{"logic":"AND","conditions":[
    {"field":"behavior_score","operator":"lt","value":70},
    {"logic":"OR","conditions":[
      {"field":"subject_average","subject":"math","operator":"lt","value":5},
      {"field":"subject_average","subject":"literature","operator":"lt","value":5}
    ]}
  ]},
  "order_by":[{"field":"behavior_score","direction":"asc"}],
  "limit":20
}
```

Bắt buộc có dataset, operation, scope, period. Không chấp nhận khóa lạ. Xem /api/catalog?user=home1 để biết trường, /api/tools?user=home1 để xem lược đồ.

- student_performance kết hợp điểm với chỉ số được cấp. student_behavior có behavior_score, student_attendance có absence_count và late_count, teacher_feedback có feedback_count. Mọi tập có student_name và class_name.
- scope theo [vai trò](SECURITY.md). selected_class cần class_name ở gốc. period nhận current_semester hoặc 2024-1, 2024-2, 2025-1, 2025-2.
- list yêu cầu fields. Khi chọn subject_average cần subject ở gốc. Mỗi điều kiện subject_average cũng phải có subject riêng. Mã môn gồm math, literature, english, physics, chemistry, biology, history, geography.
- count đếm học sinh phân biệt. grouped_count cần group_by. avg, min, max, sum cần metric dạng số và có thể nhóm. group_by nhận class_name, student_name hoặc subject. Nhóm theo tên sẽ gộp người trùng tên. Nhóm theo môn chỉ dùng với metric subject_average và bỏ subject ở gốc.
- filters gồm logic AND hoặc OR và conditions không rỗng. Chuỗi nhận eq, ne, in. Số nhận thêm gt, gte, lt, lte, between, is_null, is_not_null. in nhận danh sách 1–30 giá trị, between nhận hai đầu mút tăng dần và tính cả hai. Kiểm tra NULL bỏ value. Điểm môn từ 0 đến 10, điểm văn minh nguyên từ 0 đến 100, số đếm nguyên không âm. NULL khác điểm 0 và bị bỏ qua khi tính trung bình.
- order_by là danh sách cột đầu ra với direction asc hoặc desc. Cột kết quả tổng hợp tên value. NULL xếp cuối. Mặc định tối đa 200 dòng, 3 chiều nhóm, 20 điều kiện, 3 tầng nhóm kể cả gốc. Cấu hình qua .env.example.

Ví dụ tính trung bình từng môn

```json
{"dataset":"student_performance","scope":"my_homeroom","period":"current_semester","operation":"avg","metric":"subject_average","group_by":["subject"]}
```

overall_average là trung bình cộng không trọng số các môn có điểm trong kỳ của từng học sinh, tính cả điểm 0. Nếu chưa có môn nào có điểm, kết quả là NULL. Không truyền subject. Chỉ dùng khi có quyền xem toàn bộ môn. Câu mẫu 19 lấy một người, nếu bằng điểm thì ưu tiên mã học sinh nhỏ nhất.

## Giao thức rút gọn V2

Chỉ dùng giữa provider và backend ở chế độ optimized. API thủ công vẫn dùng Query chuẩn. Ví dụ đối số cho query_student_performance

```json
{"op":"count","where":["AND",["math","lt",5],["behavior_score","lt",70]]}
```

Tên hàm xác định dataset. Mặc định dùng phạm vi của vai trò và kỳ hiện tại. room yêu cầu selected_class. where nhận nhóm AND hoặc OR, danh sách điều kiện ngầm định AND, hoặc một điều kiện đơn. Mỗi điều kiện dùng mã môn hoặc tên trường, toán tử và giá trị nếu cần. fields chọn cột, metric chọn chỉ số, group chỉ định chiều nhóm, sort dùng tiền tố - cho giảm dần. all_subjects dùng với metric và group theo subject. Sau khi mở rộng, toàn bộ DSL phải qua cùng lớp kiểm tra với JSON thủ công.
