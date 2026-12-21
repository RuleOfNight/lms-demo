"""Synthetic snapshot only. Re-running keeps existing rows."""

import sqlite3
from contextlib import closing

from backend.storage.db import DB


def install(path=DB):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("""CREATE TABLE IF NOT EXISTS billing_term_snapshot (
            id INTEGER PRIMARY KEY,
            registration_id INTEGER NOT NULL UNIQUE REFERENCES enrollments(id),
            billed_vnd INTEGER NOT NULL,
            received_vnd INTEGER NOT NULL,
            balance_vnd INTEGER NOT NULL,
            CHECK (balance_vnd = billed_vnd - received_vnd AND balance_vnd >= 0)
        )""")
        conn.execute("""INSERT INTO billing_term_snapshot
            (registration_id,billed_vnd,received_vnd,balance_vnd)
            SELECT id, bill, bill-debt, debt FROM (
                SELECT id, 3000000 + term*100000 AS bill,
                       CASE WHEN student%5 < 2 THEN 0 ELSE (student%5-1)*500000 END AS debt
                FROM enrollments
            ) WHERE 1 ON CONFLICT(registration_id) DO NOTHING""")


if __name__ == "__main__":
    install()
