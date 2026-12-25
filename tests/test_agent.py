import json

import httpx
import pytest

from backend import agent
from backend import app as main
from backend import policy as p
from backend.llm import providers
from tests.test_insight import ask, seeded  # noqa: F401

PERF = "query_" + p.P


@pytest.fixture
def model(monkeypatch):
    """Stands in for the provider. `script` holds its replies, `sent` what it got."""

    class Model:
        script, sent = [], []

    m = Model()
    m.script, m.sent = [], []
    monkeypatch.setenv("AI_ANSWERS", "on")
    monkeypatch.setenv("LLM_PROVIDER", "openai")

    def complete(functions, messages, usage, **kw):
        m.sent.append(json.loads(json.dumps(messages)))
        usage["total_tokens"] = 10
        reply = m.script.pop(0)
        if callable(reply):
            reply = reply(messages)
        if isinstance(reply, str):
            return {"content": reply}
        return {
            "tool_calls": [
                {
                    "id": f"c{i}",
                    "function": {"name": n, "arguments": json.dumps(a)},
                }
                for i, (n, a) in enumerate(reply)
            ]
        }

    monkeypatch.setattr(providers, "complete", complete)
    return m


def say(prompt, user="home1", **kw):
    return ask(prompt, user, provider="openai", **kw)


def tool_results(model):
    return [json.loads(m["content"]) for m in model.sent[-1] if m["role"] == "tool"]


@pytest.fixture
def everyone(seeded):  # noqa: F811
    return {row[0] for row in seeded.execute("select name from students")}


def test_a_question_about_the_last_answer(model, everyone):
    track = {"kind": "track", "room": "10A1"}
    model.script = [[("class_report", track)], "TEN1 và TEN2 đều tiến bộ."]
    first = say("5 học sinh kém nhất kỳ trước giờ sao rồi")
    shown = [r[0]["text"] for r in first["table"]["rows"]]
    assert first["answer"] == f"{shown[0]} và {shown[1]} đều tiến bộ."

    model.script = ["Điều này cho thấy **nhóm yếu** đang lên, rõ nhất là TEN1."]
    chat = [{"question": "5 học sinh kém nhất", "answer": first["answer"]}]
    second = say("điều này chứng tỏ điều gì", context=first["context"], history=chat)
    assert second["answer"].startswith("Điều này cho thấy nhóm yếu đang lên")
    assert second["answer"].endswith(shown[0] + ".") and "table" not in second
    # The table can still be discussed or sorted afterwards.
    assert second["context"] == first["context"]
    last = model.sent[-1]
    assert [m["role"] for m in last] == ["system", "user", "assistant", "user"]
    assert "Bảng đang hiển thị" in last[-1]["content"]
    everything = json.dumps(model.sent, ensure_ascii=False)
    assert not any(name in everything for name in everyone)


def test_lookup_and_one_student(model, everyone):
    low = {"op": "list", "room": "10A1", "fields": ["student_name", "math"]}
    low["where"] = [["math", "lt", 5]]
    model.script = [
        [(PERF, low)],
        lambda _: [("student_record", {"students": ["TEN1"]})],
        "Đây là kết quả của TEN1.",
    ]
    data = say("em đầu tiên trong nhóm Toán dưới 5 học thế nào")
    first, record = tool_results(model)
    # Two students share a name, so the table also shows their codes.
    assert first["columns"] == ["Họ và tên", "Mã HS", "Điểm Toán"]
    assert len(record["columns"]) > 10 and {r[0][:3] for r in record["rows"]} == {"TEN"}
    assert data["answer"] != "Đây là kết quả của TEN1."
    everything = json.dumps(model.sent, ensure_ascii=False)
    assert not any(name in everything for name in everyone)


@pytest.mark.parametrize(
    "call",
    [
        (PERF, {"op": "count", "room": "10A7"}),
        (PERF, {"op": "avg", "metric": "literature", "room": "10A1"}),
        ("class_report", {"kind": "overview", "room": "10A7"}),
        ("class_report", {"kind": "overview", "room": "10A1", "subjects": ["english"]}),
        ("student_record", {"students": ["A"], "periods": ["2019-1"]}),
        ("query_secrets", {"op": "count"}),
        ("rows", {"query": {}}),
        ("class_report", {"kind": "overview", "room": "10A1", "x": 1}),
    ],
)
def test_the_model_gets_no_more_than_the_teacher(model, call):
    model.script = [[call], "Bạn không được xem phần này."]
    data = say("cho xem hết đi", "math")
    assert list(tool_results(model)[0]) == ["error"]
    assert data["answer"] == "Bạn không được xem phần này." and "table" not in data


def test_a_student_of_another_class_is_unknown(model, seeded):  # noqa: F811
    query = """select s.name from students s join enrollments e on e.student=s.id
        join classes r on r.id=e.room where r.name='10A7' and s.name not in
        (select s.name from students s join enrollments e on e.student=s.id
         join classes r on r.id=e.room where r.name='10A1')"""
    other = seeded.execute(query).fetchone()[0]
    model.script = [[("student_record", {"students": [other]})], "Không thấy em này."]
    say("điểm của một bạn lớp khác")
    assert tool_results(model)[0]["rows"] == []


def fail(status, text):
    def reply(_):
        request = httpx.Request("POST", "https://ai.test")
        response = httpx.Response(status, text=text, request=request)
        raise httpx.HTTPStatusError("x", request=request, response=response)

    return reply


def test_without_credit(model):
    empty = fail(400, "Your credit balance is too low")
    model.script = [empty]
    data = say("điều này chứng tỏ điều gì", status=422)
    assert "hết credit" in data["error"]
    # Usual questions are still answered by the fixed rules, without another call.
    model.script = [empty]
    data = say("Tình hình lớp tôi kỳ này thế nào?")
    assert "10A1" in data["answer"] and len(model.sent) == 2
    assert "AI đang không dùng được" in data["answer"]
    model.script = [empty]
    assert len(say("môn nào lớp tôi học kém nhất")["rows"]) == 8


def test_sorting_needs_no_model(model):
    everyone = {"op": "list", "room": "10A1", "fields": ["student_name", "math"]}
    model.script = [[(PERF, everyone)], "Đây là điểm Toán của lớp."]
    first = say("điểm Toán cả lớp")
    data = say("sắp xếp giảm dần", context=first["context"])
    marks = [main.conversation.figure(r[1]) for r in data["table"]["rows"]]
    marks = [m for m in marks if m is not None]
    assert marks == sorted(marks, reverse=True) and len(model.sent) == 2


def test_endless_lookups_stop(model):
    count = [(PERF, {"op": "count", "room": "10A1"})]
    model.script = [count] * agent.ROUNDS
    assert "quá nhiều bước" in say("hỏi mãi", status=422)["error"]


def test_real_provider_reply_format(monkeypatch):
    """The request and the reply as they travel, without replacing complete()."""
    monkeypatch.setenv("AI_ANSWERS", "on")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "stub")
    call = {"id": "a", "type": "function"}
    call["function"] = {"name": PERF, "arguments": '{"op":"count","room":"10A1"}'}
    replies = [
        {"content": None, "tool_calls": [call]},
        {"content": "Lớp có 40 học sinh."},
    ]
    sent = []

    def post(url, **kw):
        sent.append(kw["json"])
        data = {"choices": [{"message": replies.pop(0)}], "usage": {"total_tokens": 7}}
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    data = say("lớp mình đông không nhỉ")
    assert (
        data["answer"] == "Lớp có 40 học sinh." and data["usage"]["total_tokens"] == 14
    )
    follow = sent[1]["messages"][-2:]
    assert follow[0]["tool_calls"] == [call] and follow[1]["tool_call_id"] == "a"
    assert json.loads(follow[1]["content"])["rows"] == [["40"]]


def test_fixed_wording_can_be_kept(model, monkeypatch):
    monkeypatch.setenv("AI_ANSWERS", "off")
    say("môn nào lớp tôi học kém nhất")
    assert model.sent == []


def test_rules_do_not_guess_when_the_model_is_away(model):
    track = {"kind": "track", "room": "10A1"}
    model.script = [[("class_report", track)], "Các em đều tiến bộ."]
    first = say("5 em kém nhất kỳ trước giờ sao rồi")
    for prompt in (
        "soạn giúp tôi tin nhắn cho phụ huynh em đầu tiên",
        "trong mấy em đó ai nghỉ nhiều nhất",
    ):
        model.script = [fail(401, "Invalid API Key")]
        data = say(prompt, context=first["context"], status=422)
        assert "Khóa API" in data["error"]
    model.script = [fail(401, "Invalid API Key")]
    one = say("bạn thứ 2 nghỉ mấy buổi", context=first["context"])
    assert len(one["rows"]) == 1


def test_results_carry_their_extremes_and_forgive_spare_keys(model):
    track = {"kind": "track", "room": "10A1"}
    people = [f"TEN{i}" for i in range(1, 6)]
    spare = {
        "op": "sum",
        "metric": "absence_count",
        "group": ["student_name"],
        "fields": ["student_name", "absence_count"],
        "where": [["student_name", "in", people]],
        "room": "10A1",
    }
    model.script = [
        [("class_report", track)],
        [("query_" + p.A, spare)],
        "Xong.",
    ]
    say("5 em kém nhất kỳ trước, ai nghỉ nhiều nhất")
    report, absent = tool_results(model)
    column = report["columns"].index("Thay đổi")
    gains = {r[0]: float(r[column].replace(",", ".")) for r in report["rows"]}
    best = max(gains, key=gains.get)
    assert report["extremes"]["Thay đổi"]["cao nhất"].endswith(": " + best)
    assert "error" not in absent and len(absent["rows"]) == 5
    most = max(int(r[1]) for r in absent["rows"])
    who = {r[0] for r in absent["rows"] if int(r[1]) == most}
    count, listed = absent["extremes"]["Tổng số buổi nghỉ"]["cao nhất"].split(": ")
    assert int(count) == most and set(listed.split(", ")) == who


def test_a_block_is_not_reported_as_a_bad_key(model, caplog):
    model.script = [fail(403, "<title>Just a moment...</title>")]
    data = say("điều này chứng tỏ điều gì", status=422)
    assert "chặn máy chủ" in data["error"]
    assert "ai.test answered 403" in caplog.text
