import os
import sqlite3
import time

import httpx
from sqlalchemy import Select, create_engine
from sqlalchemy.pool import NullPool

from backend.policy import TIMEOUT
from backend.query import clickhouse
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
    if kind != "clickhouse":
        raise ValueError("DATABASE phải là sqlite hoặc clickhouse.")
    return clickhouse.Reader(
        os.getenv("CLICKHOUSE_URL", "http://127.0.0.1:8123"),
        os.getenv("CLICKHOUSE_DATABASE", "lms_demo"),
        os.getenv("CLICKHOUSE_USER", "lms_reader"),
        os.getenv("CLICKHOUSE_PASSWORD", ""),
        TIMEOUT,
    )


engine = connect()


def database():
    return "clickhouse" if isinstance(engine, clickhouse.Reader) else "sqlite"


def schema():
    # ClickHouse declares no keys, so dataset discovery reads the SQLite source.
    return reader() if database() == "clickhouse" else engine


def ready():
    if database() == "sqlite":
        return DB.is_file()
    try:
        engine.check()
        engine.query("SELECT 1")
        return True
    except (RuntimeError, httpx.HTTPError):
        return False


def execute(stmt):
    if not isinstance(stmt, Select):
        raise ValueError("Chỉ cho phép đọc.")
    if database() == "clickhouse":
        return engine.execute(stmt)
    with engine.connect() as conn:
        deadline = time.monotonic() + TIMEOUT / 1000
        conn.connection.driver_connection.set_progress_handler(
            lambda: int(time.monotonic() > deadline), 500
        )
        return [dict(row) for row in conn.execute(stmt).mappings()]
