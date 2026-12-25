import json
import time

import pytest

from backend import app as main
from backend import insight, ranking
from backend import policy as p
from backend.llm import cross, optimized
from tests.test_insight import ask, averages, cells, seeded  # noqa: F401


def model(monkeypatch, *calls):
    """A provider that replies with the given calls, in order."""
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    replies = iter(calls)
    monkeypatch.setattr(
        main.model, "remote", lambda *a: (*next(replies), {"total_tokens": 1})
    )
    optimized.cache.clear()


def values(data):
    return [r["value"] for r in data["rows"]]


def test_is_this_the_weakest_subject(seeded):  # noqa: F811
    scores = dict(
        seeded.execute(
            """select g.subject, avg(g.score) from enrollments e
            join student_subject_results g on g.enrollment=e.id
            where e.room=1 and e.term=4 group by g.subject"""
        )
    )
    data = ask("toán có phải môn học kém nhất của lớp tôi kì này không")
    assert values(data) == pytest.approx(sorted(scores.values()))
    weakest = data["rows"][0]["subject"]
    for key, label in p.subjects.items():
        reply = ask(f"{label} có phải môn thấp nhất của lớp tôi không")["answer"]
        assert reply.startswith("Đúng" if key == weakest else "Không"), reply
    best = ask("môn nào lớp tôi học tốt nhất")
    assert values(best) == values(data)[::-1]
    assert p.subjects[best["rows"][0]["subject"]] in best["answer"].split("(")[0]


def test_sort_the_previous_table_again(monkeypatch):
    first = ask("môn nào lớp tôi học kém nhất")
    again = ask("xếp hạng từ cao xuống thấp đi", context=first["context"])
    assert values(again) == values(first)[::-1]
    back = ask("xếp hạng từ thấp tới cao đi", context=again["context"])
    assert back["rows"] == first["rows"]

    listing = {"op": "list", "fields": ["student_name", "math"], "sort": ["math"]}
    model(monkeypatch, ("query_" + p.P, {**listing, "limit": 5}))
    five = ask("5 bạn điểm Toán thấp nhất", provider="openai")
    assert len(five["rows"]) == 5
    top = ask("xếp từ cao xuống thấp", provider="openai", context=five["context"])
    scores = [r[p.GRADE] for r in top["rows"] if r[p.GRADE] is not None]
    assert len(top["rows"]) > 5 and scores == sorted(scores, reverse=True)

    assert "xếp gì" in ask("xếp hạng từ thấp tới cao đi", status=422)["error"]


def test_class_rank_needs_every_class_of_the_grade():
    data = ask("Lớp 10A1 xếp hạng mấy trong khối?", "school")
    order = [r[p.CLASS] for r in data["rows"]]
    assert len(order) == 10 and values(data) == sorted(values(data), reverse=True)
    assert f"thứ {order.index('10A1') + 1} trong 10 lớp" in data["answer"]
    denied = ask("lớp tôi xếp hạng mấy trong khối", status=403)
    assert "cả khối 10" in denied["error"] and "rows" not in denied
    ask("Lớp 10A1 xếp thứ mấy trong khối?", "math", status=403)
    assert "môn Toán" in ask("Môn nào lớp 10A1 kém nhất?", "math", status=403)["error"]


@pytest.mark.parametrize(
    "prompt",
    [
        "Điểm Toán thấp nhất lớp tôi là bao nhiêu?",
        "Học sinh nào có điểm môn Toán thấp nhất?",
        "Môn nào có hơn 5 em dưới 5 điểm, thấp nhất là bao nhiêu?",
        "Liệt kê 10 học sinh có điểm Toán thấp nhất lớp tôi.",
        "Môn nào giảm nhiều nhất, thấp nhất so với kỳ trước?",
    ],
)
def test_other_questions_are_not_rankings(prompt):
    assert ranking.match(prompt, main.identity("home1"), []) is None


def test_saved_questions_are_not_rankings():
    from backend.llm.examples import questions
    from benchmarks.paths import LOGS

    asked = set(questions)
    for path in LOGS.glob("*.jsonl"):
        for line in path.read_text(encoding="utf8").splitlines():
            asked.add(json.loads(line).get("prompt") or "")
    u = main.identity("home1")
    assert [q for q in asked if ranking.match(q, u, [])] == []


def test_follow_the_lowest_students_of_last_term(seeded):  # noqa: F811
    prompt = "5 học sinh học kém nhất kì trước kì nào thế nào rồi"
    assert insight.match(prompt) == ("track", True)
    before, now = averages(seeded, 3), averages(seeded, 4)
    lowest = sorted(before, key=before.get)[:5]
    data = ask(prompt)
    rows = cells(data)
    assert [r[2] for r in rows] == [insight.score(before[s]) for s in lowest]
    assert [r[1] for r in rows] == [insight.score(now[s]) for s in lowest]
    rose = sum(now[s] > before[s] for s in lowest)
    assert f"{rose} em tăng và {5 - rose} em giảm" in data["answer"]
    three = ask("ba bạn giỏi nhất kỳ trước, kỳ này ra sao?")
    top = sorted(before.values(), reverse=True)[:3]
    assert [r[2] for r in cells(three)] == [insight.score(x) for x in top]
    ask("50 em kém nhất kỳ trước, kỳ này ra sao?", status=422)


@pytest.mark.parametrize(
    "prompt,subjects",
    [
        ("5 học sinh học kém nhất", []),
        ("học sinh học giỏi nhất lớp", []),
        ("học sinh học sinh học kém nhất", ["biology"]),
        ("học sinh có điểm Sinh học dưới 5", ["biology"]),
        ("học sinh giỏi môn sinh học", ["biology"]),
        ("học sinh học kém Toán", ["math"]),
    ],
)
def test_students_are_not_the_subject_biology(prompt, subjects):
    assert cross.intent(prompt, main.identity("home1"), p.P)["subjects"] == subjects


def test_requests_outside_the_data_are_declined(monkeypatch):
    model(monkeypatch, ("unsupported", {}))
    data = ask("vẽ một tòa nhà từ tên học sinh", provider="openai")
    assert "chưa làm được" in data["answer"] and "rows" not in data
    assert data["suggestion"]


def test_a_list_always_has_names(monkeypatch):
    model(monkeypatch, ("query_" + p.P, {"op": "list", "fields": ["class_name"]}))
    for prompt in ("cho xem các em trong lớp", "danh sách lớp tôi"):
        rows = ask(prompt, provider="openai")["rows"]
        assert len(rows) == 40 and all(r[p.NAME] for r in rows)


def test_marks_used_as_conditions_need_no_column(monkeypatch, seeded):  # noqa: F811
    marks = list(p.subjects)
    where = ["OR", *[[k, "eq", 0] for k in marks]]
    fields = ["student_name", *marks]
    model(
        monkeypatch,
        ("query_" + p.P, {"op": "list", "fields": fields, "where": where}),
    )
    data = ask("lớp tôi có ai bị điểm 0 không", provider="openai")
    expected = seeded.execute(
        """select count(distinct e.id) from enrollments e
        join student_subject_results g on g.enrollment=e.id
        where e.room=1 and e.term=4 and g.score=0"""
    ).fetchone()[0]
    assert len(data["rows"]) == expected > 0


def test_technical_faults_stay_with_admin(monkeypatch):
    bad = {"op": "list", "fields": ["student_name"], "sort": ["-math"]}
    model(monkeypatch, *[("query_" + p.P, bad)] * 2)
    body = json.dumps(dict(prompt="xếp loại toán lớp tôi", provider="openai")).encode()
    response = main.pipeline(
        "natural", main.identity("home1"), body, time.perf_counter()
    )
    data = json.loads(response.body)
    assert response.status_code == 422 and data["error"] == main.CONFUSED
    assert any("Môn sắp xếp" in s.get("error", "") for s in data["stages"])
