"""Offline SQL oracle. Pass --live to request ten queries using configured API."""

import json
import sqlite3
import sys

import httpx

from backend.storage.db import DB
from benchmarks.paths import LOGS

cases = [
    (
        "hoc phi lop tui con no tu 500k den 1tr tinh ca 2 dau, may ban?",
        "count(*)",
        "debt between 500000 and 1000000",
    ),
    (
        "Học phí ấy, bỏ mấy đứa đóng đủ ra, bình quân mỗi đứa còn thiếu bao nhiêu?",
        "avg(debt)",
        "debt>0",
    ),
    (
        "Đừng đếm người nha, cộng hộ học phí ĐÃ NỘP của tụi còn nợ đúng 1 củ.",
        "sum(paid)",
        "debt=1000000",
    ),
    (
        "Học phí lớp mình đứa nào còn thiếu thì kệ, chốt số bạn đã đóng đủ thôi!",
        "count(*)",
        "debt=0",
    ),
    (
        "Nợ học phí mà Toán vẫn ngon, từ 8 trở lên ấy, có mấy đứa?",
        "count(*)",
        "debt>0 and math>=8",
    ),
    (
        "Team Toán dưới 5 đang thiếu tổng cộng bao nhiêu tiền học? Hỏi tiền nha.",
        "sum(debt)",
        "math<5",
    ),
    (
        "Mấy bạn hết nợ học phí rồi mà nghỉ học ít nhất 2 buổi, đếm coi?",
        "count(*)",
        "debt=0 and absent>=2",
    ),
    (
        "Vừa nợ học phí trên 500k vừa đi trễ ít nhất 1 lần, lớp tui bao nhiêu em?",
        "count(*)",
        "debt>500000 and late>=1",
    ),
    (
        "Trong đám nợ học phí, ai Toán dưới 6 HOẶC nghỉ từ 2 buổi thì tính, trùng chỉ tính 1. Bao nhiêu bạn?",
        "count(*)",
        "debt>0 and (math<6 or absent>=2)",
    ),
    (
        "Không nghỉ buổi nào, Toán từ 7 đổ lên mà vẫn nợ học phí thì cả nhóm nợ tổng nhiêu?",
        "sum(debt)",
        "absent=0 and math>=7 and debt>0",
    ),
]
base = """WITH roster AS (
SELECT b.balance_vnd debt, b.received_vnd paid, g.score math,
(SELECT count(*) FROM attendance a WHERE a.enrollment=e.id AND a.kind='absent') absent,
(SELECT count(*) FROM attendance a WHERE a.enrollment=e.id AND a.kind='late') late
FROM enrollments e JOIN classes c ON e.room=c.id
JOIN billing_term_snapshot b ON b.registration_id=e.id
LEFT JOIN student_subject_results g ON g.enrollment=e.id AND g.subject=1
WHERE c.school=1 AND c.name='10A1' AND e.term=4)
"""
if __name__ == "__main__":
    from datetime import datetime

    output = LOGS / (
        "tuition-run-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".jsonl"
    )
    if "--live" in sys.argv:
        print(output)
    with (
        sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as db,
        httpx.Client(timeout=60) as client,
    ):
        for i, (prompt, metric, where) in enumerate(cases, 1):
            expected = db.execute(
                base + "SELECT " + metric + " FROM roster WHERE " + where
            ).fetchone()[0]
            if "--live" not in sys.argv:
                print(i, expected)
                continue
            response = client.post(
                "http://127.0.0.1:8000/api/query/natural?user=home1",
                json={"mode": "optimized", "prompt": prompt, "provider": "openai"},
            )
            out = response.json()
            steps = out.get("stages")
            row = dict(
                i=i,
                prompt=prompt,
                expected=expected,
                status=response.status_code,
                actual=out.get("rows"),
                error=out.get("error"),
                route=out.get("routing"),
                call=steps[3].get("output") if steps else None,
                query=steps[4].get("output") if steps else None,
                usage=out.get("usage"),
                cost=out.get("cost"),
                ms=out["ms"],
            )
            with output.open("a", encoding="utf8") as f:
                print(json.dumps(row, ensure_ascii=False), file=f)
            print(
                i,
                expected,
                response.status_code,
                str(row["actual"])[:65],
                row["error"],
                flush=True,
            )
