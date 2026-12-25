import json
import sqlite3
import time
from statistics import mean

import httpx
import pytest

from backend import app as main
from backend import insight
from backend.llm import optimized, providers
from backend.query import executor
from backend.storage import db


@pytest.fixture(scope="module", autouse=True)
def seeded(tmp_path_factory):
    path = tmp_path_factory.mktemp("insight") / "test.db"
    db.seed(path)
    before = executor.engine
    executor.engine = executor.reader(path)
    with sqlite3.connect(path) as conn:
        yield conn
    executor.engine = before


def ask(prompt, user="home1", status=200, provider="mock", **extra):
    body = dict(prompt=prompt, provider=provider, **extra)
    response = main.pipeline(
        "natural", main.identity(user), json.dumps(body).encode(), time.perf_counter()
    )
    data = json.loads(response.body)
    assert response.status_code == status, data
    return data


def cells(data):
    return [[c["text"] for c in row] for row in data["table"]["rows"]]


def show(value):
    return insight.score(value)


def averages(conn, term):
    return dict(
        conn.execute(
            """select e.student, avg(g.score) from enrollments e
            join student_subject_results g on g.enrollment=e.id
            where e.room=1 and e.term=? group by e.student""",
            (term,),
        )
    )


@pytest.mark.parametrize(
    "prompt,kind",
    [
        ("Tình hình lớp tôi kỳ này thế nào?", "overview"),
        ("Lớp mình dạo này học hành sao rồi", "overview"),
        ("Môn nào yếu nhất lớp?", "overview"),
        ("Cô cần lưu ý gì về lớp em?", "overview"),
        ("Lớp tôi so với kỳ trước ra sao?", "compare"),
        ("Vì sao lớp tôi giảm điểm?", "compare"),
        ("So sánh 2025-1 và 2025-2 của lớp tôi", "compare"),
        ("Bạn nào tiến bộ nhất?", "change"),
        ("Bạn nào tụt điểm nhiều nhất so với kỳ trước?", "change"),
        ("Tôi nên quan tâm bạn nào trước?", "attention"),
        ("Em nào cần kèm thêm Toán?", "attention"),
    ],
)
def test_recognised_questions(prompt, kind):
    assert insight.match(prompt) == (kind, True)


def test_ordinary_questions_are_left_alone():
    from backend.llm.examples import questions
    from benchmarks.paths import LOGS

    asked = set(questions)
    for path in LOGS.glob("*.jsonl"):
        for line in path.read_text(encoding="utf8").splitlines():
            asked.add(json.loads(line).get("prompt") or "")
    assert len(asked) > 100
    assert [q for q in asked if insight.match(q) != (None, False)] == []


def test_overview_matches_the_database(seeded):
    data = ask("Tình hình lớp tôi kỳ này thế nào?")
    rows = {row[0]: row[1:] for row in cells(data)}
    now, before = averages(seeded, 4), averages(seeded, 3)
    assert rows["Điểm trung bình chung"][:2] == [
        show(mean(before.values())),
        show(mean(now.values())),
    ]
    assert rows["Điểm trung bình chung"][3] == str(sum(v < 5 for v in now.values()))
    for code, name in db.subjects.items():
        old, new = (
            seeded.execute(
                """select avg(g.score), sum(g.score<5) from enrollments e
                join student_subject_results g on g.enrollment=e.id
                join subjects s on s.id=g.subject
                where e.room=1 and e.term=? and s.code=?""",
                (term, code),
            ).fetchone()
            for term in (3, 4)
        )
        assert rows[name][:2] == [show(old[0]), show(new[0])]
        assert rows[name][3] == str(new[1])
    absent = seeded.execute(
        """select count(*) from attendance a join enrollments e on e.id=a.enrollment
        where e.room=1 and e.term=4 and kind='absent'"""
    ).fetchone()[0]
    assert rows["Tổng số buổi nghỉ"][1] == str(absent)
    assert data["answer"].startswith("Học kỳ này, lớp 10A1 có 40 học sinh")
    assert data["cost"]["usd"] == 0


def test_change_is_ordered_by_the_real_difference(seeded):
    now, before = averages(seeded, 4), averages(seeded, 3)
    moves = sorted((round(now[s], 2) - round(before[s], 2) for s in now), reverse=True)
    up = [row[3] for row in cells(ask("Bạn nào tiến bộ nhất?"))]
    down = [row[3] for row in cells(ask("Bạn nào tụt điểm nhiều nhất?"))]
    parse = lambda t: float(t.replace("−", "-").replace(",", "."))
    assert [parse(x) for x in up] == pytest.approx(moves[:5], abs=0.011)
    assert [parse(x) for x in down] == pytest.approx(moves[::-1][:5], abs=0.011)


def test_attention_order_and_follow_up():
    data = ask("Tôi nên quan tâm bạn nào trước?", thread="a" * 32)
    rows = cells(data)
    signals = [int(row[1]) for row in rows]
    assert len(rows) == 5 and signals == sorted(signals, reverse=True)
    assert "tạm đặt" in data["table"]["note"]
    second = ask("Bạn thứ 2 nghỉ mấy buổi?", thread="a" * 32, context=data["context"])
    absent = [c["name"] for c in data["table"]["columns"]].index("Nghỉ")
    assert str(second["rows"][0]["absence_count"]) == rows[1][absent]


def test_one_subject_only_lists_students_who_need_it():
    data = ask("Em nào cần kèm thêm Toán?")
    assert data["table"]["columns"][2]["name"] == "Điểm Toán"
    for row in cells(data):
        score, change = (
            float(row[i].replace("−", "-").replace(",", ".").replace("—", "0"))
            for i in (2, 4)
        )
        assert score < 5 or change <= -1


def test_named_terms_are_not_called_the_previous_term():
    data = ask("So sánh 2024-1 và 2025-2 của lớp 10A3", "school")
    names = [c["name"] for c in data["table"]["columns"]]
    assert "Học kỳ 1 năm học 2024–2025" in names and "Kỳ trước" not in names
    assert "kỳ trước" not in data["answer"]


def test_permissions():
    assert "10A1" in ask("Tình hình lớp 10A2 thế nào?", status=403)["error"]
    ask("Tình hình chuyên cần lớp 10A1 thế nào?", "math", status=403)
    ask("So sánh 2024-1 và 2025-2 của lớp tôi", status=403)
    assert "lớp nào" in ask("Tình hình lớp thế nào?", "math", status=422)["error"]
    assert "một học sinh" in ask("Bạn An so với kỳ trước thế nào?", status=422)["error"]
    # A Maths teacher sees Maths only, in the table and in the facts.
    data = ask("Tình hình lớp 10A2 kỳ này thế nào?", "math")
    assert [row[0] for row in cells(data)] == ["Toán"]


def test_steps_follow_the_question():
    told = {}
    for question in (
        "Tình hình lớp tôi thế nào?",
        "Lớp tôi so với kỳ trước ra sao?",
        "Bạn nào giảm điểm so với kỳ trước?",
        QUESTION,
    ):
        told[question] = [(s["text"], s.get("detail")) for s in ask(question)["trace"]]
        # The goal and the calculation differ between the four kinds.
    assert len({steps[0] for steps in told.values()}) == 4
    assert len({steps[3] for steps in told.values()}) == 4
    refused = ask("Tình hình lớp 10A2 thế nào?", status=403)["trace"]
    assert refused[-1]["icon"] == "access" and refused[-1]["state"] == "stop"


def test_public_reply_has_no_internal_trace():
    user = main.identity("home1")
    body = json.dumps(dict(prompt="Tôi nên quan tâm bạn nào trước?", provider="mock"))
    response = main.pipeline("natural", user, body.encode(), 0)
    public = json.loads(main.client_result(response, user).body)
    assert set(public) == {
        "answer",
        "operation",
        "table",
        "trace",
        "context",
        "suggestion",
        "ms",
    }


# ---- The model


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.anthropic.com/v1")
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_API_KEY", "test")
    optimized.cache.clear()
    sent, replies = [], []

    def post(url, json=None, **kw):
        sent.append(json)
        name, args = replies.pop(0)
        call = dict(name=name, arguments=__import__("json").dumps(args))
        return httpx.Response(
            200,
            json=dict(
                usage=dict(prompt_tokens=1000, completion_tokens=100),
                choices=[dict(message=dict(tool_calls=[dict(function=call)]))],
            ),
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(providers.httpx, "post", post)
    return sent, replies


QUESTION = "Tôi nên quan tâm bạn nào trước?"


def draft(data, tail=""):
    score, before = data["table"]["rows"][0][2:4]
    return (
        f"Bạn nên xem em [HS1] trước, điểm trung bình chung hiện là {score['text']}, "
        f"kỳ trước là {before['text']}. Bạn có thể trao đổi riêng với em để tìm hiểu thêm. {tail}"
    )


def test_model_gets_no_names_and_its_text_is_checked(model, seeded):
    sent, replies = model
    offline = ask(QUESTION)
    replies += [("write", dict(text=draft(offline)))]
    data = ask(QUESTION, provider="openai")
    name = offline["table"]["rows"][0][0]["text"]
    assert f"em {name} trước" in data["answer"] and "HS1]" not in data["answer"]
    assert "AI viết" in data["table"]["note"]
    assert data["table"]["rows"] == offline["table"]["rows"]
    icons = [s["icon"] for s in data["trace"]]
    assert icons == ["ask", "access", "read", "calc", "write", "check"]
    assert "mã" in data["trace"][4]["detail"] and "đầu" in data["trace"][5]["detail"]
    assert name not in json.dumps(data["trace"], ensure_ascii=False)
    payload = json.dumps(sent, ensure_ascii=False)
    for (student,) in seeded.execute(
        "select distinct s.name from students s join enrollments e on e.student=s.id where e.room=1"
    ):
        assert student not in payload


def test_invented_number_is_retried_then_replaced(model):
    sent, replies = model
    offline = ask(QUESTION)
    bad = ("write", dict(text=draft(offline, "Em đã nghỉ 47 buổi.")))
    replies += [bad, ("write", dict(text=draft(offline)))]
    data = ask(QUESTION, provider="openai")
    assert "47" not in data["answer"] and "47" in sent[1]["messages"][-1]["content"]
    assert data["usage"]["prompt_tokens"] == 2000
    assert "Loại 1 bản nháp" in data["trace"][-1]["detail"]

    replies += [bad, bad]
    data = ask(QUESTION, provider="openai")
    assert data["answer"] == offline["answer"]
    assert "chưa viết được" in data["table"]["note"]
    assert "mẫu" in data["trace"][-1]["detail"]


def test_unreachable_model_is_not_tried_twice(model, monkeypatch):
    offline, calls = ask(QUESTION), []

    def post(url, **kw):
        calls.append(url)
        raise httpx.ConnectTimeout("offline")

    monkeypatch.setattr(providers.httpx, "post", post)
    data = ask(QUESTION, provider="openai")
    assert len(calls) == 1 and data["answer"] == offline["answer"]
    assert "Không kết nối" in data["trace"][-1]["detail"]
    assert "Chưa kết nối" in data["table"]["note"]


def test_unclear_question_is_classified_once(model):
    sent, replies = model
    prompt = "Tôi nên làm gì để lớp học tốt hơn, có gợi ý không?"
    text = "Lớp nhìn chung ổn định. Bạn có thể xem bảng số liệu bên dưới để chọn môn cần ưu tiên, rồi trao đổi với giáo viên bộ môn."
    replies += [("choose", dict(kind="overview")), ("write", dict(text=text))]
    assert ask(prompt, provider="openai")["answer"] == text
    replies += [("write", dict(text=text))]
    ask(prompt, provider="openai")
    assert len(sent) == 3


FACTS = dict(
    general={
        "Lớp": "10A1",
        "Sĩ số": "40",
        "Mức": "tăng 0,06",
        "tổng số buổi nghỉ": "115, kỳ trước 100, tăng 15",
    },
    subjects={
        "Toán": {
            "Điểm trung bình": "5,98",
            "Kỳ trước": "5,85",
            "Thay đổi": "tăng 0,13",
        },
        "Hóa học": {
            "Điểm trung bình": "5,53",
            "Kỳ trước": "6,21",
            "Thay đổi": "giảm 0,68",
        },
    },
    students={"HS1": {"Điểm": "3,20", "Số môn dưới 5": "6"}, "HS2": {"Điểm": "3,73"}},
)
PAD = " Bạn có thể xem thêm bảng số liệu bên dưới trước khi quyết định việc cần làm tiếp theo."


@pytest.mark.parametrize(
    "text,bad",
    [
        ("Lớp 10A1 có Hóa học giảm 0,68, từ 6,21 xuống 5,53.", None),
        ("Môn Toán tăng nhẹ 0,13. Môn này hiện là 5,98.", None),
        ("Tổng số buổi nghỉ tăng từ 100 lên 115.", None),
        ("Hai em [HS1] và [HS2] cần xem trước, điểm 3,20 và 3,73.", None),
        ("Môn Toán giảm 0,68.", "số không khớp"),
        ("Môn Hóa học tăng 0,68.", "sai chiều"),
        ("Môn Hóa học tăng từ 6,21 lên 5,53.", "sai chiều"),
        ("Em [HS1] có điểm 3,73.", "số không khớp"),
        ("Em [HS1] có bảy môn dưới 5.", "số không khớp"),
        ("Em [HS9] cần xem trước.", "mã học sinh"),
        ("Điểm giảm vì nghỉ học nhiều.", "nguyên nhân"),
        ("Việc nghỉ học dẫn đến kết quả thấp.", "nguyên nhân"),
        ("Em [HS1] còn lười học.", "dán nhãn"),
        ("**Hóa học** giảm 0,68.", "định dạng"),
    ],
)
def test_draft_checks(text, bad):
    reason = insight.rejected(text + PAD, FACTS, "compare")
    assert (bad in reason) if bad else reason is None, reason


def test_class_ranking_needs_the_whole_class():
    text = "Em [HS1] có điểm 3,20, thấp nhất lớp." + PAD
    assert "xếp hạng" in insight.rejected(text, FACTS, "attention")
