import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from backend import app as main
from backend import studio
from backend.query import executor
from backend.storage import db, seed_billing
from benchmarks.paths import CASES, LOGS

client = TestClient(main.app)
base = "/api/studio/"
admin = "?user=admin"


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    path = tmp_path / "demo.db"
    db.seed(path)
    seed_billing.install(path)
    seed_billing.install(path)
    monkeypatch.setattr(studio, "STORE", tmp_path / "mapping.json")
    monkeypatch.setattr(executor, "engine", executor.reader(path))
    with sqlite3.connect(path) as c:
        c.execute(
            "CREATE TABLE points (ref integer unique references enrollments(id), pts integer, note text)"
        )
        c.execute(
            "INSERT INTO points SELECT id, 7, 'private' FROM enrollments WHERE student%2=0"
        )
        c.execute(
            "CREATE TABLE events (ref integer references enrollments(id), amount integer)"
        )
    return path


def approve(mapping):
    r = client.post(base + "approve" + admin, json=mapping)
    assert r.status_code == 200, r.text
    return r.json()


def transition(item, action="publish", status=200):
    r = client.post(
        base + item["dataset"] + "/" + item["revision"] + "/" + action + admin
    )
    assert r.status_code == status, r.text
    return r.json()


def query(q, user="home1", status=200):
    r = main.pipeline(
        "natural" if "prompt" in q else "execute", main.identity(user),
        json.dumps(q).encode(), time.perf_counter(),
    )
    assert r.status_code == status, r.body[:500]
    return json.loads(r.body)


def test_lifecycle(sandbox):
    assert client.get(base + "scan?user=home1").status_code == 403
    inv = client.get(base + "scan" + admin).json()
    source = "billing_term_snapshot"
    assert inv["tables"]["events"]["reason"]
    m = dict(inv["suggestions"][source], source=source, readers=["home1", "admin"])
    assert client.post(base + "approve?user=home1", json=m).status_code == 403
    for patch in [
        {"readers": ["other"]},
        {"source": "events"},
        {"fields": {"debt": ["id", "Nợ"]}},
        {"fields": {"value": ["balance_vnd", "Nợ"]}},
        {"title": "balance_vnd"},
    ]:
        assert client.post(
            base + "approve" + admin, json={**m, **patch}
        ).status_code in (409, 422)
    q = {
        "dataset": "tuition",
        "scope": "my_homeroom",
        "period": "current_semester",
        "operation": "sum",
        "metric": "outstanding",
    }
    draft = approve(m)
    query(q, status=422)
    assert "query_tuition" not in main.tools("home1")
    replacement = approve(m)
    transition(draft, status=409)
    live = transition(replacement)
    assert query(q)["rows"] == [{"value": 24000000}]
    assert "tổng học phí còn nợ của lớp 10A1 là 24.000.000 đồng" in query(q)["answer"]
    for k in ["balance_vnd", "registration_id", source]:
        assert k not in json.dumps(main.tools("home1"))
    for u in ["other", "math", "home2"]:
        assert "query_tuition" not in main.tools(u)
        query(q, u, 422)
    query(dict(q, scope="selected_class", class_name="10A2"), status=403)
    query(dict(q, metric="value"), status=422)
    query(dict(q, metric="absence_count"), status=422)
    for u in ["admin", "home1"]:
        for prompt, spec in main.model.samples(main.identity(u)):
            if spec["dataset"] == "tuition":
                out = query({"prompt": prompt, "provider": "mock"}, u)
                assert out["routing"]["executed"] == "query_tuition"
                assert out["rows"] == query(spec, u)["rows"]
    transition(live, "withdraw")
    query(q, status=422)
    assert "query_tuition" not in main.tools("home1")


def test_other_dataset(sandbox):
    m = {
        "source": "points",
        "dataset": "rewards",
        "title": "Khen thưởng",
        "keywords": "thưởng",
        "fields": {"stars": ["pts", "Số sao"]},
        "readers": ["home1"],
    }
    transition(approve(m))
    q = {
        "dataset": "rewards",
        "scope": "my_homeroom",
        "period": "current_semester",
        "operation": "sum",
        "metric": "stars",
    }
    assert query(q)["rows"] == [{"value": 140}]
    q.pop("metric")
    q.update(
        operation="count",
        filters={
            "logic": "AND",
            "conditions": [{"field": "stars", "operator": "is_null"}],
        },
    )
    assert query(q)["rows"] == [{"value": 20}]
    with sqlite3.connect(sandbox) as c:
        c.execute("ALTER TABLE points RENAME COLUMN pts TO score")
    assert "query_rewards" not in main.tools("home1")
    query(q, status=422)


def test_cross_fields(sandbox, monkeypatch):
    source = "billing_term_snapshot"
    offer = studio.inventory()["suggestions"][source]
    transition(approve(dict(offer, source=source, readers=["home1", "math"])))
    prompt = "Có bao nhiêu em còn nợ học phí và (Toán dưới 6 hoặc nghỉ từ 2 buổi)?"
    body = dict(prompt=prompt, provider="openai", mode="optimized")
    args = dict(op="count", where=["AND", ["outstanding", "gt", 0]])

    def remote(*a):
        return "query_tuition", args, {}

    monkeypatch.setattr(main.model, "remote", remote)
    assert query(body, status=422)["stages"][10]["status"] == "skip"
    args["where"].append(["AND", ["math", "lt", 6], ["absence_count", "gte", 2]])
    refused = query(body, status=422)
    # The technical reason is for Admin. The person asking gets a plain message.
    assert refused["error"] == main.CONFUSED
    assert any("HOẶC" in s.get("error", "") for s in refused["stages"])
    args["where"][2][0] = "OR"
    out = query(body)
    assert out["rows"] == [{"value": 22}]
    assert len(out["routing"]["coverage"]["sources"]) == 3
    assert (
        query(dict(body, prompt=prompt + " Lớp 10A1"), "math", 403)["stages"][3][
            "status"
        ]
        == "skip"
    )
    query(dict(out["stages"][4]["output"], scope="my_teaching_classes"), "math", 422)
    query(
        dict(out["stages"][4]["output"], scope="selected_class", class_name="10A2"),
        status=403,
    )
    fields = main.tools("math")["query_tuition"]["parameters"]["properties"]["fields"][
        "items"
    ]["enum"]
    assert "absence_count" not in fields and "subject_average" in fields


def test_v4_replay(sandbox, monkeypatch):
    from backend.llm import cross, optimized
    from benchmarks import stress_tuition as bench

    source = "billing_term_snapshot"
    offer = studio.inventory()["suggestions"][source]
    transition(approve(dict(offer, source=source, readers=["home1"])))
    u = main.identity("home1")
    assert not cross.intent("Học phí chưa thanh toán", u, "tuition")["subjects"]
    log = LOGS / "stress-tuition-v4.jsonl"
    rows = [json.loads(line) for line in log.read_text(encoding="utf8").splitlines()]
    with sqlite3.connect(sandbox) as conn:
        for row, (prompt, metric, where) in zip(rows, bench.cases, strict=True):
            assert row["prompt"] == prompt
            scope = cross.intent(prompt, u, "tuition")
            assert scope == row["route"]["coverage"]
            expected = conn.execute(
                bench.base + "SELECT " + metric + " FROM roster WHERE " + where
            ).fetchone()[0]
            call = row["call"]
            raw = optimized.expand(call["tool"], call["arguments"], u)
            assert raw == row["query"]
            assert query(raw)["rows"] == row["actual"] == [{"value": expected}]


def test_subject_binding_regression(sandbox):
    source = "billing_term_snapshot"
    offer = studio.inventory()["suggestions"][source]
    transition(approve(dict(offer, source=source, readers=["home1"])))
    with sqlite3.connect(sandbox) as conn:
        for subject_id, subject in enumerate(db.subjects, 1):
            expected = conn.execute(
                """
                select avg(g.score),sum(g.score>=7)
                from enrollments e join student_subject_results g on g.enrollment=e.id
                join billing_term_snapshot t on t.registration_id=e.id
                where e.room=1 and e.term=4 and g.subject=? and t.balance_vnd>0""",
                (subject_id,),
            ).fetchone()
            debt = {"field": "outstanding", "operator": "gt", "value": 0}
            spec = {
                "dataset": "tuition",
                "scope": "my_homeroom",
                "period": "current_semester",
                "filters": {"logic": "AND", "conditions": [debt]},
            }
            assert query(
                dict(spec, operation="avg", metric="subject_average", subject=subject)
            )["rows"][0]["value"] == pytest.approx(expected[0])
            spec["filters"]["conditions"].append(
                dict(field="subject_average", subject=subject, operator="gte", value=7)
            )
            assert (
                query(dict(spec, operation="count"))["rows"][0]["value"] == expected[1]
            )


def test_preflight_before_paid_call(sandbox, monkeypatch):
    source = "billing_term_snapshot"
    transition(
        approve(
            dict(
                studio.inventory()["suggestions"][source],
                source=source,
                readers=["home1"],
            )
        )
    )
    monkeypatch.setattr(
        main.model, "remote", lambda *a: pytest.fail("request escaped preflight")
    )

    cases = json.loads((CASES / "v4_key.json").read_text(encoding="utf8"))
    denied = [(r["user"], r["prompt"]) for r in cases if r["op"] == "deny"]
    assert len(denied) == 15
    for user, prompt in denied + [
        ("home2", "Tổng tiền học trường THPT Nam Việt"),
        ("math", "10A2 có ai bị điểm Anh văn thấp?"),
    ]:
        out = query(dict(prompt=prompt, provider="openai"), user, 403)
        assert out["stages"][3]["status"] == out["stages"][10]["status"] == "skip"
        assert out["cost"]["usd"] == 0


@pytest.mark.parametrize("repair", ["invalid", "missing", "fails"])
def test_paid_retry(monkeypatch, repair):
    from backend.llm import optimized

    optimized.cache.clear()
    calls = []

    def remote(prompt, u, tools, provider, usage):
        calls.append(len(calls))
        usage.update(prompt_tokens=120, completion_tokens=31, total_tokens=151)
        if len(calls) == 1:
            if repair == "invalid":
                raise ValueError("bad JSON")
            return (
                "query_student_performance",
                dict(op="list", fields=["student_name"]),
                usage,
            )
        assert "repair" in tools["query_student_performance"]
        args = dict(op="sum", metric="math") if repair != "fails" else dict(op="count")
        return "query_student_performance", args, usage

    monkeypatch.setattr(main.model, "remote", remote)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.anthropic.com/v1")
    body = dict(
        prompt="Cộng hết điểm Toán của lớp này giúp tôi.",
        mode="optimized",
        provider="openai",
    )
    out = query(body, status=422 if repair == "fails" else 200)
    assert len(calls) == 2 and out["routing"]["attempts"] == 2
    assert out["usage"] == dict(
        prompt_tokens=240, completion_tokens=62, total_tokens=302
    )
    assert out["cost"]["usd"] == pytest.approx(0.000055)
    if repair == "fails":
        assert out["stages"][10]["status"] == "skip"
    else:
        assert query(body)["routing"]["source"] == "cache"
    optimized.cache.clear()


@pytest.mark.parametrize(
    "wording,op,expected",
    [
        ("Điểm Hóa học qua 7,5", "gte", "gt"),
        ("Hóa học qua 7,5, Toán chưa đạt 5", "gte", "gt"),
        ("Hóa học dưới 7.5", "lte", "lt"),
        ("Hóa học tối đa 7,5", "lt", "lte"),
        ("Bỏ nhóm Hóa học dưới 7,5", "gte", "gte"),
        ("Không lấy Hóa học qua 7,5", "gte", "gte"),
        ("Hóa học qua 7,0", "gte", "gte"),
        ("Hóa học qua 7,5", "lt", "lt"),
    ],
)
def test_explicit_threshold(wording, op, expected):
    from backend import policy as p
    from backend.llm import cross

    q = p.Query.model_validate(
        dict(
            dataset=p.P,
            operation="count",
            period="current_semester",
            scope="my_homeroom",
            filters=dict(
                logic="AND",
                conditions=[
                    dict(field=p.GRADE, subject="chemistry", operator=op, value=7.5)
                ],
            ),
        )
    )
    cross.bind_grade_bounds(wording, q)
    assert q.filters.conditions[0].operator == expected
