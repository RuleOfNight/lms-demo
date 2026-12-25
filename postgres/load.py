"""Copy the mock SQLite data into the local PostgreSQL, then apply security.sql.

docker compose -f postgres/docker-compose.yml up -d
.venv/Scripts/python postgres/load.py

Each run drops and recreates the demo tables. It only touches the demo container.
"""

import time
from pathlib import Path

import psycopg
from sqlalchemy import MetaData, create_engine, select

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "data" / "demo.db"
ADMIN = "postgresql+psycopg://lms_admin:lms-demo-admin@127.0.0.1:5433/lms"

# Demo sign-ins: role, school, class, subject. Each teacher is looked up in
# teacher_assignments, so the rights come from data and not from this file.
ACCOUNTS = {
    "home1": ("lms_homeroom", 1, "10A1", None),
    "home2": ("lms_homeroom", 1, "10A2", None),
    "other": ("lms_homeroom", 2, "10A1", None),
    "math": ("lms_subject_teacher", 1, "10A1", "math"),
    "school": ("lms_school_admin", 1, None, None),
    "admin": ("lms_school_admin", 1, None, None),
}
TEACHER = """
    SELECT t.teacher FROM teacher_assignments t
    JOIN classes c ON c.id = t.room
    LEFT JOIN subjects s ON s.id = t.subject
    WHERE c.school = %s AND c.name = %s AND s.code IS NOT DISTINCT FROM %s::text
"""


def wait(engine):
    for _ in range(60):
        try:
            with engine.connect() as conn:
                return conn.exec_driver_sql("SHOW server_version").scalar_one()
        except Exception as error:
            if not isinstance(getattr(error, "orig", None), psycopg.OperationalError):
                raise
            time.sleep(1)
    raise SystemExit("PostgreSQL is not answering on port 5433.")


def load(source, conn):
    conn.exec_driver_sql("DROP SCHEMA IF EXISTS access CASCADE")
    conn.exec_driver_sql("DROP SCHEMA public CASCADE")
    conn.exec_driver_sql("CREATE SCHEMA public")
    tables = MetaData()
    with source.connect() as origin:
        tables.reflect(origin)
        tables.create_all(conn)
        for table in tables.sorted_tables:
            rows = origin.execute(select(table)).all()
            names = ", ".join(f'"{c.name}"' for c in table.columns)
            cursor = conn.connection.cursor()
            with cursor.copy(f'COPY "{table.name}" ({names}) FROM STDIN') as copy:
                for row in rows:
                    copy.write_row(row)
            print(f"  {table.name:26}{len(rows):>7} rows")


def secure(conn):
    conn.connection.cursor().execute((HERE / "security.sql").read_text(encoding="utf8"))
    for user, (role, school, room, subject) in ACCOUNTS.items():
        teacher = None
        if room:
            (teacher,) = conn.exec_driver_sql(TEACHER, (school, room, subject)).one()
        conn.exec_driver_sql(
            "INSERT INTO access.accounts VALUES (%s, %s, %s, %s)",
            (user, role, school, teacher),
        )


if __name__ == "__main__":
    if not SOURCE.is_file():
        raise SystemExit(
            "data/demo.db is missing. Start the chatbot once to create it."
        )
    target = create_engine(ADMIN, connect_args={"connect_timeout": 3})
    print("PostgreSQL", wait(target))
    source = create_engine("sqlite:///" + SOURCE.as_posix())
    # One transaction: a failure leaves the previous demo as it was.
    with target.begin() as conn:
        load(source, conn)
        secure(conn)
    with target.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql("ANALYZE")
    print("  GRANT and RLS applied")
