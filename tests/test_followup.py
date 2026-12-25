import pytest

from backend import app as main
from backend import followup, insight
from backend import policy as p
from backend.llm import optimized, providers
from tests.test_insight import ask, seeded  # noqa: F401

PERF, ATT = "query_" + p.P, "query_" + p.A
LOW = {
    "room": "10A1",
    "op": "list",
    "fields": ["student_name", "math"],
    "where": [["math", "lt", 5]],
}


@pytest.fixture
def model(monkeypatch):
    """Stands in for the provider: `calls` are lookups, `links` are rewrites."""

    class Model:
        calls, links, sent = [], [], []

    m = Model()
    m.calls, m.links, m.sent = [], [], []
    monkeypatch.setenv("LLM_PROVIDER", "openai")

    def call_tool(functions, messages, usage, **kw):
        assert functions == [followup.REWRITE]
        m.sent.append(messages[-1]["content"])
        question, same = m.links.pop(0)
        return "rewrite", dict(question=question, same_students=same)

    monkeypatch.setattr(providers, "call_tool", call_tool)
    monkeypatch.setattr(
        main.model, "remote", lambda *a: (*m.calls.pop(0), {"total_tokens": 1})
    )
    optimized.cache.clear()
    return m


def say(prompt, before=None, user="home1", **kw):
    context = before and before["context"]
    return ask(prompt, user, provider="openai", context=context, **kw)


def names(data):
    return sorted(r[p.NAME] for r in data["rows"])


def test_only_the_students_just_listed(model, seeded):  # noqa: F811
    model.calls = [(PERF, LOW)]
    first = say("liệt kê các em Toán dưới 5")
    model.links = [("Học sinh nào lớp 10A1 nghỉ học nhiều nhất học kỳ này?", True)]
    model.calls = [
        (
            ATT,
            {
                "op": "list",
                "room": "10A1",
                "fields": ["student_name", "absence_count"],
                "sort": ["-absence_count"],
            },
        )
    ]
    second = say("trong mấy em đó ai nghỉ nhiều nhất", first)
    assert names(second) == names(first)
    assert f"nhóm {len(first['rows'])} học sinh vừa nêu" in second["answer"]
    # The group survives sorting, which needs no model.
    third = say("xếp từ thấp đến cao", second)
    assert names(third) == names(first)
    counts = [r[p.ABS] for r in third["rows"]]
    assert counts == sorted(counts)

    everyone = {row[0] for row in seeded.execute("select name from students")}
    assert len(model.sent) == 1 and not any(n in model.sent[0] for n in everyone)
    # The ids replace the condition, so it is not described again.
    assert "dưới 5" not in model.sent[0]


def test_changed_term_and_empty_result(model):
    none = {**LOW, "where": [["math", "lt", 0.0]]}
    model.calls = [(PERF, none), (PERF, LOW)]
    first = say("có em nào Toán dưới 0 không")
    assert first["rows"] == [] and first["context"]
    model.links = [("Liệt kê học sinh lớp 10A1 điểm Toán dưới 5 học kỳ 2025-2", False)]
    second = say("thế dưới 5 thì sao", first)
    assert second["rows"] and second["trace"][0]["text"] == "Nối với câu hỏi trước"
    # The current term is called “này”, as the other rules expect.
    assert second["routing"]["rewritten"].endswith("học kỳ này")


def test_permission_is_checked_on_the_completed_question(model):
    model.calls = [
        (PERF, {"op": "count", "where": [["math", "lt", 5]], "room": "10A2"})
    ]
    first = say("lớp 10A2 có bao nhiêu em Toán dưới 5", user="math")
    model.links = [("Lớp 10A7 có bao nhiêu em Toán dưới 5?", False)]
    refused = say("còn lớp bên cạnh thì sao", first, "math", status=403)
    assert "rows" not in refused and "10A7" not in refused["error"]


def test_context_survives_an_off_topic_question(model):
    first = say("môn nào lớp tôi học kém nhất")
    model.links = [("Vẽ cho tôi con mèo", False)]
    model.calls = [("unsupported", {})]
    cat = say("vẽ cho tôi con mèo", first)
    assert cat["context"] == first["context"]
    past = say("thế kỳ trước thì sao", cat)
    assert len(past["rows"]) == 8 and "Học kỳ 1" in past["answer"]


def test_analysis_can_be_followed(model, monkeypatch):
    monkeypatch.setattr(insight, "write", lambda *a: (None, []))
    first = say("Tình hình lớp tôi kỳ này thế nào?")
    model.links = [("Tình hình lớp 10A1 học kỳ 2025-1 thế nào?", False)]
    second = say("thế còn kỳ trước", first)
    assert second["operation"] == insight.KINDS["overview"]
    assert "Học kỳ 1" in second["table"]["title"]


def test_complete_questions_are_not_rewritten(model):
    first = say("môn nào lớp tôi học kém nhất")
    count = say("Lớp tôi có bao nhiêu học sinh điểm Toán dưới 5?", first)
    assert "rewritten" not in count["routing"] and model.sent == []


def test_offline_mode_never_calls_the_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setattr(providers.httpx, "post", lambda *a, **k: pytest.fail("sent"))
    ask("Tình hình lớp tôi thế nào?", provider="openai", status=422)


@pytest.mark.parametrize(
    "prompt,several",
    [
        ("trong mấy em đó ai nghỉ nhiều", True),
        ("5 bạn này điểm Văn sao", True),
        ("bạn ấy nghỉ mấy buổi", False),
        ("em đó điểm Toán bao nhiêu", False),
        ("bạn thứ 2 nghỉ mấy buổi", False),
    ],
)
def test_one_or_several(prompt, several):
    assert followup.one_student(prompt) != several


def test_who_is_not_how_many():
    u = main.identity("home1")
    for prompt in ("trong số học sinh đó ai nghỉ", "mấy em nào dưới 5 Toán"):
        assert not main.cross.intent(prompt, u, p.P)["count"]
    for prompt in ("số học sinh dưới 5 Toán", "mấy em dưới 5 Toán"):
        assert main.cross.intent(prompt, u, p.P)["count"]
    assert "chemistry" in main.cross.intent("điểm môn Hóa", u, p.P)["subjects"]


def test_position_words(model):
    model.calls = [(PERF, LOW)]
    first = say("liệt kê các em Toán dưới 5")
    last = say("bạn thứ 1 từ dưới lên nghỉ mấy buổi", first)
    assert names(last) == [first["rows"][-1][p.NAME]]
    say("bạn thứ 2 và bạn thứ 3 nghỉ mấy buổi", first, status=422)
    say("bạn thứ 1 nghỉ thứ 2 tuần này không", first, status=422)


def test_the_list_survives_a_question_about_one_student(model):
    model.calls = [(PERF, LOW)]
    first = say("liệt kê các em Toán dưới 5")
    one = say("Bạn thứ 1 nghỉ mấy buổi?", first)
    two = say("Còn bạn thứ 2 nghỉ mấy buổi?", one)
    assert [x["rows"][0][p.NAME] for x in (one, two)] == [
        r[p.NAME] for r in first["rows"][:2]
    ]
    again = say("điểm Văn của bạn ấy?", two)
    assert names(again) == names(two)


@pytest.mark.parametrize(
    "prompt", ["Điểm Toán của em Thu bao nhiêu?", "bạn Thư nghỉ mấy buổi"]
)
def test_another_name_never_shows_the_previous_student(model, prompt):
    model.calls = [(PERF, {**LOW, "limit": 1})]
    first = say("liệt kê các em Toán dưới 5")
    data = say(prompt, first)
    assert names(first)[0] not in names(data) and names(first)[0] not in data["answer"]


def turn(question, data):
    return {"question": question, "answer": data.get("answer") or data["error"]}


def test_every_message_is_sent_without_names(model):
    first = say("bạn Lan điểm Toán bao nhiêu")
    model.calls = [("unsupported", {})]
    model.links = [("vẽ cho tôi con mèo", False)]
    chat = [turn("bạn Lan điểm Toán bao nhiêu", first)]
    cat = say("vẽ cho tôi con mèo", first, history=chat)
    chat.append(turn("vẽ cho tôi con mèo", cat))
    model.links = [("Bạn TEN1 nghỉ mấy buổi?", False)]
    model.sent.clear()
    # The stored result is gone, as after a restart. The messages are enough.
    data = say("quay lại câu đầu tiên, cho xem số buổi vắng", history=chat)
    assert "Lan nghỉ học" in data["answer"]
    sent = model.sent[0]
    assert "vẽ cho tôi con mèo" in sent and "TEN1" in sent and "Lan" not in sent
    assert not any(name in sent for name in names(first))


def test_full_names_in_answers_are_hidden():
    u = main.identity("home1")
    known = main.names.everyone(u)
    hidden = {}
    text = "5 em đầu là " + ", ".join(known[:5]) + ". " + known[7].upper()
    sent = main.names.mask(text, u, hidden, known)[0]
    assert not any(w in sent for name in known[:5] for w in name.split())
    assert main.names.unmask(sent, hidden) == text
    # The same student keeps the same code in the next message.
    assert main.names.mask(known[0], u, hidden, known)[0] == "TEN1"


def test_a_full_chat_is_refused():
    chat = [{"question": "x" * 2500, "answer": "y" * 5000}]
    data = ask(
        "Lớp tôi có bao nhiêu học sinh?", provider="mock", history=chat, status=422
    )
    assert "đã đầy" in data["error"]
    ask("Tình hình lớp tôi?", provider="mock", history=[{"question": 1}], status=422)


def test_missing_group_is_not_the_whole_class(model):
    model.links = [("Học sinh nào nghỉ nhiều nhất?", True)]
    chat = [{"question": "Tình hình lớp tôi", "answer": "Lớp ổn."}]
    data = say("trong mấy em đó ai nghỉ nhiều nhất", history=chat, status=422)
    assert "nhóm học sinh" in data["error"]


@pytest.mark.parametrize("provider", ["mock", "openai"])
def test_analysis_table_can_be_sorted(model, monkeypatch, provider):
    monkeypatch.setattr(insight, "write", lambda *a: (None, []))

    def then(prompt, before=None):
        context = before and before["context"]
        return ask(prompt, "home1", provider=provider, context=context)

    def column(data, i):
        cells = [r[i] for r in data["table"]["rows"][1:9]]
        return [main.conversation.figure(c) for c in cells]

    first = then("Tình hình lớp tôi kỳ này thế nào?")
    down = then("sắp xếp giảm dần", first)
    assert down["table"]["rows"][0] == first["table"]["rows"][0]
    assert down["table"]["rows"][9:] == first["table"]["rows"][9:]
    assert column(down, 2) == sorted(column(first, 2), reverse=True)
    up = then("xếp theo thay đổi tăng dần", down)
    assert column(up, 3) == sorted(column(first, 3))
    assert "“Thay đổi” từ thấp đến cao" in up["answer"]
    assert column(then("từ cao đến thấp", up), 2) == column(down, 2)
    assert model.sent == []


def test_sorted_students_keep_their_position(model, monkeypatch):
    monkeypatch.setattr(insight, "write", lambda *a: (None, []))
    first = say("Bạn nào tiến bộ nhất?")
    data = say("xếp theo nghỉ giảm dần", first)
    one = say("bạn thứ 1 nghỉ mấy buổi", data)
    assert one["rows"][0][p.NAME] == data["table"]["rows"][0][0]["text"].split(" (")[0]
