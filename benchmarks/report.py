"""Build a comparison from saved observations without making any API call."""

import csv
import json
import math
from statistics import mean, median

from benchmarks.benchmark import correct, suite
from benchmarks.paths import LOGS, REPORTS


def load(name):
    return [
        json.loads(line)
        for line in (LOGS / name).read_text(encoding="utf8").splitlines()
    ]


def summarize(rows):
    ms = sorted(r["ms"] for r in rows)

    def tokens(k):
        return sum((r["usage"] or {}).get(k, 0) for r in rows)

    return dict(
        n=len(rows),
        ok=sum(r["correct"] for r in rows),
        calls=sum(r["route"].get("source") == "model" for r in rows),
        input=tokens("prompt_tokens"),
        output=tokens("completion_tokens"),
        total=tokens("total_tokens"),
        vnd=sum(r["cost"]["usd"] for r in rows) * 26000,
        avg=mean(ms),
        median=median(ms),
        p95=ms[math.ceil(len(ms) * 0.95) - 1],
    )


def build():
    initial = load("benchmark-v2.jsonl")
    final = load("benchmark-final.jsonl")
    warm = load("benchmark-warm.jsonl")
    groups = {
        name: [r for r in initial if r["mode"] == name.lower()]
        for name in ("Baseline", "Hybrid")
    }
    groups["Optimized V2"] = final
    groups["V2 lặp lại"] = warm
    cases = suite()
    for group in groups.values():
        for i, (r, (user, prompt, expected)) in enumerate(
            zip(group, cases, strict=True), 1
        ):
            assert (r["i"], r["user"], r["prompt"]) == (i, user, prompt)
            assert r["correct"] == correct(expected, r["status"], r["rows"], r["error"])
            assert r["cost"] and (
                r["route"].get("source") != "model" or r["usage"]["total_tokens"] > 0
            )
    with open(REPORTS / "comparison.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "STT",
                "Vai trò",
                "Câu hỏi",
                "Chế độ",
                "Đạt",
                "HTTP",
                "Nguồn",
                "Token vào",
                "Token ra",
                "Tổng token",
                "Chi phí VND",
                "Thời gian ms",
                "Tham chiếu",
                "Kết quả",
                "Thông báo",
                "DSL",
            ]
        )
        for i in range(50):
            for k, g in groups.items():
                r = g[i]
                usage = r["usage"] or {}
                w.writerow(
                    [
                        i + 1,
                        r["user"],
                        r["prompt"],
                        k,
                        "Có" if r["correct"] else "Không",
                        r["status"],
                        r["route"].get("source", "Dừng sớm"),
                        usage.get("prompt_tokens", 0),
                        usage.get("completion_tokens", 0),
                        usage.get("total_tokens", 0),
                        round(r["cost"]["usd"] * 26000, 4),
                        r["ms"],
                        json.dumps(r["expected"], ensure_ascii=False),
                        json.dumps(r["rows"], ensure_ascii=False),
                        r["error"],
                        json.dumps(r["query"], ensure_ascii=False),
                    ]
                )
    lines = [
        "# So sánh truy vấn LMS AI trên 50 câu tiếng Việt",
        "",
        "Claude Haiku 5.5 · SQLite giả lập · 5 danh tính · 26.000 ₫/USD. Giá ước tính theo lượng token API báo. Thời gian đo từ máy khách HTTP cục bộ, gồm truyền và đọc phản hồi, không gồm dựng giao diện. P95 dùng thứ hạng gần nhất.",
        "",
    ]
    for title, ids in [
        ("Toàn bộ 50 câu", set(range(1, 51))),
        ("42 câu cùng gọi Claude ở ba chế độ", set(range(1, 51)) - set(range(8, 16))),
    ]:
        lines.extend(
            [
                "## " + title,
                "",
                "|Chế độ|Đạt|Lượt API|Vào|Ra|Tổng token|VND|TB ms|Trung vị ms|P95 ms|",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for name, group in groups.items():
            if len(ids) == 42 and group == warm:
                continue
            s = summarize([r for r in group if r["i"] in ids])
            lines.append(
                (
                    "|"
                    + name
                    + "|{ok}/{n}|{calls}|{input}|{output}|{total}|{vnd:.2f}|{avg:.1f}|{median:.1f}|{p95:.1f}|"
                ).format(**s)
            )
            print(title, name, s)
        lines.append("")
    lines.extend(
        [
            "## Cách đọc",
            "",
            "- Đáp án do Python tính từ bản ghi gốc, độc lập với bộ sinh SQL. Kiểm tra giá trị số, tên và điểm đúng thứ tự trong bảng xếp hạng, đủ các nhóm môn, hoặc phản hồi đúng khi thiếu lớp hay vượt quyền. Đúng kết quả trên một bộ dữ liệu chưa đảm bảo đúng ngữ nghĩa ở mọi bộ dữ liệu.",
            "- Câu 8–10 được kiểm tra trước khi gọi model ở cả ba chế độ. V2 còn xử lý câu 11–15 bằng quy tắc. Không có lượt trúng cache trong ba cột chính. Lượt lặp lại gồm 42 lần dùng lại DSL, 5 quy tắc và 3 lần dừng sớm. Không suy rộng tỷ lệ trúng cache này ra thực tế.",
            "- Vòng đầu chạy song song ba chế độ cho từng câu. V2 đầu đạt 37/50. Sau khi kiểm tra lỗi nhóm điều kiện và sửa hướng dẫn, chạy lại toàn bộ V2 tuần tự trên máy chủ mới, không chọn kết quả tốt nhất từng câu. Baseline và Hybrid giữ số đo vòng đầu. Khác thời điểm và tải nên số đo độ trễ chỉ mang tính tham khảo. Tập thử đã dùng khi tinh chỉnh, cần thêm tập độc lập trước triển khai.",
            "- Baseline trả danh sách thay vì một số ở câu 20, 34, 37. Giá trị hoặc số dòng tương ứng đúng nhưng sai dạng đầu ra. Hybrid sai dạng ở câu 20 và bỏ hoặc hiểu sai điều kiện ở câu 25, 30. V2 đếm 40 học sinh thay vì cộng 71 nhận xét ở câu 36, trả danh sách 11 em thay vì số 11 ở câu 37. Cache lặp lại cả hai lỗi.",
            "- Bảng so sánh không cộng chi phí phiên bản V2 đầu và các yêu cầu chẩn đoán. Xem [chi tiết 200 dòng](comparison.csv), [vòng đầu](../logs/benchmark-v2.jsonl), [V2 sau sửa](../logs/benchmark-final.jsonl), [lặp lại](../logs/benchmark-warm.jsonl).",
            "",
            "## Kết quả từng câu",
            "",
            "|STT|Câu hỏi|Baseline|Hybrid|V2|",
            "|---:|---|---|---|---|",
        ]
    )
    for i, (_, s, _) in enumerate(cases):
        lines.append(
            "|"
            + str(i + 1)
            + "|"
            + s
            + "|"
            + "|".join(
                "Đạt" if g[i]["correct"] else "Sai" for g in list(groups.values())[:3]
            )
            + "|"
        )
    (REPORTS / "BENCHMARK.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    build()
