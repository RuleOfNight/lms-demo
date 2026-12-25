import sqlite3
from contextlib import closing

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import studio
from backend.app import Pages, app
from backend.query import executor
from backend.storage import seed_billing


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    path = tmp_path / "data" / "demo.db"
    monkeypatch.setattr(executor, "DB", path)
    monkeypatch.setattr(executor, "engine", executor.reader(path))
    monkeypatch.setattr(studio, "STORE", path.with_suffix(".catalog.json"))
    return path


def test_fresh_deploy_and_restart(fresh_db):
    with TestClient(app) as client:
        assert client.get("/api/health").json()["ready"]
        prompt = client.get("/api/examples?user=home1").json()[4][0]
        response = client.post(
            "/api/query/natural?user=home1",
            json={"prompt": prompt, "mode": "optimized", "provider": "mock"},
        )
        assert response.status_code == 200
        assert len(response.json()["rows"]) == 10

    with closing(sqlite3.connect(fresh_db)) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM billing_term_snapshot"
        ).fetchone() == (4800,)
        conn.execute("UPDATE students SET name = 'Test' WHERE id = 1")
        conn.commit()
    before = fresh_db.read_bytes()
    with TestClient(app):
        assert fresh_db.read_bytes() == before


def test_new_versions_reach_the_browser(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("page")
    (tmp_path / "assets" / "index-abc.js").write_text("code")
    site = FastAPI()
    site.mount("/", Pages(directory=tmp_path, html=True))
    client = TestClient(site)
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    again = client.get("/", headers={"If-None-Match": page.headers["etag"]})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/assets/index-abc.js").headers["cache-control"]
    assert client.get("/assets/missing.js").status_code == 404


def test_failed_startup_leaves_no_partial_database(fresh_db, monkeypatch):
    def fail(path):
        raise RuntimeError("billing failed")

    monkeypatch.setattr(seed_billing, "install", fail)
    with pytest.raises(RuntimeError, match="billing failed"), TestClient(app):
        pass
    assert not fresh_db.exists()
