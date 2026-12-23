"""Both databases must give the same answers. Needs clickhouse/load.py to have run."""

import json

import httpx
import pytest

from backend import policy as p
from backend import studio
from backend.app import client_result, identity, pipeline
from backend.llm import providers
from backend.llm.examples import condition, grade, group, spec
from backend.policy import ABS, BEH, FB, GRADE, LATE, NAME, OVERALL
from backend.query import clickhouse, compiler, executor

LOCAL = executor.reader()
REMOTE = clickhouse.Reader(
    "http://127.0.0.1:8123", "lms_demo", "lms_reader", "lms-demo-reader", 5000
)


def available():
    try:
        REMOTE.check()
        return executor.DB.is_file()
    except (RuntimeError, httpx.HTTPError):
        return False


pytestmark = pytest.mark.skipif(
    not available(), reason="ClickHouse demo is not running"
)


def close(rows):
    return [
        {k: pytest.approx(v) if isinstance(v, float) else v for k, v in row.items()}
        for row in rows
    ]


def both(monkeypatch, run):
    results = []
    for engine in (LOCAL, REMOTE):
        monkeypatch.setattr(executor, "engine", engine)
        results.append(run())
    return results


def same(monkeypatch, raw, user="home1", **options):
    u = identity(user)
    q = p.Query.model_validate(raw, context=u)
    plan = p.make_plan(q, p.authorize(q, u))
    stmt = compiler.build(plan, studio.resolver(q.dataset, u), **options)
    local, remote = both(monkeypatch, lambda: executor.execute(stmt))
    assert remote == close(local)
    return remote


@pytest.mark.parametrize("user", list(p.users))
def test_every_sample(user, monkeypatch):
    for question, raw in providers.samples(identity(user)):
        same(monkeypatch, raw, user, remember=NAME in raw.get("fields", []))


@pytest.mark.parametrize("metric", [BEH, ABS, LATE, FB, OVERALL, GRADE])
@pytest.mark.parametrize("operation", ["avg", "min", "max", "sum"])
def test_metrics_with_and_without_matches(metric, operation, monkeypatch):
    raw = spec(operation=operation, metric=metric)
    if metric == GRADE:
        raw["subject"] = "math"
    assert same(monkeypatch, raw)[0]["value"] is not None
    raw = {**raw, "filters": group(condition(BEH, "eq", 0))}
    assert same(monkeypatch, raw) == [{"value": None}]


def test_conversation_and_awkward_text(monkeypatch):
    user = identity("home1")

    def talk():
        token, replies = None, []
        for prompt in [
            "Những học sinh nào có điểm Toán hoặc Ngữ văn dưới 5?",
            "Điểm Tiếng Anh của bạn thứ 1?",
            "Còn học kỳ trước?",
        ]:
            body = dict(prompt=prompt, provider="mock", context=token)
            response = pipeline("natural", user, json.dumps(body).encode(), 0)
            assert response.status_code == 200, response.body
            reply = json.loads(client_result(response, user).body)
            token = reply["context"]
            replies.append({k: reply[k] for k in ("answer", "rows", "suggestion")})
        return replies

    local, remote = both(monkeypatch, talk)
    assert local == remote
    for name in ["x' OR 1=1 --", "a\\b\tc\nd", "{school_1:Int64} :param"]:
        assert same(monkeypatch, spec(condition(NAME, "eq", name))) == [{"value": 0}]


@pytest.mark.parametrize(
    "items",
    [
        [group(grade("math"), grade("literature", "gte", 8), logic="OR")],
        [grade("math", "is_null")],
        [grade("math", "is_not_null"), condition(LATE, "eq", 0)],
        [grade("math", "ne", 0), condition(ABS, "between", [1, 3])],
        [condition(FB, "in", [0, 2]), condition(OVERALL, "gt", 6.5)],
        [condition(BEH, "lte", 70), condition(ABS, "ne", 0)],
    ],
)
def test_filters(items, monkeypatch):
    for user, scope in [
        ("home1", "my_homeroom"),
        ("other", "my_homeroom"),
        ("school", "my_school"),
    ]:
        same(monkeypatch, {**spec(*items), "scope": scope}, user)
        listed = {**spec(*items, fields=[NAME, OVERALL]), "scope": scope}
        same(monkeypatch, listed, user, remember=True)


def test_account_cannot_write():
    before = REMOTE.query("SELECT count() AS n FROM students")
    response = REMOTE.client.post(
        "/", content=b"INSERT INTO lms_demo.students VALUES (9999, 'x')"
    )
    assert response.is_error
    assert REMOTE.query("SELECT count() AS n FROM students") == before
