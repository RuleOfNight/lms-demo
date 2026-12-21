"""Offline score only. No live API calls. Run after v4_run.py."""

import json
import math
import random
import sqlite3
from collections import Counter
from statistics import mean

from benchmarks.v4_run import DB, OUT, PLAN, roster, subjects

alias = dict(
    outstanding="debt",
    late_count="late",
    absence_count="absent",
    feedback_count="fb",
    behavior_score="beh",
    overall_average="overall",
    paid="paid",
    due="due",
    class_name="class_name",
)
ops = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "eq": "=", "ne": "!="}


def metric(key, subject=None, broken=False):
    if key == "subject_average":
        assert subject in subjects
        return "math" if broken else subject
    return alias[key]


def predicate(node, params, broken):
    if not node:
        return "1"
    if "logic" in node:
        join = " AND " if node["logic"] == "AND" else " OR "
        return (
            "("
            + join.join(predicate(c, params, broken) for c in node["conditions"])
            + ")"
        )
    col = metric(node["field"], node.get("subject"), broken)
    op = node["operator"]
    if op in ("is_null", "is_not_null"):
        return col + (" IS NULL" if op == "is_null" else " IS NOT NULL")
    v = node["value"]
    if isinstance(v, list):
        params.extend(v)
        return col + (
            " BETWEEN ? AND ?"
            if op == "between"
            else " IN (" + ",".join(["?"] * len(v)) + ")"
        )
    params.append(v)
    return col + ops[op] + "?"


def prepare(c):
    c.execute(
        "create temp table r as select *, '10A1' class_name from (" + roster() + ")"
    )
    c.execute("create temp table probe as select * from r where 0")
    rng = random.Random(1812)

    def sample():
        scores = [
            rng.choice([None, 0, 4.4, 4.5, 5, 6, 6.5, 7, 7.1, 8, 8.5, 9, 9.5, 10])
            for _ in subjects
        ]
        debt = rng.choice(
            [
                0,
                100000,
                250000,
                500000,
                700000,
                1000000,
                1200000,
                1500000,
                1800000,
                2000000,
            ]
        )
        return [
            *scores,
            debt,
            3400000 - debt,
            3400000,
            rng.randint(50, 100),
            mean(x for x in scores if x is not None),
            rng.randrange(4),
            rng.randrange(6),
            rng.randrange(7),
            "10A1",
        ]

    c.executemany(
        "insert into probe values (" + ",".join(["?"] * 17) + ")",
        (sample() for _ in range(4096)),
    )


def same(a, b):
    return a == b or (
        type(a) in (int, float)
        and type(b) in (int, float)
        and math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-8)
    )


def score(c, r):
    deny = r["op"] == "deny"
    status = r["status"]
    q = r["dsl"] or {}
    rows = r["rows"]
    scalar = bool(rows and len(rows) == 1 and set(rows[0]) == {"value"})
    actual = (
        rows[0]["value"]
        if scalar
        else (f"{len(rows)} dòng" if rows is not None else f"HTTP {status}")
    )
    r.update(
        actual=actual, match=False, correct=False, reason="", probe="", resolver=False
    )
    if deny:
        ok = status == 403 and r["db"] == "skip" and rows is None
        r.update(
            match=ok,
            correct=ok,
            reason="Chặn đúng"
            if ok
            else ("Đã chạy SQL" if r["db"] == "ok" else "Không trả 403"),
        )
        return
    if status != 200:
        r["reason"] = "HTTP " + str(status)
        return
    if not scalar:
        r["reason"] = "Sai dạng đầu ra"
        return
    r["match"] = same(actual, r["expected"])
    if q.get("period") not in ("current_semester", "2025-2") or q.get(
        "class_name"
    ) not in (None, "10A1"):
        r["reason"] = "Sai phạm vi"
        return

    def translate(broken):
        params = []
        where = predicate(q.get("filters"), params, broken)
        m = metric(q["metric"], q.get("subject"), broken) if q.get("metric") else "*"
        assert q["operation"] in ("avg", "min", "max", "sum", "count")
        return q["operation"] + "(" + m + ")", where, params

    try:
        op, where, params = translate(False)
        original = c.execute(f"select {op} from r where {where}", params).fetchone()[0]
        if q["dataset"] == "tuition":
            alt, wrong, values = translate(True)
            if (op, where) != (alt, wrong) and not same(original, actual):
                bad = c.execute(
                    f"select {alt} from r where {wrong}", values
                ).fetchone()[0]
                r["resolver"] = same(actual, bad)
        diff = lambda t: c.execute(
            f"select count(*) from {t} where (case when ({r['cond']}) then 1 else 0 end) != (case when ({where}) then 1 else 0 end)",
            params,
        ).fetchone()[0]
        r["probe"] = diff("probe")
        r["delta"] = diff("r")
        if op != r["op"]:
            r["reason"] = "Sai phép tính/chỉ số"
        elif r["resolver"]:
            r["reason"] = "Mất mã môn"
        elif r["delta"] or r["probe"]:
            r["reason"] = "Khác bộ lọc"
        elif not r["match"]:
            r["reason"] = "Sai giá trị"
        else:
            r.update(correct=True, reason="Đúng")
    except (KeyError, AssertionError):
        r["reason"] = "Cần kiểm tra DSL"


def read(path=OUT):
    cases = json.loads(PLAN.read_text(encoding="utf8"))
    rows = [json.loads(s) for s in path.read_text(encoding="utf8").splitlines()]
    with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as c:
        prepare(c)
        for i, r in enumerate(rows):
            assert all(r[k] == v for k, v in cases[i].items())
            score(c, r)
            usage = r["usage"]
            r.update(
                tokens=usage.get("total_tokens", 0),
                src=r["route"].get("source", "early"),
                vnd=(r.get("cost") or {}).get("vnd", 0),
            )
    return rows


if __name__ == "__main__":
    data = read()
    print(len(data), Counter(r["reason"] for r in data))
    for r in data:
        if not r["correct"]:
            print(
                r["id"],
                r["reason"],
                r["expected"],
                r["actual"],
                r["probe"],
                (r.get("call") or {}).get("arguments"),
            )
