"""Run from lms-poc. Without --live, only preflight and freeze local reference."""

import json
import re
import sqlite3
import sys
import time
import unicodedata

import httpx

from backend.paths import ROOT
from backend.storage.db import DB, subjects
from benchmarks.paths import CASES, LOGS

OUT = LOGS / "v4_100.jsonl"
PLAN = CASES / "v4_key.json"


def norm(text):
    return re.sub(
        "[^a-z0-9]", "", unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    )


def roster():
    grades = ",".join(
        f"(select score from student_subject_results where enrollment=e.id and subject={i}) as {k}"
        for i, k in enumerate(subjects, 1)
    )
    return f"""select {grades},b.balance_vnd debt,b.received_vnd paid,b.billed_vnd due,h.score beh,
    (select avg(score) from student_subject_results where enrollment=e.id) overall,
    (select count(*) from teacher_feedback where enrollment=e.id) fb,
    (select count(*) from attendance where enrollment=e.id and kind='late') late,
    (select count(*) from attendance where enrollment=e.id and kind='absent') absent
    from enrollments e join classes c on c.id=e.room
    join student_behavior h on h.enrollment=e.id join billing_term_snapshot b on b.registration_id=e.id
    where e.term=4 and c.name='10A1' and c.school=1 order by e.student"""


def plan():
    old = " ".join(
        p.read_text(encoding="utf8")
        for p in [
            *LOGS.glob("stress*.jsonl"),
            *LOGS.glob("benchmark*.jsonl"),
            ROOT / "backend/llm/examples.py",
            ROOT / "benchmarks/benchmark.py",
        ]
    )
    old = norm(old)
    result = []
    with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as c:
        c.execute("create temp table r as " + roster())
        assert c.execute("select count(*) from r").fetchone()[0] == 40
        for line in (CASES / "v4_cases.txt").read_text(encoding="utf8").splitlines():
            if line.startswith("# "):
                group = line[2:]
                continue
            prompt, op, cond = line.split("|")
            assert norm(prompt) not in old and not any(
                norm(p["prompt"]) == norm(prompt) for p in result
            ), prompt
            deny = op == "deny"
            expected = (
                "403"
                if deny
                else c.execute(f"select {op} from r where {cond}").fetchone()[0]
            )
            result.append(
                dict(
                    id=len(result) + 1,
                    group=group,
                    prompt=prompt,
                    user=cond if deny else "home1",
                    op=op,
                    cond=cond,
                    expected=expected,
                )
            )
    assert len(result) == 100
    return result


def run(output=OUT):
    cases = plan()
    if PLAN.exists():
        assert cases == json.loads(PLAN.read_text(encoding="utf8"))
    else:
        PLAN.write_text(
            json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf8"
        )
    print(len(cases), "distinct prompts", flush=True)
    if "--live" not in sys.argv:
        return
    done = (
        [json.loads(x) for x in output.read_text(encoding="utf8").splitlines()]
        if output.exists()
        else []
    )
    assert [x["prompt"] for x in done] == [x["prompt"] for x in cases[: len(done)]]
    with (
        httpx.Client(base_url="http://127.0.0.1:8000/api/", timeout=65) as client,
        output.open("a", encoding="utf8") as f,
    ):
        for item in cases[len(done) :]:
            t = time.perf_counter()
            r = client.post(
                "query/natural",
                params={"user": item["user"]},
                json={
                    "mode": "optimized",
                    "provider": "openai",
                    "prompt": item["prompt"],
                },
            )
            data = r.json()
            steps = data.get("stages")
            row = dict(
                **item,
                status=r.status_code,
                rows=data.get("rows"),
                error=data.get("error"),
                route=data.get("routing"),
                call=steps[3].get("output") if steps else None,
                dsl=steps[4].get("output") if steps else None,
                db=steps[10]["status"] if steps else ("ok" if "rows" in data else "skip"),
                usage=data.get("usage") or {},
                cost=data.get("cost"),
                ms=data["ms"],
                wall_ms=round((time.perf_counter() - t) * 1000, 2),
            )
            print(json.dumps(row, ensure_ascii=False), file=f, flush=True)
            print(item["id"], r.status_code, data["ms"], flush=True)


if __name__ == "__main__":
    run((LOGS / "v5_100.jsonl") if "--v5" in sys.argv else OUT)
