"""Copy the mock SQLite data into the local ClickHouse, then compare answers.

docker compose -f clickhouse/docker-compose.yml up -d
.venv/Scripts/python clickhouse/load.py
"""

import json
import re
import sqlite3
import time
from pathlib import Path

import httpx

URL = "http://127.0.0.1:8123"
ADMIN = ("lms_admin", "lms-demo-admin")
READER = ("lms_reader", "lms-demo-reader")
SOURCE = Path(__file__).resolve().parents[1] / "data" / "demo.db"

# The columns most queries filter on come first in the sort key.
KEYS = {
    "enrollments": "(room, term, student)",
    "student_subject_results": "(enrollment, subject)",
    "student_behavior": "enrollment",
    "attendance": "(enrollment, id)",
    "teacher_feedback": "(enrollment, id)",
    "billing_term_snapshot": "registration_id",
}


def run(sql, data=None, user=ADMIN, **params):
    response = httpx.post(
        URL,
        params={"query": sql, **{"param_" + k: v for k, v in params.items()}},
        content=data or b"",
        auth=user,
        timeout=60,
    )
    if response.is_error:
        raise RuntimeError(response.text.strip())
    return response.text


def rows(sql, user=READER, **params):
    text = run(sql + " FORMAT JSONCompactEachRow", user=user, **params)
    return [tuple(json.loads(line)) for line in text.splitlines()]


def wait():
    for _ in range(60):
        try:
            return run("SELECT version()").strip()
        except (httpx.HTTPError, RuntimeError):
            time.sleep(1)
    raise SystemExit("ClickHouse is not answering on port 8123.")


def column(kind, required):
    name = {"INTEGER": "Int64", "FLOAT": "Float64"}.get(kind, "String")
    return name if required else f"Nullable({name})"


def load(source):
    run("DROP DATABASE IF EXISTS lms_demo SYNC")
    run("CREATE DATABASE lms_demo")
    tables = source.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    for (table,) in tables:
        info = source.execute(f'PRAGMA table_info("{table}")').fetchall()
        columns = ", ".join(
            f"`{name}` {column(kind, required or key)}"
            for _, name, kind, required, _, key in info
        )
        run(
            f"CREATE TABLE lms_demo.`{table}` ({columns}) "
            f"ENGINE = MergeTree ORDER BY {KEYS.get(table, 'id')}"
        )
        data = source.execute(f'SELECT * FROM "{table}"').fetchall()
        lines = "\n".join(json.dumps(row, ensure_ascii=False) for row in data)
        run(
            f"INSERT INTO lms_demo.`{table}` FORMAT JSONCompactEachRow",
            lines.encode(),
        )
        copied = int(run(f"SELECT count() FROM lms_demo.`{table}`"))
        assert copied == len(data), (table, copied, len(data))
        print(f"  {table:26}{copied:>7} rows")


def create_reader():
    name, password = READER
    run(f"DROP USER IF EXISTS {name}")
    # The limits are constants: the reader cannot raise them in a query.
    # join_use_nulls keeps a missing row NULL, where ClickHouse defaults to 0.
    run(
        f"CREATE USER {name} IDENTIFIED BY '{password}' SETTINGS "
        "readonly = 1, join_use_nulls = 1, max_execution_time = 2 CONST, max_result_rows = 1000 CONST, "
        "max_memory_usage = 500000000 CONST"
    )
    run(f"GRANT SELECT ON lms_demo.* TO {name}")


# The same question for both databases. ClickHouse joins per-student totals
# where the SQLite compiler uses one subquery per student.
SCOPE = """
    FROM {db}enrollments e
    JOIN {db}students s ON s.id = e.student
    JOIN {db}classes c ON c.id = e.room
"""
WHERE = "WHERE c.school = {school:Int64} AND c.name = {room:String} AND e.term = 4"
SUBJECT = (
    "LEFT JOIN {db}student_subject_results {a} ON {a}.enrollment = e.id "
    "AND {a}.subject = {n} "
)


def grade(alias, number):
    return SUBJECT.replace("{a}", alias).replace("{n}", str(number))


LATE = """LEFT JOIN (
    SELECT enrollment, count(*) AS total FROM {db}attendance
    WHERE kind = 'late' GROUP BY enrollment
) l ON l.enrollment = e.id
"""
QUESTIONS = {
    "Toán hoặc Ngữ văn dưới 5": "SELECT s.name, m.score, v.score"
    + SCOPE
    + grade("m", 1)
    + grade("v", 2)
    + WHERE
    + " AND (m.score < 5 OR v.score < 5) ORDER BY e.student",
    "10 em điểm Toán thấp nhất": "SELECT s.name, m.score"
    + SCOPE
    + grade("m", 1)
    + WHERE
    + " ORDER BY m.score ASC NULLS LAST, e.student LIMIT 10",
    "Đi muộn từ 2 lần": "SELECT s.name, l.total"
    + SCOPE
    + LATE
    + WHERE
    + " AND l.total >= 2 ORDER BY e.student",
    "Chưa có điểm Toán": "SELECT count(*)"
    + SCOPE
    + grade("m", 1)
    + WHERE
    + " AND m.score IS NULL",
    "Trung bình từng môn": "SELECT j.code, round(avg(g.score), 6)"
    + SCOPE
    + "JOIN {db}student_subject_results g ON g.enrollment = e.id "
    + "JOIN {db}subjects j ON j.id = g.subject "
    + WHERE
    + " GROUP BY j.code ORDER BY j.code",
}


def compare(source):
    same = True
    for title, sql in QUESTIONS.items():
        for school, room in [(1, "10A1"), (1, "10A2"), (2, "10A1")]:
            values = {"school": school, "room": room}
            local = re.sub(r"\{(\w+):\w+\}", r":\1", sql.replace("{db}", ""))
            expected = source.execute(local, values).fetchall()
            actual = rows(sql.replace("{db}", "lms_demo."), **values)
            ok = expected == actual
            same &= ok
            print(f"  {'OK ' if ok else 'SAI'} {title}, trường {school} lớp {room}")
            if not ok:
                print("     SQLite    ", expected[:3])
                print("     ClickHouse", actual[:3])
    return same


def check_limits():
    attempts = {
        "ghi dữ liệu": "INSERT INTO lms_demo.students VALUES (9999, 'x')",
        "xóa bảng": "DROP TABLE lms_demo.students",
        "nới giới hạn": "SELECT 1 SETTINGS max_execution_time = 600",
        "đọc danh sách người dùng": "SELECT * FROM system.users",
    }
    safe = True
    for title, sql in attempts.items():
        try:
            run(sql, user=READER)
            safe = False
            print(f"  SAI tài khoản đọc vẫn {title} được")
        except RuntimeError as error:
            code = re.search(r"\((\w+)\) \(version", str(error))
            print(f"  OK  chặn {title} ({code[1] if code else 'từ chối'})")
    return safe


if __name__ == "__main__":
    print("ClickHouse", wait())
    with sqlite3.connect(SOURCE.as_uri() + "?mode=ro", uri=True) as source:
        load(source)
        create_reader()
        good = compare(source)
    good &= check_limits()
    raise SystemExit(0 if good else 1)
