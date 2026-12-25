"""PostgreSQL must enforce the rights by itself. Needs postgres/load.py to have run."""

import json
import time
from contextlib import contextmanager

import psycopg
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from backend import policy as p
from backend import studio
from backend.app import client_result, identity, pipeline
from backend.llm import providers
from backend.llm.examples import condition, grade, group, spec
from backend.policy import ABS, BEH, FB, GRADE, LATE, NAME, OVERALL
from backend.query import compiler, executor, postgres
from backend.storage import db

HOST = "127.0.0.1:5433/lms"
URL = f"postgresql+psycopg://lms_chatbot:lms-demo-chatbot@{HOST}"
ADMIN = f"postgresql://lms_admin:lms-demo-admin@{HOST}"
LOCAL = executor.reader()
REMOTE = postgres.Reader(URL, 5000)


def available():
    try:
        with REMOTE.engine.connect():
            return executor.DB.is_file()
    except SQLAlchemyError:
        return False


pytestmark = pytest.mark.skipif(
    not available(), reason="PostgreSQL demo is not running"
)


@pytest.fixture(autouse=True)
def use_postgres(monkeypatch):
    monkeypatch.setattr(executor, "engine", REMOTE)


@contextmanager
def changed(change, undo):
    """Change the demo database as its administrator, then put it back."""
    with psycopg.connect(ADMIN, autocommit=True) as conn:
        try:
            conn.execute(change)
            yield
        finally:
            conn.execute(undo)


def count(table, user):
    return REMOTE.execute(select(func.count().label("n")).select_from(table), user)[0][
        "n"
    ]


def rooms(user):
    stmt = select(db.room.c.school, db.room.c.name).order_by(db.room.c.id)
    return [tuple(r.values()) for r in REMOTE.execute(stmt, user)]


def ask(prompt, user="home1", **extra):
    body = json.dumps(dict(prompt=prompt, provider="mock", **extra)).encode()
    response = pipeline("natural", identity(user), body, time.perf_counter())
    return response.status_code, json.loads(client_result(response, {"id": user}).body)


# The database alone, with no filter from the application.


def test_rows_without_any_application_filter():
    assert rooms("home1") == [(1, "10A1")]
    assert rooms("home2") == [(1, "10A2")]
    assert rooms("other") == [(2, "10A1")]
    assert rooms("math") == [(1, "10A1"), (1, "10A2"), (1, "10A3")]
    assert rooms("school") == [(1, name) for name in db.classes]


@pytest.mark.parametrize("user", ["home1", "home2", "other"])
@pytest.mark.parametrize("fact", [db.grade, db.behavior, db.attendance, db.feedback])
def test_every_fact_row_belongs_to_the_class(user, fact):
    source = fact.join(db.enrollment, fact.c.enrollment == db.enrollment.c.id)
    with LOCAL.connect() as conn:
        school, room = p.users[user]["school_id"], p.users[user]["classes"][0]
        expected = conn.execute(
            select(func.count())
            .select_from(source.join(db.room, db.enrollment.c.room == db.room.c.id))
            .where(
                db.room.c.school == school,
                db.room.c.name == room,
                db.enrollment.c.term.in_([3, 4]),
            )
        ).scalar_one()
    assert 0 < count(fact, user) == expected


def test_plan_for_another_class_returns_nothing():
    # A forged plan, as if every check in the application had been skipped.
    q = p.Query.model_validate(spec(fields=[NAME]), context=p.users["home2"])
    plan = p.Plan(q, 1, ("10A2",), 4, tuple(p.subjects))
    assert REMOTE.execute(compiler.build(plan), "home1") == []
    assert REMOTE.execute(compiler.build(plan), "home2")


def test_subject_teacher():
    with REMOTE.session("math") as (conn, _):
        found = conn.execute(select(db.grade.c.subject).distinct()).scalars().all()
    assert found == [1]
    for table in (db.behavior, db.attendance, db.feedback):
        with pytest.raises(p.Denied):
            count(table, "math")


@pytest.mark.parametrize("user", [None, "", "nobody", "home1' OR '1'='1"])
def test_unknown_person_is_refused(user):
    with pytest.raises(p.Denied):
        count(db.student, user)


def test_sign_in_account_reads_nothing_by_itself():
    # Without a person's role it cannot even open the schema.
    with REMOTE.engine.connect() as conn, pytest.raises(DBAPIError, match="denied"):
        conn.execute(text("SELECT * FROM public.students")).all()


def test_role_that_does_not_match_the_account():
    with REMOTE.engine.begin() as conn:
        conn.execute(
            text(
                "SELECT set_config('app.user_id', 'home1', true), "
                "set_config('role', 'lms_school_admin', true)"
            )
        )
        assert conn.execute(select(db.student)).all() == []


def test_pooled_connection_forgets_the_last_person():
    reader = postgres.Reader(URL, 5000)
    seen = set()
    for user, name in [("home1", "10A1"), ("home2", "10A2"), ("home1", "10A1")]:
        with reader.session(user) as (conn, _):
            seen.add(conn.execute(text("SELECT pg_backend_pid()")).scalar_one())
            assert conn.execute(select(db.room.c.name)).scalars().all() == [name]
        with reader.engine.connect() as conn:
            left = conn.execute(
                text("SELECT current_setting('app.user_id', true), current_user::text")
            ).one()
        assert not left[0] and left[1] == "lms_chatbot"
    assert len(seen) == 1
    reader.engine.dispose()


def test_cannot_write():
    for sql in [
        "DELETE FROM students",
        "INSERT INTO access.accounts VALUES ('x', 'lms_school_admin', 1, NULL)",
        "CREATE TABLE public.x (id int)",
    ]:
        with pytest.raises((DBAPIError, p.Denied)):
            with REMOTE.session("home1") as (conn, _):
                conn.execute(text(sql))


# Rights changed in the database reach the chatbot without touching its code.


def test_revoked_table_disappears():
    question = "Những học sinh nào có từ 2 lần đi học muộn trở lên?"
    assert ask(question)[0] == 200
    assert ABS in p.metadata(identity("home1"), p.P)
    with changed(
        "REVOKE SELECT ON attendance FROM lms_homeroom",
        "GRANT SELECT ON attendance TO lms_homeroom",
    ):
        user = identity("home1")
        assert "query_student_attendance" not in providers.registry(user)
        assert ABS not in p.metadata(user, p.P)
        status, reply = ask(question)
        # Refused, rather than a wrong "0 học sinh".
        assert status == 403 and "rows" not in reply
        with pytest.raises(p.Denied):
            count(db.attendance, "home1")
    assert ABS in p.metadata(identity("home1"), p.P)


def test_new_assignment_opens_the_class():
    with changed(
        "INSERT INTO teacher_assignments (id, teacher, room) "
        "SELECT 99999, teacher, 3 FROM access.accounts WHERE id = 'home1'",
        "DELETE FROM teacher_assignments WHERE id = 99999",
    ):
        assert identity("home1")["classes"] == ["10A1", "10A3"]
    assert identity("home1")["classes"] == ["10A1"]


def test_database_out_of_reach(monkeypatch):
    away = postgres.Reader(URL.replace("5433", "1"), 5000)
    monkeypatch.setattr(executor, "engine", away)
    assert not executor.ready()
    with pytest.raises(HTTPException) as error:
        identity("home1")
    assert error.value.status_code == 503


def test_unsafe_setups_are_refused():
    unsafe = postgres.Reader(ADMIN.replace("://", "+psycopg://"), 5000)
    with pytest.raises(RuntimeError, match="superuser"):
        unsafe.execute(select(db.student), "home1")
    unsafe.engine.dispose()
    with changed(
        "ALTER TABLE attendance DISABLE ROW LEVEL SECURITY",
        "ALTER TABLE attendance ENABLE ROW LEVEL SECURITY",
    ):
        reader = postgres.Reader(URL, 5000)
        with pytest.raises(RuntimeError, match="attendance"):
            reader.execute(select(db.student), "home1")
        reader.engine.dispose()


# Same rights and same answers as the SQLite version.


@pytest.mark.parametrize("user", list(p.users))
def test_rights_match_the_declared_ones(user):
    assert REMOTE.context(p.users[user]) == p.users[user]


def close(rows):
    return [
        {k: pytest.approx(v) if isinstance(v, float) else v for k, v in row.items()}
        for row in rows
    ]


def same(monkeypatch, raw, user="home1", **options):
    u = identity(user)
    q = p.Query.model_validate(raw, context=u)
    plan = p.make_plan(q, p.authorize(q, u))
    stmt = compiler.build(plan, studio.resolver(q.dataset, u), **options)
    remote = executor.execute(stmt, user)
    with monkeypatch.context() as patch:
        patch.setattr(executor, "engine", LOCAL)
        assert remote == close(executor.execute(stmt))
    return remote


@pytest.mark.parametrize("user", list(p.users))
def test_every_sample(user, monkeypatch):
    for _, raw in providers.samples(identity(user)):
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


@pytest.mark.parametrize(
    "items",
    [
        [group(grade("math"), grade("literature", "gte", 8), logic="OR")],
        [grade("math", "is_null")],
        [grade("math", "ne", 0), condition(ABS, "between", [1, 3])],
        [condition(FB, "in", [0, 2]), condition(OVERALL, "gt", 6.5)],
        [condition(NAME, "eq", "x' OR 1=1 --")],
    ],
)
def test_filters(items, monkeypatch):
    for user, scope in [("home1", "my_homeroom"), ("school", "my_school")]:
        listed = {**spec(*items, fields=[NAME, OVERALL]), "scope": scope}
        same(monkeypatch, listed, user, remember=True)


def test_conversation_and_analysis(monkeypatch):
    def talk():
        token, replies = None, []
        for prompt in [
            "Những học sinh nào có điểm Toán hoặc Ngữ văn dưới 5?",
            "Điểm Tiếng Anh của bạn thứ 1?",
            "Còn học kỳ trước?",
            "Tôi nên quan tâm bạn nào trước?",
        ]:
            status, reply = ask(prompt, context=token)
            assert status == 200, reply
            token = reply.get("context")
            replies.append({k: reply.get(k) for k in ("answer", "rows", "table")})
        return replies

    remote = talk()
    monkeypatch.setattr(executor, "engine", LOCAL)
    assert remote == talk()
