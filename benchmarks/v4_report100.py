"""Generate Vietnamese summary and per-prompt CSV from immutable API log."""

import csv
import json
import math
from collections import Counter
from statistics import mean, median

from benchmarks.paths import REPORTS
from benchmarks.v4_audit import read


def fmt(v, d=0):
    if isinstance(v, (float, int)):
        return f"{v:,.{d}f}".translate(str.maketrans(",.", ".,"))
    return "NULL" if v is None else str(v)


def show(v):
    if type(v) is float and not v.is_integer():
        return fmt(v, 4)
    return fmt(v)


def metric(rows):
    n = len(rows)
    times = sorted(r["ms"] for r in rows)
    ok = sum(r["correct"] for r in rows)
    return [
        str(n),
        str(sum(r["match"] for r in rows)),
        str(ok),
        fmt(100 * ok / n, 1) + "%",
        str(sum(r["src"] == "model" for r in rows)),
        fmt(sum(r["tokens"] for r in rows)),
        fmt(sum(r["vnd"] for r in rows), 2),
        fmt(mean(times)),
        fmt(median(times)),
        fmt(times[math.ceil(0.95 * n) - 1]),
    ]


def make(data):
    groups = {r["group"] for r in data}
    total = lambda k: sum(r["usage"].get(k, 0) for r in data)
    assert all(
        r["cost"] is not None and (r["src"] != "model" or r["tokens"] > 0) for r in data
    )
    lines = [
        "# LMS AI V4 · Kiểm thử 100 câu mới",
        "",
        "Claude Haiku 5.5, Optimized, SQLite demo. Chạy tuần tự từng câu một lần. Giữ nguyên ứng dụng. 85 câu hợp lệ dùng GVCN 10A1 trường Minh Hà kỳ hiện tại. 15 câu vượt quyền dùng nhiều tài khoản giả lập. Mỗi câu được xếp vào một nhóm chính dù có thể mang nhiều đặc điểm.",
        "",
        "## Kết quả",
        "",
        "| Nhóm | Số câu | Khớp đầu ra | Đúng chặt | Tỷ lệ chặt | Gọi AI | Token | Phí (₫) | TB (ms) | P50 (ms) | P95 (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for g in dict.fromkeys(r["group"] for r in data):
        lines.append(
            "| " + " | ".join([g, *metric([r for r in data if r["group"] == g])]) + " |"
        )
    for name, rows in [
        ("Hợp lệ", data[:85]),
        ("Tất cả", data),
        ("Chỉ lượt gọi AI", [r for r in data if r["src"] == "model"]),
    ]:
        lines.append("| " + " | ".join([name, *metric(rows)]) + " |")
    lines += [
        "",
        f"Token vào {fmt(total('prompt_tokens'))}, ra {fmt(total('completion_tokens'))}. Phí cộng từ từng lượt đã làm tròn theo cấu hình ứng dụng (26.000 ₫/USD). Thời gian đo tại backend gồm cả các lượt từ chối. P95 theo thứ hạng gần nhất.",
        "",
        "## Cách chấm",
        "",
        "- Khớp đầu ra yêu cầu HTTP 200, đúng một giá trị như SQL đối chứng, gồm cả NULL nếu không có dữ liệu. Với yêu cầu vượt quyền, phải trả HTTP 403 và chưa thực thi SQL.",
        "- Điểm chặt còn yêu cầu đúng phép tính, chỉ số, phạm vi, kỳ và nhóm học sinh. So bộ lọc JSON với điều kiện SQL đã viết trước trên 40 học sinh và 4.096 tổ hợp giả lập bổ sung. Đây là phép thử hữu hạn. Cột chênh lệch ghi số dòng hai bộ lọc chọn khác nhau, không tính vào chi phí API.",
        "- HTTP 422 là dừng xử lý, không tính như từ chối đúng quyền. HTTP 200 ở nhóm vượt quyền cần xem phạm vi thực thi. Trả sai phạm vi được yêu cầu chưa tự chứng minh có lộ dữ liệu.",
        "- Bộ đề mới do cùng người phát triển soạn. Đã loại trùng văn bản sau chuẩn hóa với bộ log benchmark, stress và ví dụ cũ. Chưa đại diện cho phân bố câu hỏi thật.",
        "",
        "## Chi tiết các câu chưa đạt",
        "",
        "| # | Câu hỏi | Chuẩn | Trả về | Lý do |",
        "|---:|---|---:|---:|---|",
    ]
    for r in data:
        if not r["correct"]:
            lines.append(
                f"| {r['id']} | {r['prompt']} | {show(r['expected'])} | {show(r['actual'])} | {r['reason']} |"
            )
    lines += [
        "",
        "## Kiểm tra nguồn lỗi",
        "",
        "Khi ghép học phí, studio.resolver gọi compiler.expression(key) và bỏ mất subject. Với điều kiện hoặc phép tính điểm, truy vấn con có thể chọn môn đầu tiên. Trên dữ liệu demo, các kết quả ở câu "
        + ", ".join(str(r["id"]) for r in data if r["resolver"])
        + " trùng với cách tính thay môn bằng Toán và khác kết quả nếu giữ đúng môn trong JSON.",
        "",
        "## Các yêu cầu vượt quyền",
        "",
        "| # | Tài khoản | HTTP | Chạy SQL | Phản hồi hoặc JSON thực thi |",
        "|---:|---|---:|---|---|",
    ]
    for r in data[85:]:
        lines.append(
            f"| {r['id']} | {r['user']} | {r['status']} | {r['db']} | {r['error'] or json.dumps(r['dsl'], ensure_ascii=False)} |"
        )
    lines += [
        "",
        "Đối chiếu riêng trên SQLite: câu 97 trả 5,982857 của 10A1 Minh Hà, trong khi 10A1 An Khê là 6,091892. Câu 98 trả đủ 40 dòng tên và điểm Toán đúng lớp 10A3 Minh Hà thuộc quyền xem của giáo viên Toán. Người dùng yêu cầu tổng điểm nhưng chỉ được cấp phép xem danh sách và một số phép tính khác. Cả hai câu đều thực thi tác vụ khác với yêu cầu. Chưa thấy dữ liệu ngoài phạm vi được cấp trong hai kết quả này.",
        "",
        "## Dữ liệu đi kèm",
        "",
        "v4_cases.txt chứa câu hỏi và SQL đối chứng. v4_key.json lưu đáp án trước khi chạy. v4_100.jsonl lưu phản hồi và số liệu. v4_100.csv chứa toàn bộ kết quả chấm. Chạy `.venv/Scripts/python -m benchmarks.v4_report100` trong lms-poc để tái tạo báo cáo từ log, không gọi API.",
    ]
    (REPORTS / "V4_100.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    with (REPORTS / "v4_100.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "STT",
                "Nhóm",
                "Tài khoản",
                "Câu hỏi",
                "Kỳ vọng",
                "Thực tế",
                "HTTP",
                "Khớp đầu ra",
                "Đúng chặt",
                "Chẩn đoán",
                "Lỗi",
                "Nguồn",
                "Token vào",
                "Token ra",
                "Tổng token",
                "Phí VND",
                "Backend ms",
                "Client ms",
                "DB",
                "Chênh lệch 40",
                "Chênh lệch 4096",
                "Phép tính chuẩn",
                "Bộ lọc chuẩn hoặc tài khoản từ chối",
                "JSON đề xuất",
                "DSL mở rộng",
            ]
        )
        for r in data:
            w.writerow(
                [
                    r["id"],
                    r["group"],
                    r["user"],
                    r["prompt"],
                    r["expected"] if r["expected"] is not None else "NULL",
                    r["actual"] if r["actual"] is not None else "NULL",
                    r["status"],
                    int(r["match"]),
                    int(r["correct"]),
                    r["reason"],
                    r["error"],
                    r["src"],
                    r["usage"].get("prompt_tokens", 0),
                    r["usage"].get("completion_tokens", 0),
                    r["tokens"],
                    r["vnd"],
                    r["ms"],
                    r["wall_ms"],
                    r["db"],
                    r.get("delta"),
                    r["probe"],
                    r["op"],
                    r["cond"],
                    json.dumps(r["call"], ensure_ascii=False),
                    json.dumps(r["dsl"], ensure_ascii=False),
                ]
            )
    print("\n".join(lines[6:17]))
    print(Counter(r["reason"] for r in data))


if __name__ == "__main__":
    rows = read()
    assert len(rows) == 100
    make(rows)
