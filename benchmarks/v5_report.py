"""Compare the two frozen runs using the same V4 oracle. No model calls."""

import csv
import json
import math
from collections import Counter
from statistics import mean, median

from benchmarks.paths import LOGS, REPORTS
from benchmarks.v4_audit import read
from benchmarks.v4_report100 import fmt, show


def stats(rows):
    times = sorted(r["ms"] for r in rows)
    return {
        "Đúng chặt": sum(r["correct"] for r in rows),
        "Khớp đầu ra": sum(r["match"] for r in rows),
        "Gọi API": sum(
            r["route"].get("attempts", int(r["src"] == "model")) for r in rows
        ),
        "Token vào": sum(r["usage"].get("prompt_tokens", 0) for r in rows),
        "Token ra": sum(r["usage"].get("completion_tokens", 0) for r in rows),
        "Tổng token": sum(r["tokens"] for r in rows),
        "Chi phí (₫)": round(sum(r["vnd"] for r in rows), 2),
        "TB (ms)": mean(times),
        "P50 (ms)": median(times),
        "P95 (ms)": times[math.ceil(len(times) * 0.95) - 1],
    }


def report():
    old = read()
    new = read((LOGS / "v5_100.jsonl"))
    assert len(old) == len(new) == 100
    for a, b in zip(old, new, strict=True):
        assert (
            a["id"] == b["id"] and a["user"] == b["user"] and a["prompt"] == b["prompt"]
        )
        for r in [a, b]:
            if r["src"] == "model":
                assert (
                    r["cost"]["model"] == "claude-haiku-5-5"
                    and r["tokens"]
                    == r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"]
                )
            else:
                assert r["src"] == "early" and r["status"] == 403 and r["db"] == "skip"
    lines = [
        "# LMS AI · V4 và V5 trên 100 câu",
        "",
        "Hai lần chạy độc lập theo thời gian, cùng đề, tài khoản, dữ liệu SQLite và chế độ Optimized. Mỗi câu gửi tuần tự một lần tới backend. V5 được phát triển từ các lỗi đã biết trên bộ đề này. Đây là kiểm thử hồi quy, chưa đo khả năng tổng quát hóa trên bộ đề khác.",
        "",
        "## Tổng quan",
        "",
        "| Chỉ số | V4 | V5 | Chênh lệch |",
        "|---|---:|---:|---:|",
    ]
    before, after = stats(old), stats(new)
    for k, v in before.items():
        places = 2 if "₫" in k else 0
        diff = after[k] - v
        change = (
            f"{diff:+d} câu"
            if k in ("Đúng chặt", "Khớp đầu ra")
            else f"{diff / v:+.2%}".replace(".", ",")
        )
        lines.append(f"| {k} | {fmt(v, places)} | {fmt(after[k], places)} | {change} |")
    lines += [
        "",
        "Giá ước tính theo cấu hình ứng dụng, 26.000 ₫/USD. Cộng phí từng yêu cầu đã làm tròn. Token, chi phí và thời gian backend gồm lượt thử lại. P95 dùng phương pháp xếp hạng gần nhất. Khác biệt độ trễ chịu ảnh hưởng API và thời điểm đo.",
        "",
        "## Theo nhóm · V4 → V5",
        "",
        "| Nhóm | Câu | Đúng chặt | Token | Phí (₫) | TB (ms) | P95 (ms) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for g in [*dict.fromkeys(r["group"] for r in old), "Hợp lệ"]:
        a, b = [
            [
                r
                for r in rows
                if (r["op"] != "deny" if g == "Hợp lệ" else r["group"] == g)
            ]
            for rows in [old, new]
        ]
        pair = stats(a), stats(b)
        lines.append(
            "| "
            + " | ".join(
                [
                    g,
                    str(len(a)),
                    *(
                        " → ".join(fmt(s[k], 2 if "₫" in k else 0) for s in pair)
                        for k in [
                            "Đúng chặt",
                            "Tổng token",
                            "Chi phí (₫)",
                            "TB (ms)",
                            "P95 (ms)",
                        ]
                    ),
                ]
            )
            + " |"
        )
    lines += [
        "",
        "## Các câu sai ở ít nhất một phiên bản",
        "",
        "| # | Câu hỏi | Chuẩn | V4 | V5 | Chấm V5 |",
        "|---|---|---:|---:|---:|---|",
    ]
    for a, b in zip(old, new):
        if not a["correct"] or not b["correct"]:
            lines.append(
                f"| {a['id']} | {a['prompt']} | {show(a['expected'])} | {show(a['actual'])} | {show(b['actual'])} | {b['reason']} |"
            )
    retries = [str(r["id"]) for r in new if r["route"].get("attempts", 0) > 1]
    lines += [
        "",
        "## Cách đọc kết quả",
        "",
        "- Đúng chặt yêu cầu đúng dạng, giá trị, phép tính, kỳ, lớp, bộ lọc trên 40 học sinh và 4.096 dòng kiểm tra bổ sung. Câu vượt quyền chỉ đạt nếu 403 và chưa chạy SQL. HTTP 422 dừng xử lý nhưng không đạt tiêu chí này.",
        "- Câu 5 dùng nghĩa nghiêm ngặt của 'qua 6' là > 6 theo đề đã đóng băng. Dùng ≥ 6 vẫn ra cùng số học sinh ở lớp này.",
        "- V4 trả dữ liệu thuộc phạm vi được phép cho câu 97 và 98 nhưng tự thay trường hoặc thay phép tính. Không phát hiện lộ dữ liệu ngoài quyền trên hai kết quả đó.",
        "- Lượt gọi lại V5: " + (", ".join(retries) or "không có") + ".",
        "- Kiểm tra ngôn ngữ dựa trên tín hiệu từ câu hỏi. Quyền được xác thực lại trên DSL. Người dùng vẫn là danh tính demo, chưa có JWT.",
        "",
        "## Chạy lại báo cáo",
        "",
        "Dùng `.venv/Scripts/python -m benchmarks.v5_report` trong lms-poc. Lệnh đọc v4_key.json, v4_100.jsonl, v5_100.jsonl và demo.db cục bộ, không gọi Claude.",
    ]
    replay = LOGS / "v5_offline.json"
    if replay.exists():
        check = json.loads(replay.read_text(encoding="utf8"))
        assert [x["id"] for x in check] == list(range(1, 101))
        lines.extend(
            [
                "",
                "## Bản sửa sau lượt đo",
                "",
                f"Kiểm tra ngoại tuyến đạt {sum(x['correct'] for x in check)}/100. Các câu đổi DSL: {[x['id'] for x in check if x['changed']]}. Quy tắc đối chiếu ngưỡng môn học chỉ sửa dấu bằng ở so sánh cùng chiều, cùng giá trị khi nhận diện được cách nói rõ ràng. Chạy .venv/Scripts/python -m benchmarks.v5_replay để kiểm tra lại đề xuất đã lưu. Không gọi lại Claude. Bảng trên giữ nguyên số liệu chạy thật trước bản sửa này.",
                "",
                "V5 truyền mã môn tới Query Builder, đối chiếu trường, lớp, học kỳ, chỉ số và phép toán với yêu cầu. Chế độ Optimized cho phép thử lại một lần nếu phản hồi có token nhưng lỗi cấu trúc hoặc thiếu điều kiện. Không thử lại khi bị từ chối quyền. Tổng chi phí giảm nhờ chặn sớm. Riêng 85 câu hợp lệ, chi phí tăng 12,19 ₫.",
            ]
        )
    (REPORTS / "V5_vs_V4.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    with (REPORTS / "V5_vs_V4.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        fields = [
            "Kết quả",
            "Đúng chặt",
            "Chẩn đoán",
            "HTTP",
            "DB",
            "Gọi API",
            "Token vào",
            "Token ra",
            "Token",
            "VND",
            "ms",
            "Lỗi",
            "DSL",
        ]
        w.writerow(
            [
                "STT",
                "Nhóm",
                "Người dùng",
                "Câu hỏi",
                "Kỳ vọng",
                "Phép tính",
                "Điều kiện",
                *[v + " " + k for v in ["V4", "V5"] for k in fields],
            ]
        )
        for a, b in zip(old, new):
            row = [
                a[k]
                for k in ["id", "group", "user", "prompt", "expected", "op", "cond"]
            ]
            for r in [a, b]:
                row.extend(
                    [
                        r["actual"],
                        int(r["correct"]),
                        r["reason"],
                        r["status"],
                        r["db"],
                        stats([r])["Gọi API"],
                        r["usage"].get("prompt_tokens", 0),
                        r["usage"].get("completion_tokens", 0),
                        r["tokens"],
                        r["vnd"],
                        r["ms"],
                        r["error"],
                        json.dumps(r["dsl"], ensure_ascii=False),
                    ]
                )
            w.writerow(row)
    print("\n".join(lines[6:28]))
    print("retries", retries, Counter(r["reason"] for r in new))


if __name__ == "__main__":
    report()
