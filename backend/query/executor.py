import os
import sqlite3
import time

import httpx
from sqlalchemy import Select, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from backend.policy import TIMEOUT
from backend.query import clickhouse, postgres
from backend.storage.db import DB


def reader(path=DB):
    return create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(
            path.as_uri() + "?mode=ro", uri=True, timeout=TIMEOUT / 1000
        ),
        poolclass=NullPool,
    )


def connect():
    kind = os.getenv("DATABASE", "sqlite")
    if kind == "sqlite":
        return reader()
    if kind == "postgres":
        return postgres.Reader(
            os.getenv(
                "POSTGRES_URL",
                "postgresql+psycopg://lms_chatbot@127.0.0.1:5433/lms",
            ),
            TIMEOUT,
        )
    if kind != "clickhouse":
        raise ValueError("DATABASE phải là sqlite, clickhouse hoặc postgres.")
    return clickhouse.Reader(
        os.getenv("CLICKHOUSE_URL", "http://127.0.0.1:8123"),
        os.getenv("CLICKHOUSE_DATABASE", "lms_demo"),
        os.getenv("CLICKHOUSE_USER", "lms_reader"),
        os.getenv("CLICKHOUSE_PASSWORD", ""),
        TIMEOUT,
    )


engine = connect()


def database():
    if isinstance(engine, clickhouse.Reader):
        return "clickhouse"
    return "postgres" if isinstance(engine, postgres.Reader) else "sqlite"


def context(user):
    # Only PostgreSQL holds real rights. The others use the ones in policy.py.
    return engine.context(user) if database() == "postgres" else user


def can_read(user, table):
    return database() != "postgres" or engine.can_read(user, table)


def schema():
    # ClickHouse declares no keys and PostgreSQL hides tables by role, so dataset
    # discovery reads the SQLite source.
    return engine if database() == "sqlite" else reader()


def ready():
    if database() == "sqlite":
        return DB.is_file()
    try:
        engine.check()
        if database() == "clickhouse":
            engine.query("SELECT 1")
        else:
            with engine.engine.connect():
                pass
        return True
    except (RuntimeError, httpx.HTTPError, SQLAlchemyError):
        return False


def execute(stmt, user=None):
    if not isinstance(stmt, Select):
        raise ValueError("Chỉ cho phép đọc.")
    if database() == "clickhouse":
        return engine.execute(stmt)
    if database() == "postgres":
        # Without a person the query is refused, because RLS needs to know who asks.
        return engine.execute(stmt, user)
    with engine.connect() as conn:
        deadline = time.monotonic() + TIMEOUT / 1000
        conn.connection.driver_connection.set_progress_handler(
            lambda: int(time.monotonic() > deadline), 500
        )
        return [dict(row) for row in conn.execute(stmt).mappings()]
