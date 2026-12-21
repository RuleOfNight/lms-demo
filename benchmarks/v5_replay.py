"""Run saved final model proposals through current backend, entirely offline.
Latency/cost from this check must never be used for the V5 live benchmark."""

import json
import sqlite3
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import app as main
from backend.llm import optimized
from backend.storage.db import DB
from benchmarks.paths import LOGS
from benchmarks.v4_audit import prepare, read, score


def replay(rows):
    client = TestClient(main.app)
    optimized.cache.clear()
    with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as db:
        prepare(db)
        for record in rows:
            call = record["call"]

            def remote(*args):
                if not call:
                    raise ValueError("Không có đề xuất đã lưu.")
                return call["tool"], call["arguments"], {}

            with patch.object(main.model, "remote", remote):
                response = client.post(
                    "/api/query/natural",
                    params={"user": record["user"]},
                    json={
                        "prompt": record["prompt"],
                        "mode": "optimized",
                        "provider": "openai",
                    },
                )
            result = response.json()
            item = dict(
                record,
                status=response.status_code,
                rows=result.get("rows"),
                dsl=result["stages"][4].get("output"),
                db=result["stages"][10]["status"],
                error=result.get("error"),
            )
            score(db, item)
            yield dict(
                id=item["id"],
                correct=item["correct"],
                reason=item["reason"],
                status=item["status"],
                actual=item["actual"],
                dsl=item["dsl"],
                changed=item["dsl"] != record["dsl"],
                error=item["error"],
            )


if __name__ == "__main__":
    rows = read((LOGS / "v5_100.jsonl"))
    assert len(rows) == 100
    checked = list(replay(rows))
    print(sum(r["correct"] for r in checked), "of", len(checked))
    print([r["id"] for r in checked if r["changed"]])
    print([(r["id"], r["reason"]) for r in checked if not r["correct"]])
    (LOGS / "v5_offline.json").write_text(
        json.dumps(checked, ensure_ascii=False, indent=2), encoding="utf8"
    )
