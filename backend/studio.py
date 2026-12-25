"""Local sandbox catalog. Only approved logical metadata goes into model tools."""

import json
import re
from functools import lru_cache
from threading import RLock
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import Integer, column, inspect, table

from backend import policy as p
from backend.llm import cross
from backend.llm.routing import normalize
from backend.query import compiler, executor
from backend.storage import db

STORE = db.DB.with_suffix(".catalog.json")
lock = RLock()


def admin(user: str):
    if user != "admin":
        raise HTTPException(403, "Chỉ Admin được dùng bảng điều khiển và debug.")


router = APIRouter(prefix="/api/studio", dependencies=[Depends(admin)])


class Mapping(p.Strict):
    source: p.Key
    dataset: p.Key
    title: str = Field(min_length=2, max_length=60)
    keywords: str
    fields: dict[p.Key, Annotated[list[str], Field(min_length=2, max_length=2)]] = (
        Field(min_length=1, max_length=14)
    )
    readers: list[str] = Field(min_length=1, max_length=5)


def read():
    return json.loads(STORE.read_text(encoding="utf8")) if STORE.exists() else {}


def save(state):
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(STORE)


@lru_cache(maxsize=4)
def discover(engine, version):
    with engine.connect() as conn:
        inspector = inspect(conn)
        result = {}
        for name in inspector.get_table_names():
            cols = inspector.get_columns(name)
            fks = inspector.get_foreign_keys(name)
            links = [
                f["constrained_columns"][0]
                for f in fks
                if f["referred_table"] == db.enrollment.name
                and f["referred_columns"] == ["id"]
                and len(f["constrained_columns"]) == 1
            ]
            pk = inspector.get_pk_constraint(name)["constrained_columns"]
            unique = [pk] + [
                u["column_names"] for u in inspector.get_unique_constraints(name)
            ]
            unique += [
                i["column_names"]
                for i in inspector.get_indexes(name)
                if i["unique"]
                and i.get("dialect_options", {}).get("sqlite_where") is None
            ]
            keys = set(pk).union(*(f["constrained_columns"] for f in fks))
            metrics = [
                c["name"]
                for c in cols
                if c["name"] not in keys and isinstance(c["type"], Integer)
            ]
            reason = ""
            if name in db.meta.tables:
                reason = "Bảng lõi LMS"
            elif len(links) != 1 or links not in unique:
                reason = "Cần một khóa ngoại duy nhất tới enrollments.id (UNIQUE)"
            elif not metrics:
                reason = "Thiếu chỉ số INTEGER"
            result[name] = {
                "columns": {c["name"]: str(c["type"]) for c in cols},
                "link": links[0] if len(links) == 1 else None,
                "metrics": metrics,
                "reason": reason,
            }
        return result


@lru_cache(maxsize=1)
def mirror():
    return executor.schema()


def schema_engine():
    # Keep one engine object, because discover() caches its result by engine.
    return executor.engine if executor.database() == "sqlite" else mirror()


def scan():
    engine = schema_engine()
    with engine.connect() as conn:
        version = conn.exec_driver_sql("PRAGMA schema_version").scalar_one()
    return discover(engine, version)


def valid(item, tables):
    t = tables.get(item["source"])
    return (
        t
        and not t["reason"]
        and t["link"] == item["link"]
        and all(pair[0] in t["metrics"] for pair in item["fields"].values())
    )


@router.get("/scan")
def inventory():
    with lock:
        tables = scan()
        return {
            "suggestions": json.loads(
                db.DB.with_name("glossary.json").read_text(encoding="utf8")
            ),
            "tables": tables,
            "datasets": [
                dict(i, valid=bool(valid(i, tables))) for i in read().values()
            ],
            "readers": {
                k: v["role"]
                for k, v in p.users.items()
                if v["school_id"] == p.users["admin"]["school_id"]
            },
        }


@router.post("/approve")
def approve(body: Mapping):
    with lock:
        state = read()
        tables = scan()
        t = tables.get(body.source)
        reserved = {*p.owners, *db.subjects, "subject", "value", "all_subjects"}
        if (
            not t
            or t["reason"]
            or any(pair[0] not in t["metrics"] for pair in body.fields.values())
        ):
            raise HTTPException(422, "Bảng hoặc cột không đủ điều kiện.")
        if (
            set(body.fields) & reserved
            or body.dataset in p.datasets
            or body.dataset in state
            and state[body.dataset]["live"]
            or any(
                i["source"] == body.source and d != body.dataset
                for d, i in state.items()
            )
        ):
            raise HTTPException(
                409, "Trùng tên, nguồn đã có mapping hoặc dataset đang hoạt động."
            )
        public = " ".join(
            [
                body.dataset,
                body.title,
                *body.fields,
                *(v[1] for v in body.fields.values()),
            ]
        )
        if any(
            re.search(r"\b" + re.escape(key) + r"\b", public, re.IGNORECASE)
            for key in [body.source, t["link"], *t["metrics"]]
        ):
            raise HTTPException(
                422, "Dùng tên nghiệp vụ riêng, tránh đưa tên vật lý vào công cụ AI."
            )
        if (
            not set(body.readers) <= inventory()["readers"].keys()
            or len({v[0] for v in body.fields.values()}) != len(body.fields)
            or not normalize(body.title)
            or not normalize(body.keywords)
            or any(not normalize(v[1]) for v in body.fields.values())
        ):
            raise HTTPException(422, "Kiểm tra quyền, tên, từ khóa và các cột đã chọn.")
        item = dict(body.model_dump(), link=t["link"], live=False, revision=uuid4().hex)
        state[body.dataset] = item
        save(state)
        return item


@router.post("/{dataset}/{revision}/{action}")
def publish(dataset: str, revision: str, action: str):
    with lock:
        state = read()
        item = state.get(dataset)
        if (
            not item
            or revision != item["revision"]
            or action not in ("publish", "withdraw")
            or item["live"] == (action == "publish")
        ):
            raise HTTPException(409, "Phiên bản đã thay đổi. Quét lại dữ liệu.")
        if action == "publish" and not valid(item, scan()):
            raise HTTPException(409, "Cấu trúc bảng đã thay đổi. Duyệt lại mapping.")
        item.update(live=action == "publish", revision=uuid4().hex)
        save(state)
        return item


def context(user):
    with lock:
        items = {
            d: i
            for d, i in read().items()
            if i["live"]
            and user["id"] in i["readers"]
            and executor.can_read(user["id"], i["source"])
        }
        if not items:
            return user
        tables = scan()
        published = {
            d: {
                "title": i["title"],
                "keywords": i["keywords"],
                "revision": i["revision"],
                "fields": {k: v[1] for k, v in i["fields"].items()},
            }
            for d, i in items.items()
            if valid(i, tables)
        }
        return dict(
            user,
            published=published,
            permissions=user["permissions"] + [d + ".read" for d in published],
        )


def route(prompt, user, tools, retrieve):
    text = " " + normalize(prompt) + " "
    hits = []
    with lock:
        for d, item in read().items():
            if item["live"] and any(
                " " + normalize(w) + " " in text
                for w in item["keywords"].split(",")
                if normalize(w)
            ):
                hits.append("query_" + d)
    for d, item in user.get("published", {}).items():
        if "query_" + d not in hits and any(
            " " + normalize(v) + " " in text for v in item["fields"].values()
        ):
            hits.append("query_" + d)
    if hits:
        allowed = [k for k in hits if k in tools]
        p.permit(allowed and len(allowed) == len(hits))
        p.require(
            len(allowed) == 1,
            "Chỉ hỗ trợ một dataset mở rộng mỗi lần cùng các chỉ số LMS.",
        )
        scope = cross.intent(prompt, user, allowed[0].removeprefix("query_"))
        return dict(
            retrieved=allowed,
            method="V5 · " + " + ".join(scope["sources"]),
            matched=allowed,
            coverage=scope,
        )
    return retrieve(prompt, tools)


def resolver(dataset, user):
    if dataset in p.datasets:
        return compiler.expression
    with lock:
        item = read().get(dataset)
        p.permit(
            item
            and item["live"]
            and user["id"] in item["readers"]
            and user["published"][dataset]["revision"] == item["revision"]
            and valid(item, scan())
        )
        link = item["link"]
        fields = item["fields"]
        source = table(
            item["source"],
            column(link),
            *(column(v[0], Integer) for v in fields.values()),
        )

    def resolve(joins, key, subject=None):
        if key in p.owners:
            return compiler.expression(joins, key, subject)
        columns = [
            source.c[name] for name in dict.fromkeys(v[0] for v in fields.values())
        ]
        return joins.add("extra_" + dataset, source.c[link], columns)[fields[key][0]]

    return resolve
