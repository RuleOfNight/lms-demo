import sqlite3
import time

from sqlalchemy import Select, create_engine
from sqlalchemy.pool import NullPool

from backend.policy import TIMEOUT
from backend.storage.db import DB


def reader(path=DB):
    return create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(
            path.as_uri() + "?mode=ro", uri=True, timeout=TIMEOUT / 1000
        ),
        poolclass=NullPool,
    )


engine = reader()


def execute(stmt):
    if not isinstance(stmt, Select):
        raise ValueError("Chỉ cho phép đọc.")
    with engine.connect() as conn:
        deadline = time.monotonic() + TIMEOUT / 1000
        conn.connection.driver_connection.set_progress_handler(
            lambda: int(time.monotonic() > deadline), 500
        )
        return [dict(row) for row in conn.execute(stmt).mappings()]
