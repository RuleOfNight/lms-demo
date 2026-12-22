"""Explicit paid benchmark. One cold request per scenario/mode, interleaved."""

import json
import math
import sqlite3
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

import httpx

from backend.storage.db import DB, subjects
from benchmarks import stress

MODES = ["optimized"]


def suite(path=DB):
    cases = [
        (
            u,
            s,
            dict(kind=x)
            if isinstance(x, str)
            else dict(kind="rank", value=x)
            if isinstance(x, list)
            else dict(kind="scalar", value=x),
        )
        for (u, s), x in zip(stress.cases, stress.reference(path), strict=True)
    ]

    def add(prompt, v, user="home1", kind="scalar"):
        cases.append((user, prompt, dict(kind=kind, value=v)))

    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as c:
        events = Counter(c.execute("select enrollment,kind from attendance"))
        notes = Counter(
            e for (e,) in c.execute("select enrollment from teacher_feedback")
        )

        def roster(room=1, term=4):
            rows = []
            for e, n, b in c.execute(
                "select e.id,s.name,b.score from enrollments e join students s on s.id=e.student join student_behavior b on e.id=b.enrollment where e.room=? and e.term=? order by s.id",
                (room, term),
            ):
                g = dict(
                    c.execute(
                        "select s.code,g.score from student_subject_results g join subjects s on g.subject=s.id where g.enrollment=?",
                        (e,),
                    )
                )
                rows.append(
                    dict(
                        g,
                        name=n,
                        behavior=b,
                        absent=events[e, "absent"],
                        late=events[e, "late"],
                        feedback=notes[e],
                        overall=mean(v for v in g.values() if v is not None),
                    )
                )
            return rows

        rows = roster()

        def values(k, rr=rows):
            return [r[k] for r in rr if r[k] is not None]

        def count(k, f, rr=rows):
            return sum(f(v) for v in values(k, rr))

        add("Sĩ số lớp tôi?", len(rows))
        add("Điểm Toán trung bình lớp tôi?", mean(values("math")))
        add(
            "Lớp tôi học kỳ này có bao nhiêu học sinh điểm Toán dưới 5?",
            count("math", lambda x: x < 5),
        )
        add(
            "Lớp tôi có bao nhiêu học sinh điểm Toán từ 8 trở lên?",
            count("math", lambda x: x >= 8),
        )
        add(
            "Có bao nhiêu học sinh nghỉ học trên 3 buổi?",
            count("absent", lambda x: x > 3),
        )
        add(
            "Tôi muốn biết bao nhiêu bạn có điểm Tiếng Anh thấp hơn 6,5?",
            count("english", lambda x: x < 6.5),
        )
        add(
            "Đếm bạn đạt từ 5 đến 7 điểm Lý, tính luôn hai đầu.",
            count("physics", lambda x: 5 <= x <= 7),
        )
        add("Bao nhiêu bạn chưa có điểm môn Hóa?", len(rows) - len(values("chemistry")))
        add("Cao nhất môn Sinh học là mấy điểm?", max(values("biology")))
        add("Lấy điểm thấp nhất Lịch sử, bỏ qua điểm trống.", min(values("history")))
        add("Cho xin điểm bình quân Địa lý của lớp.", mean(values("geography")))
        add(
            "Có bao nhiêu bạn môn Văn không dưới 7 điểm?",
            count("literature", lambda x: x >= 7),
        )
        add(
            "Đếm những bạn có điểm Toán hoặc Tiếng Anh dưới 5.",
            sum(
                any(r[k] != None and r[k] < 5 for k in ("math", "english"))
                for r in rows
            ),
        )
        add(
            "Có mấy bạn Toán và Văn đều trên 7?",
            sum(
                all(r[k] != None and r[k] > 7 for k in ("math", "literature"))
                for r in rows
            ),
        )
        add(
            "Em nào có điểm Anh dưới 6 và nghỉ học ít nhất 2 buổi? Chỉ cần số lượng.",
            sum(
                r["english"] != None and r["english"] < 6 and r["absent"] >= 2
                for r in rows
            ),
        )
        add("Điểm văn minh trung bình của lớp?", mean(values("behavior")))
        add("Có mấy bạn hạnh kiểm dưới 70 điểm?", count("behavior", lambda x: x < 70))
        add("Điểm văn minh cao nhất là bao nhiêu?", max(values("behavior")))
        add(
            "Có bao nhiêu bạn văn minh từ 60 tới 80, kể cả 60 và 80?",
            count("behavior", lambda x: 60 <= x <= 80),
        )
        add(
            "Đếm số bạn điểm văn minh <70 và (Toán <5 hoặc Văn <5).",
            sum(
                r["behavior"] < 70
                and any(r[k] != None and r[k] < 5 for k in ("math", "literature"))
                for r in rows
            ),
        )
        add("Tôi muốn biết tổng số lượt đi muộn của lớp.", sum(values("late")))
        add("Bao nhiêu bạn chưa từng nghỉ học?", count("absent", lambda x: x == 0))
        add("Đi trễ nhiều nhất là mấy lần?", max(values("late")))
        add(
            "co bn ban nghi tren 2 buoi hoac di muon tren 3 lan",
            sum(r["absent"] > 2 or r["late"] > 3 for r in rows),
        )
        add("Trung bình mỗi bạn vắng mấy buổi?", mean(values("absent")))
        add("Tôi muốn xem tổng số nhận xét của giáo viên.", sum(values("feedback")))
        add("Mấy đứa chưa có lời phê nào?", count("feedback", lambda x: x == 0))
        add(
            "Đếm học sinh đã được nhận xét ít nhất hai lần.",
            count("feedback", lambda x: x >= 2),
        )
        add(
            "Có bao nhiêu bạn vừa chưa có nhận xét vừa vắng ít nhất một buổi?",
            sum(not r["feedback"] and r["absent"] >= 1 for r in rows),
        )
        add(
            "ĐTB chung của lớp, tính trung bình các ĐTB chung học kỳ của từng bạn?",
            mean(values("overall")),
        )
        add(
            "Ai có điểm trung bình chung cao nhất? Cho tên và điểm của một bạn.",
            sorted(zip(values("name"), values("overall")), key=lambda x: -x[1])[:1],
            kind="rank",
        )
        add(
            "Top 5 điểm Toán cao nhất, cho tên và điểm, bỏ bạn chưa có điểm.",
            sorted(
                [(r["name"], r["math"]) for r in rows if r["math"] != None],
                key=lambda x: -x[1],
            )[:5],
            kind="rank",
        )
        add(
            "Cho biết điểm trung bình từng môn của lớp tôi.",
            {k: mean(values(k)) for k in subjects},
            kind="group",
        )
        add(
            "Học kỳ 1 năm học 2025-2026 lớp tôi có mấy bạn Toán dưới 5?",
            count("math", lambda x: x < 5, roster(1, 3)),
        )
        add(
            "Đếm số bạn dưới 5 Toán lớp 10A2.",
            count("math", lambda x: x < 5, roster(2)),
            "math",
        )
        add(
            "Tất cả lớp tôi dạy có mấy học sinh điểm Toán từ 8 trở lên?",
            sum(count("math", lambda x: x >= 8, roster(i)) for i in range(1, 4)),
            "math",
        )
        add(
            "Toàn trường có bao nhiêu học sinh?",
            sum(len(roster(i)) for i in range(1, 11)),
            "admin",
        )
        add(
            "Thống kê toàn trường về chuyên cần: có bao nhiêu bạn đi muộn ít nhất 3 lần?",
            sum(count("late", lambda x: x >= 3, roster(i)) for i in range(1, 11)),
            "admin",
        )
        add(
            "Lớp tôi có mấy bạn chưa có điểm Toán?",
            40 - len(values("math", roster(11))),
            "other",
        )
        add(
            "Bao nhiêu bạn có điểm văn minh dưới 65?",
            count("behavior", lambda x: x < 65, roster(2)),
            "home2",
        )
    assert len(cases) == 50
    return cases


def correct(expected, status, rows, error):
    kind = expected["kind"]
    if kind == "deny":
        return status == 403 and rows is None
    if kind == "clarify":
        return status == 422 and "lớp nào" in (error or "") and rows is None
    if status != 200 or not rows:
        return False
    target = expected["value"]
    try:
        if kind == "scalar":
            return len(rows) == 1 and math.isclose(
                rows[0]["value"], target, abs_tol=1e-8
            )
        if kind == "group":
            return (
                len(rows) == len(target)
                and {r["subject"] for r in rows} == set(target)
                and all(math.isclose(r["value"], target[r["subject"]]) for r in rows)
            )
        field = "subject_average" if len(target) == 5 else "overall_average"
        return len(rows) == len(target) and all(
            r["student_name"] == n and math.isclose(r[field], v)
            for r, (n, v) in zip(rows, target)
        )
    except (TypeError, KeyError):
        return False


def run(path, url, modes=MODES):
    with (
        path.open("x", encoding="utf8") as out,
        httpx.Client(base_url=url, timeout=65) as client,
        ThreadPoolExecutor(max_workers=3) as pool,
    ):
        assert client.get("/api/health").json()["provider"] == "openai"
        for i, (user, prompt, expected) in enumerate(suite(), 1):

            def ask(mode):
                start = time.perf_counter()
                response = client.post(
                    "/api/query/natural",
                    params=dict(user=user),
                    json=dict(prompt=prompt, provider="openai", mode=mode),
                )
                elapsed = round((time.perf_counter() - start) * 1000, 2)
                d = response.json()
                assert d.get("mode", mode) == mode
                steps = d.get("stages")
                return dict(
                    i=i,
                    user=user,
                    prompt=prompt,
                    mode=mode,
                    expected=expected,
                    correct=correct(
                        expected, response.status_code, d.get("rows"), d.get("error")
                    ),
                    status=response.status_code,
                    rows=d.get("rows"),
                    error=d.get("error"),
                    route=d.get("routing"),
                    usage=d.get("usage"),
                    cost=d.get("cost"),
                    ms=elapsed,
                    query=steps[4].get("output") if steps else None,
                    call=steps[3].get("output") if steps else None,
                )

            order = modes[i % len(modes) :] + modes[: i % len(modes)]
            for item in pool.map(ask, order):
                print(json.dumps(item, ensure_ascii=False), file=out, flush=True)


if __name__ == "__main__":
    if sys.argv[3:] and sys.argv[3:] != MODES:
        raise SystemExit("Only optimized is supported.")
    run(Path(sys.argv[1]), sys.argv[2])
