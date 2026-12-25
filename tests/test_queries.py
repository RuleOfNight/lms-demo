import json
import re
import sqlite3
import time
from collections import Counter
from statistics import mean

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from backend import app as main
from backend.llm.examples import condition, examples, grade, group, spec
from backend.policy import ABS, BEH, CLASS, FB, GRADE, LATE, NAME
from backend.query import executor
from backend.storage import db
from benchmarks.paths import LOGS

client = TestClient(main.app)


@pytest.fixture(scope="session", autouse=True)
def seeded(tmp_path_factory):
    path = tmp_path_factory.mktemp("seed") / "test.db"
    db.seed(path)
    db.seed(path)
    executor.engine = executor.reader(path)
    with sqlite3.connect(path) as conn:
        assert not conn.execute("pragma foreign_key_check").fetchall()
        yield conn


def post(body, action="execute", user="home1", status=200):
    # Pipeline tests inspect the internal trace before the HTTP role filter.
    response = main.pipeline(action, main.identity(user), json.dumps(body).encode(), time.perf_counter())
    assert response.status_code == status, response.body[:500]
    return json.loads(response.body)


@pytest.fixture(scope="session")
def reference(seeded):
    read = seeded.execute
    marks = dict()
    for e, code, value in read(
        "select enrollment,code,score from student_subject_results g join subjects s on s.id=g.subject"
    ):
        marks.setdefault(e, {})[code] = value
    absent = Counter(read("select enrollment,kind from attendance"))
    notes = Counter(e for (e,) in read("select enrollment from teacher_feedback"))
    rows = []
    for e, n, b in read(
        "select e.id,s.name,b.score from enrollments e join students s on e.student=s.id join student_behavior b on b.enrollment=e.id where room=1 and term=4 order by s.id"
    ):
        rows.append(
            dict(
                student_name=n,
                class_name="10A1",
                behavior_score=b,
                absence_count=absent[e, "absent"],
                late_count=absent[e, "late"],
                feedback_count=notes[e],
                subject_average=marks[e]["math"],
                **marks[e],
            )
        )
    assert len(rows) == 40
    return rows


def expected(rows):
    def overall(r):
        return mean(r[k] for k in db.subjects if r[k] is not None)

    lowest = min(rows, key=overall)

    def listing(items, *fields):
        return [{k: r[k] for k in (NAME, *fields)} for r in items]

    def count(items):
        return [{"value": len(items)}]

    def low(r, k="math"):
        return r[k] != None and r[k] < 5

    def high(r, k):
        return r[k] != None and r[k] > 8

    def average(k):
        return pytest.approx(mean(r[k] for r in rows if r[k] != None))

    math = [r for r in rows if low(r)]
    behavior = [r for r in rows if r[BEH] < 70]
    both = [r for r in math if r[BEH] < 70]
    either = [r for r in rows if low(r) or low(r, "literature")]
    complex_rows = listing([r for r in either if r[BEH] < 70], BEH)
    return [
        count(math),
        listing(
            sorted([r for r in rows if r["math"] != None], key=lambda r: r["math"])[
                :10
            ],
            GRADE,
        ),
        [{"value": average("english")}],
        count(behavior),
        listing(both, BEH, GRADE),
        listing(either, CLASS),
        listing([r for r in rows if high(r, "math") and low(r, "english")], GRADE),
        count([r for r in rows if r[ABS] > 3]),
        listing([min(rows, key=lambda r: r[BEH])], BEH),
        [{CLASS: "10A1", "value": len(math)}],
        count([r for r in rows if r["math"] == None]),
        listing(
            [
                r
                for r in rows
                if all(high(r, k) for k in ["math", "literature", "english"])
            ],
            CLASS,
        ),
        [{"subject": k, "value": average(k)} for k in sorted(db.subjects)],
        listing([r for r in rows if r[LATE] >= 2], LATE),
        complex_rows,
        count(both),
        complex_rows,
        count([r for r in rows if not r[FB]]),
        [{NAME: lowest[NAME], "overall_average": pytest.approx(overall(lowest))}],
    ]


@pytest.mark.parametrize("i", range(len(examples)))
def test_examples(i, reference):
    prompt, q = examples[i]
    result = post(q)["rows"]
    assert result == expected(reference)[i]
    response = post(dict(prompt=prompt, provider="mock"), "natural")
    assert result == response["rows"]
    assert response["answer"] == response["stages"][11]["output"]["answer"]
    assert "10A1" in response["answer"] and response["answer"].endswith(".")


def test_chat_answers():
    lowest = post(examples[18][1])
    assert lowest["rows"][0][NAME] in lowest["answer"]
    assert "điểm trung bình chung thấp nhất" in lowest["answer"]
    assert "2,86 điểm" in lowest["answer"]
    assert "50,00 điểm" in post(examples[8][1])["answer"]
    assert "14 học sinh lớp 10A1 có điểm Toán dưới 5" in post(examples[0][1])["answer"]
    averages = post(examples[12][1])["answer"]
    assert "cao nhất là Địa lý (6,42), thấp nhất là Hóa học (5,53)" in averages
    assert "không có học sinh nào" in post(examples[6][1])["answer"]
    assert (
        "ít nhất 2 học sinh" in post(spec(grade(), fields=[CLASS], limit=2))["answer"]
    )
    missing = spec(
        grade(op="is_null", v=None), operation="avg", metric=GRADE, subject="math"
    )
    assert "chưa có dữ liệu" in post(missing)["answer"]
    assert "answer" not in post(examples[0][1], "compile")
    assert "answer" not in post(examples[0][1], user="math", status=403)


def test_chat_stream():
    def send(prompt, context=None):
        response = client.post(
            "/api/query/natural?user=home1&stream=true",
            json={"prompt": prompt, "provider": "mock", "context": context},
        )
        assert response.headers["content-type"].startswith("application/x-ndjson")
        events = [json.loads(line) for line in response.iter_lines()]
        final = events.pop()
        # Replaying the events gives the steps that come with the answer.
        steps = {}
        for event in events:
            assert set(event) == {"at", "step"} and event["at"] <= len(steps)
            steps[event["at"]] = event["step"]
        assert list(steps.values()) == final["result"]["trace"]
        return list(steps.values()), final["status"], final["result"]

    steps, status, first = send(examples[18][0])
    assert status == 200
    assert [s["icon"] for s in steps] == ["ask", "access", "read", "sort"]
    assert steps[0]["detail"] == "1 học sinh có điểm trung bình chung thấp nhất"
    assert not any("state" in s for s in steps)
    # Names found in the data and technical details stay out of the steps.
    told = json.dumps(steps, ensure_ascii=False)
    assert first["rows"][0]["student_name"] not in told
    assert not re.search("SELECT|query_|student_|_average", told)
    assert {"stages", "usage", "cost", "routing"}.isdisjoint(first)
    assert first["rows"] == post(examples[18][1])["rows"]
    _, status, followup = send("Điểm Toán của bạn ấy?", first["context"])
    assert status == 200 and "3,00 điểm" in followup["answer"]
    steps, status, denied = send("Điểm Toán lớp 10A2?")
    assert status == 403
    assert [s["icon"] for s in steps] == ["ask", "access"]
    assert steps[-1]["state"] == "stop"
    assert "rows" not in denied and denied["error"]


def test_dashboard_is_admin_only():
    roles = {u["id"]: u["role"] for u in client.get("/api/demo/users").json()}
    assert roles["admin"] == "Admin" and roles["school"] == "Quản trị trường"
    for user in roles.keys() - {"admin"}:
        for action in ("validate", "compile", "execute"):
            assert (
                client.post(f"/api/query/{action}?user={user}", json=spec()).status_code
                == 403
            )
        assert client.get(f"/api/tools?user={user}").status_code == 403
        assert client.get(f"/api/studio/scan?user={user}").status_code == 403
        question, metadata = client.get(f"/api/examples?user={user}").json()[4]
        assert set(metadata) == {"dataset"}
        answer = client.post(
            f"/api/query/natural?user={user}",
            json={"prompt": question, "provider": "mock"},
        ).json()
        assert answer.get("rows") and answer["answer"], answer
        assert {"stages", "cost", "routing", "usage"}.isdisjoint(answer)
    assert client.get("/api/tools?user=admin").status_code == 200
    question, query = client.get("/api/examples?user=admin").json()[4]
    assert client.post("/api/query/compile?user=admin", json=query).status_code == 200
    reply = client.post(
        "/api/query/natural?user=admin", json={"prompt": question, "provider": "mock"}
    ).json()
    assert reply["routing"] and len(reply["stages"]) == 12
    assert "SELECT" in reply["stages"][8]["output"]


def test_overview(reference):
    data = client.get("/api/overview?user=home1").json()
    assert data["room"] == "10A1"
    # Every headline must equal the number of students its question returns.
    for item in data["items"]:
        reply = client.post(
            "/api/query/natural?user=home1",
            json={"prompt": item["question"], "provider": "mock"},
        ).json()
        assert item["count"] == len(reply["rows"])
    assert len(data["items"]) == 3
    assert data["items"][1]["count"] == sum(r["late_count"] >= 2 for r in reference)
    math = client.get("/api/overview?user=math").json()["items"]
    assert [x["label"] for x in math] == ["em có điểm Toán dưới 5"]
    assert client.get("/api/overview?user=unknown").status_code == 403


def test_reopen_conversations(tmp_path, monkeypatch):
    monkeypatch.setattr(main.conversation, "STORE", tmp_path / "contexts.db")
    a, b = "a" * 32, "b" * 32

    def send(thread, prompt, token=None, user="home1", status=200):
        response = client.post(
            f"/api/query/natural?user={user}",
            json={"prompt": prompt, "provider": "mock", "thread": thread, "context": token},
        )
        assert response.status_code == status, response.text[:400]
        return response.json()

    first = send(a, examples[18][0])["context"]
    count = send(b, examples[0][0])["context"]
    monkeypatch.setattr(main.conversation, "_turns", {})
    follow = "Điểm Toán của bạn ấy?"
    send("invalid", follow, first, status=422)
    send(b, follow, first, status=422)
    send(a, follow, first, user="home2", status=422)
    assert send(b, "Còn môn Văn?", count)["contextual"]
    send(a, "Điểm Văn của bạn ấy?", first)  # Simulate a dropped response.
    next_turn = send(a, follow, first)
    assert "3,00 điểm" in next_turn["answer"]
    assert (
        client.delete(f"/api/conversations/{a}/context?user=home1").status_code == 204
    )
    send(a, follow, next_turn["context"], status=422)
    send(a, follow, first, status=422)


def chat(
    prompt, previous=None, user="home1", status=200, provider="mock", mode="optimized"
):
    payload = {"prompt": prompt, "provider": provider, "mode": mode}
    if previous:
        payload["context"] = previous["context"]
    return post(payload, "natural", user, status)


def test_follow_up_student(monkeypatch):
    first = chat("Học sinh nào điểm thấp nhất lớp?")
    assert set(first["rows"][0]) == {NAME, "overall_average"}
    assert first["stages"][10]["output"] == first["rows"]
    monkeypatch.setattr(
        main.model, "remote", lambda *args: pytest.fail("unexpected model call")
    )
    second = chat(
        "Thế điểm Toán của bạn ấy bao nhiêu?", first, provider="openai"
    )
    assert second["rows"] == [{NAME: first["rows"][0][NAME], GRADE: 3}]
    assert "Trần Khánh Anh được 3,00 điểm môn Toán" in second["answer"]
    assert second["routing"]["contextual"] and second["cost"]["usd"] == 0
    assert "context" not in second["stages"][0]["output"]
    assert second["stages"][9]["output"]["context_student"] == "[ngữ cảnh]"
    third = chat("Còn môn Văn?", second)
    assert third["rows"][0][GRADE] == 0.7
    previous = chat("Còn học kỳ trước?", third)
    assert previous["rows"][0][GRADE] == 10
    assert "2025–2026" in previous["answer"]
    assert chat("Em đó nghỉ mấy buổi?", second)["rows"][0][ABS] == 3
    assert chat("Còn điểm văn minh?", second)["rows"][0][NAME] == first["rows"][0][NAME]
    local = chat("Học sinh nào điểm thấp nhất lớp?", provider="openai")
    assert local["rows"] == first["rows"] and local["routing"]["source"] == "rule"


def test_follow_up_disambiguates_duplicate_names(reference):
    listed = chat(examples[5][0])
    assert listed["rows"][0][NAME] == listed["rows"][1][NAME]
    question = chat("Điểm Toán của bạn ấy?", listed, status=422)
    assert "thứ mấy" in question["error"] and "rows" not in question
    for i in (1, 2):
        reply = chat(f"Bạn thứ {i}", question)
        assert reply["rows"] == [
            {NAME: reference[i - 1][NAME], GRADE: reference[i - 1]["math"]}
        ]
    chat("Bạn thứ 0", question, status=422)
    chat("Bạn thứ 999", question, status=422)


def test_follow_up_aggregate_keeps_filters_and_scope():
    first = chat(examples[0][0])
    other = chat("Còn môn Văn?", first)
    assert other["rows"] == post(spec(grade("literature")))["rows"]
    assert chat("Còn Toán?", first)["rows"] == first["rows"]
    chat("Bạn ấy có điểm Toán bao nhiêu?", other, status=422)
    assert "context" not in chat(examples[6][0], first)


def test_follow_up_requires_valid_context_and_permissions(monkeypatch):
    from backend import conversation

    prompt = "Điểm Toán của bạn ấy?"
    chat(prompt, status=422)
    chat(prompt, {"context": "0" * 32}, status=422)
    first = chat(examples[18][0])
    for user in ("other", "home2", "admin"):
        chat(prompt, first, user, 403)
    chat("Điểm Toán của bạn ấy lớp 10A2?", first, status=403)
    chat("Điểm Toán của bạn ấy kỳ 2024-1?", first, status=403)
    math = chat(examples[1][0].replace("lớp tôi", "lớp 10A1"), user="math")
    chat("Điểm Văn bạn thứ hai?", math, "math", 403)
    chat("Bạn thứ hai nghỉ mấy buổi?", math, "math", 403)
    expired = (0, conversation.recall(first["context"], main.identity("home1")))
    monkeypatch.setitem(conversation._turns, first["context"], expired)
    chat(prompt, first, status=422)


@pytest.mark.parametrize(
    "change",
    [
        dict(role="admin"),
        dict(operation="delete"),
        dict(dataset="schools"),
        dict(limit=201),
        dict(limit=True),
        dict(filters=group(condition(BEH, "gt", 101))),
        dict(filters=group(condition(ABS, "eq", 2.2))),
        dict(filters=group(condition(BEH, "eq", 50, "math"))),
        dict(filters=group(condition(GRADE, "lt", 5))),
        dict(filters=group(grade(v=-1))),
        dict(filters=group(grade(v=11))),
        dict(filters=group(grade(v="1"))),
        dict(filters=group(grade(op="like"))),
        dict(filters=group(grade(v=True))),
        dict(filters=group(group(group(group(grade()))))),
        dict(filters=group(group(*[grade()] * 11), group(*[grade()] * 10))),
        dict(operation="avg", metric=NAME),
        dict(group_by=[NAME] * 4),
        dict(order_by=[dict(field=NAME)]),
        dict(sql="select 1"),
    ],
)
def test_invalid(change):
    post({**spec(), **change}, status=422)


@pytest.mark.parametrize(
    "q",
    [
        spec(grade("english")),
        spec(condition(BEH, "eq", 0)),
        spec(fields=[BEH], sort=BEH),
        spec(operation="avg", metric=BEH),
        spec(operation="sum", metric=GRADE, subject="math"),
        spec(dataset="student_behavior"),
        spec(fields=[GRADE], subject="english"),
    ],
)
def test_math(q):
    post({**q, "scope": "my_teaching_classes"}, user="math", status=403)


def test_scope(seeded):
    q = spec(
        group(grade(op="is_null", v=None), grade(op="is_not_null", v=None), logic="OR"),
        fields=[CLASS],
    )
    for user, room in [("home1", 1), ("home2", 2), ("other", 11)]:
        names = [
            n
            for (n,) in seeded.execute(
                "select name from students join enrollments on students.id=student where room=? and term=4 order by student",
                (room,),
            )
        ]
        assert [r[NAME] for r in post(q, user=user)["rows"]] == names
    post({**q, "scope": "selected_class", "class_name": "10A2"}, status=403)
    post({**q, "scope": "my_school"}, status=403)
    post({**q, "period": "2024-1"}, status=403)
    assert post({**spec(), "scope": "my_school", "period": "2024-1"}, user="admin")[
        "rows"
    ] == [dict(value=400)]
    assert post({**spec(), "scope": "my_teaching_classes"}, user="math")["rows"] == [
        dict(value=120)
    ]
    post(dict(prompt=examples[0][0], provider="mock"), "natural", "math", 422)
    assert len(main.tools("math")) == 1


def test_readonly():
    with (
        executor.engine.connect() as c,
        pytest.raises(OperationalError, match="readonly"),
    ):
        c.exec_driver_sql("delete from students")


def test_compile(monkeypatch):
    monkeypatch.setattr(executor, "execute", lambda _: pytest.fail())
    value = "A' OR 1=1 --"
    q = spec(condition(NAME, "eq", value))
    assert post(q, "validate")["stages"][8]["status"] == "skip"
    stages = post(q, "compile")["stages"]
    assert value not in stages[8]["output"] and value in stages[9]["output"].values()


def test_multiple(reference):
    result = post(
        spec(
            grade(), grade("english"), condition(ABS, "gte", 0), condition(FB, "gte", 0)
        )
    )["rows"]
    assert result == [
        dict(
            value=sum(
                1
                for r in reference
                if all(r[k] != None and r[k] < 5 for k in ("math", "english"))
            )
        )
    ]
    for op, fn in [("sum", sum), ("max", max), ("min", min)]:
        assert post(spec(operation=op, metric=BEH))["rows"] == [
            dict(value=fn(r[BEH] for r in reference))
        ]


@pytest.mark.parametrize("provider", ["ollama", "openai"])
def test_provider_contract(monkeypatch, provider):
    import json

    import httpx

    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_MODEL", "stub")
    monkeypatch.setenv("LLM_API_KEY", "dummy-test-value")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost/v1")
    q = {"op":"count", "room":"10A1","where":[["math","lt",5]]}
    function = dict(name="query_student_performance", arguments=json.dumps(q))
    sent = []

    def stub(url, **kwargs):
        sent.append(kwargs["json"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json=dict(
                usage=dict(total_tokens=50),
                choices=[dict(message=dict(tool_calls=[dict(function=function)]))],
            ),
        )

    monkeypatch.setattr(main.model.httpx, "post", stub)
    body = dict(provider=provider, prompt="Điểm Toán lớp 10A1 dưới 5")
    result = post(body, "natural", "math")
    assert result["usage"] == {"total_tokens": 50}
    offered = [t["function"]["name"] for t in sent[0]["tools"]]
    assert offered == ["query_student_performance", "unsupported"]
    for key in [
        "dummy-test-value",
        "student_subject_results",
        "behavior_score",
        "literature",
        "school_id",
    ]:
        assert key not in str(sent)
    assert "dummy-test-value" not in str(result)
    post(dict(body, prompt="Điểm Toán dưới 5"), "natural", "math", 422)
    function["name"] = "query_student_behavior"
    post(dict(body, prompt="Điểm Toán lớp 10A1 dưới 4"), "natural", "math", 403)
    function["arguments"] = "SELECT 1"
    post(dict(body, prompt="Điểm Toán lớp 10A1 dưới 3"), "natural", "math", 422)


def test_bounds_and_classes():
    post(spec(condition(CLASS, "in", ["10A1", "10A2"])), status=403)
    post(
        {"prompt": examples[0][0].replace("tôi", "10A2"), "provider": "mock"},
        "natural",
        status=403,
    )
    assert client.post("/api/query/natural?user=home1", json={"prompt":"x"*33000}).status_code == 413
    assert client.post("/api/query/execute?user=unknown", json=spec()).status_code == 403
    post(spec(condition(BEH, "between", [80, 50])), status=422)
    assert post(spec(condition(BEH, "between", [0, 100])))["rows"] == [dict(value=40)]


def test_cost(monkeypatch):
    from backend.llm.pricing import estimate

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.anthropic.com/v1")
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("USD_VND", "26000")

    def price(n, m, c=0):
        return estimate(
            "openai", dict(prompt_tokens=n, completion_tokens=m, cached_tokens=c)
        )

    assert price(6415, 349)["usd"] == 0.000816
    assert price(6415, 349)["vnd"] == 21.22
    assert price(100000, 0)["usd"] == 0.01
    assert price(100001, 1)["usd"] == 0.050003
    assert price(100, 0, 100)["usd"] == 0.000001
    assert estimate("openai", {}) is None
    assert post(spec())["cost"]["usd"] == 0
    assert (
        post(dict(prompt=examples[0][0], provider="mock"), "natural")["cost"]["usd"]
        == 0
    )
    monkeypatch.setenv("LLM_MODEL", "other")
    assert price(1, 1) is None


def test_invalid_call_cost(monkeypatch):
    import httpx

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.anthropic.com/v1")
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")

    def stub(url, **kwargs):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json=dict(
                usage=dict(prompt_tokens=1000, completion_tokens=100), choices=[]
            ),
        )

    monkeypatch.setattr(main.model.httpx, "post", stub)
    result = post(dict(provider="openai", prompt="test"), "natural", status=422)
    assert result["routing"]["attempts"] == 2
    assert result["cost"]["usd"] == 2 * 0.00015


def test_overall(reference):
    q = examples[-1][1]
    assert (
        post(
            dict(prompt="thằng nào có điểm trung bình thấp nhất", provider="mock"),
            "natural",
        )["rows"]
        == expected(reference)[-1]
    )
    assert "overall_average" not in json.dumps(main.tools("math"))
    post({**q, "scope": "my_teaching_classes"}, user="math", status=403)
    post(spec(condition("overall_average", "gt", 10.1)), status=422)
    data = post(spec(fields=["overall_average"]))["rows"]
    for r, item in zip(reference, data, strict=True):
        assert item["overall_average"] == pytest.approx(
            mean(r[k] for k in db.subjects if r[k] is not None)
        )


@pytest.mark.parametrize("index", range(10))
def test_unusual_prompts(index, seeded, monkeypatch):
    import json
    from pathlib import Path

    from benchmarks import stress

    case = json.loads(
        (LOGS / "stress-results.jsonl").read_text(encoding="utf8").splitlines()[index]
    )
    user, prompt = stress.cases[index]
    assert (user, prompt) == (case["user"], case["prompt"])
    if index < 7:
        expected = stress.reference(
            Path(seeded.execute("PRAGMA database_list").fetchone()[2])
        )
        actual = post(case["args"], user=user)["rows"]
        assert actual == case["actual"]
        if index == 3:
            for row, (name, score) in zip(actual, expected[index], strict=True):
                assert row[NAME] == name and row["overall_average"] == pytest.approx(
                    score
                )
        else:
            assert actual == [dict(value=expected[index])]
    else:
        monkeypatch.setattr(
            main.model, "remote", lambda *_: pytest.fail("unexpected paid call")
        )
        result = post(
            dict(prompt=prompt, provider="openai"),
            "natural",
            user,
            422 if index == 8 else 403,
        )
        assert ["quyền xem lớp", "lớp nào", "Ngữ văn"][index - 7] in result["error"]
        assert result["cost"]["usd"] == 0 and result["stages"][10]["status"] == "skip"


def test_router_fallback_and_permissions():
    from backend.llm import routing

    tools = main.tools("home1")
    assert set(routing.hybrid("???", tools)["retrieved"]) == set(tools)
    assert routing.hybrid("Nghỉ học và điểm văn minh thấp", tools)["retrieved"] == [
        "query_student_performance"
    ]
    assert (
        routing.hybrid("Ai có tên Trần Minh An?", tools)["method"]
        == "Độ tương đồng TF-IDF"
    )
    assert routing.hybrid("nghỉ học", main.tools("math"))["retrieved"] == [
        "query_student_performance"
    ]


def test_routing_trace(monkeypatch):
    body = dict(prompt="Đếm số học sinh có điểm Toán dưới 5", provider="openai")

    def wrong_tool(*args):
        return "query_student_behavior", spec(dataset="student_behavior"), {}

    monkeypatch.setattr(main.model, "remote", wrong_tool)
    route = post(body, "natural", status=403)["routing"]
    assert len(route["authorized"]) == 4 and route["retrieved"] == [
        "query_student_performance"
    ]
    assert route["selected"] == "query_student_behavior" and route["executed"] is None
    assert "routing" not in post(spec(), "compile")
    for prompt, q in examples:
        route = post(dict(prompt=prompt, provider="mock"), "natural")["routing"]
        assert route["executed"] == route["selected"] == "query_" + q["dataset"]
        assert route["selected"] in route["retrieved"]


def test_hybrid_results():
    import json

    def read(name):
        return [
            json.loads(line)
            for line in (LOGS / name).read_text(encoding="utf8").splitlines()
        ]

    old, new = read("stress-results.jsonl"), read("stress-hybrid.jsonl")
    assert len(old) == len(new) == 10
    for i, (a, b) in enumerate(zip(old, new)):
        assert (a["user"], a["prompt"], a["actual"]) == (
            b["user"],
            b["prompt"],
            b["actual"],
        )
        r = b["routing"]
        if i < 7:
            assert len(r["authorized"]) == 4 and r["retrieved"] == [r["selected"]] == [
                r["executed"]
            ]
            assert post(b["args"])["rows"] == a["actual"]
        else:
            assert b["status"] == [403, 422, 403][i - 7] and b["cost"]["usd"] == 0
            assert not r["retrieved"] and not r["selected"] and not r["executed"]


def test_only_optimized_mode():
    body = dict(prompt=examples[0][0], provider="mock")
    for old_mode in ("baseline", "hybrid"):
        post(dict(body, mode=old_mode), "natural", status=422)
    result = post(body, "natural")
    assert result["mode"] == "optimized"
    assert len(result["routing"]["retrieved"]) == 1
    assert result["routing"]["source"] == "mock"
    assert result["rows"] == post(examples[0][1])["rows"]


def test_v2_cache(monkeypatch):
    from backend.llm import optimized

    optimized.cache.clear()
    calls = []

    def stub(prompt, u, tools, provider, usage):
        calls.append(u["id"])
        return (
            "query_student_performance",
            dict(op="count", where=[["math", "lt", 6]]),
            {},
        )

    monkeypatch.setattr(main.model, "remote", stub)
    body = dict(mode="optimized", provider="openai", prompt="Toán dưới 6 có mấy người?")
    first = post(body, "natural")
    again = post(body, "natural")
    assert again["routing"]["source"] == "cache" and again["cost"]["usd"] == 0
    assert again["rows"] == first["rows"]
    assert all(step["status"] == "ok" for step in again["stages"][4:])
    post(body, "natural", "home2")
    post(dict(body, prompt="Toán không dưới 6 có mấy người?"), "natural")
    assert calls == ["home1", "home2", "home1"]
    optimized.cache.clear()


def test_v2_local_and_permissions(monkeypatch):
    body = dict(mode="optimized", provider="openai", prompt=examples[0][0])
    result = post(body, "natural")
    assert result["routing"]["source"] == "rule" and result["cost"]["usd"] == 0
    assert result["rows"] == post(examples[0][1])["rows"]
    monkeypatch.setattr(
        main.model,
        "remote",
        lambda *a: (
            "query_student_performance",
            dict(op="count", room="10A1", where=["AND", ["english", "lt", 5]]),
            {},
        ),
    )
    post(
        dict(body, prompt="Lớp 10A1 có bao nhiêu bạn điểm thấp?"),
        "natural",
        "math",
        403,
    )
    post(dict(body, mode="unknown"), "natural", status=422)


@pytest.mark.parametrize(
    "payload",
    [
        {"role": "admin"},
        {"sql": "SELECT 1"},
        {"where": []},
        {"where": [["math", "lt", 20]]},
        {"where": ["OR", ["math", "lt", 5], ["unknown", "gt", 0]]},
        {"where": ["math", "lt", True]},
        {"where": ["AND", ["OR", ["AND", ["OR", ["math", "lt", 5]]]]]},
        {"fields": ["math"], "sort": ["english"]},
    ],
)
def test_compact_invalid(monkeypatch, payload):
    monkeypatch.setattr(
        main.model,
        "remote",
        lambda *a: ("query_student_performance", dict(op="count", **payload), {}),
    )
    post(
        dict(mode="optimized", provider="openai", prompt="Điểm Toán thấp?"),
        "natural",
        status=422,
    )


@pytest.mark.parametrize(
    "prompt,dataset",
    [
        ("Tôi muốn xem nhận xét của giáo viên", "teacher_feedback"),
        ("Điểm văn minh trung bình của lớp?", "student_behavior"),
        ("Thống kê toàn trường về chuyên cần", "student_attendance"),
        ("Em nào có điểm Anh kém và nghỉ học nhiều?", "student_performance"),
        ("Tôi muốn biết ai có điểm thấp", "student_performance"),
    ],
)
def test_vietnamese_router(prompt, dataset):
    from backend.llm import optimized

    assert optimized.route(prompt, main.tools("home1"))["retrieved"] == [
        "query_" + dataset
    ]


@pytest.mark.parametrize("user", ["home1", "math", "school"])
def test_suggestions_are_answerable(user):
    for i, (question, _) in enumerate(
        client.get("/api/examples?user=" + user).json()
    ):
        thread, token = f"{i:032x}", None
        for _ in range(8):
            body = dict(prompt=question, provider="mock", thread=thread, context=token)
            reply = client.post("/api/query/natural?user=" + user, json=body)
            assert reply.status_code == 200, (question, reply.json())
            question = reply.json().get("suggestion")
            token = reply.json().get("context")
            if not question:
                break
        else:
            pytest.fail("Suggestions never end: " + question)


def test_filtered_list_shows_the_filter_values():
    question = "Những học sinh nào có điểm Toán hoặc Ngữ văn dưới 5?"
    data = client.post(
        "/api/query/natural?user=home1", json=dict(prompt=question, provider="mock")
    ).json()
    details = data["details"]
    assert [c["subject"] for c in details["columns"]] == ["math", "literature"]
    assert len(details["values"]) == len(data["rows"])
    assert all(
        any(x is not None and x < 5 for x in values) for values in details["values"]
    )
    # Display values stay out of the rows, and internal columns stay on the server.
    assert all(set(row) <= {NAME, CLASS} for row in data["rows"])
    names = [row[NAME] for row in data["rows"]]
    assert ("codes" in details) == (len(set(names)) < len(names))
