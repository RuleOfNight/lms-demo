from sqlalchemy import (
    BigInteger,
    and_,
    bindparam,
    cast,
    distinct,
    func,
    or_,
    select,
    true,
)
from sqlalchemy.dialects.sqlite import dialect

from backend import policy as p
from backend.storage import db


class Joins:
    """One value per enrollment, joined once and limited to the allowed classes.

    ClickHouse cannot run a subquery per student, and it reads the right side of
    a join in full. Both databases use this same shape.
    """

    def __init__(self, plan):
        self.sources = {}
        e = db.enrollment.alias("scope_enrollment")
        room = db.room.alias("scope_class")
        self.scope = (
            select(e.c.id)
            .select_from(e.join(room, room.c.id == e.c.room))
            .where(
                room.c.school == plan.school,
                room.c.name.in_(plan.rooms),
                e.c.term == plan.term,
            )
            .correlate(None)
        )

    def add(self, name, link, columns, *where, total=False, match=None):
        if name not in self.sources:
            stmt = select(link.label("link"), *columns).where(
                link.in_(self.scope), *where
            )
            source = (stmt.group_by(link) if total else stmt).subquery(name)
            on = source.c.link == db.enrollment.c.id
            if match is not None:
                on = and_(on, match(source.c))
            self.sources[name] = source, on
        return self.sources[name][0].c

    def attach(self, source):
        for joined, on in self.sources.values():
            source = source.outerjoin(joined, on)
        return source


def expression(joins, field, subject=None):
    if field == p.NAME:
        return db.student.c.name
    if field == p.CLASS:
        return db.room.c.name
    if field == "subject":
        return db.subject.c.code
    g = db.grade.c
    if field == p.OVERALL:
        return joins.add(
            "overall",
            g.enrollment,
            [func.avg(g.score).label("score")],
            g.subject.in_(range(1, len(db.subjects) + 1)),
            total=True,
        ).score
    if field == p.GRADE and subject:
        code = list(db.subjects).index(subject) + 1
        return joins.add(
            "grade_" + subject, g.enrollment, [g.score], g.subject == code
        ).score
    if field == p.GRADE:
        return joins.add(
            "grade_each",
            g.enrollment,
            [g.subject.label("subject_id"), g.score],
            match=lambda c: c.subject_id == db.subject.c.id,
        ).score
    if field == p.BEH:
        b = db.behavior.c
        return joins.add("conduct", b.enrollment, [b.score]).score
    t = {p.FB: db.feedback, p.LATE: db.attendance, p.ABS: db.attendance}[field]
    where = (
        [] if field == p.FB else [t.c.kind == ("late" if field == p.LATE else "absent")]
    )
    total = joins.add(
        "total_" + field,
        t.c.enrollment,
        # ClickHouse counts are unsigned and do not mix with signed parameters.
        [cast(func.count(), BigInteger).label("total")],
        *where,
        total=True,
    ).total
    # A student without any record has no joined row, which means zero.
    return func.coalesce(total, 0)


def predicate(node, resolve):
    # Đệ quy giữ nguyên dấu ngoặc khi người hỏi kết hợp nhiều nhóm AND/OR.
    if isinstance(node, p.Group):
        return (and_ if node.logic == "AND" else or_)(
            *(predicate(x, resolve) for x in node.conditions)
        )
    x = resolve(node.field, node.subject)
    v = node.value
    return {
        "lt": lambda: x < v,
        "lte": lambda: x <= v,
        "gt": lambda: x > v,
        "gte": lambda: x >= v,
        "eq": lambda: x == v,
        "ne": lambda: x != v,
        "in": lambda: x.in_(v),
        "between": lambda: x.between(*v),
        "is_null": lambda: x.is_(None),
        "is_not_null": lambda: x.is_not(None),
    }[node.operator]()


def filter_columns(q):
    # Chỉ số dùng để lọc nhưng chưa có trong kết quả, để bảng cho thấy vì sao có tên.
    found = dict.fromkeys(
        (c.field, c.subject)
        for c in p.leaves(q.filters)
        if c.field not in (p.NAME, p.CLASS)
        and not c.operator.startswith("is_")
        and not (c.field in q.fields and c.subject in (None, q.subject))
    )
    return list(found)[:6]


def take_details(q, rows):
    """Move display-only values out of the rows, which keep the requested shape."""
    names = [row[p.NAME] for row in rows]
    columns = filter_columns(q)
    details = {
        "columns": [dict(field=field, subject=subject) for field, subject in columns],
        "values": [
            [row.pop(f"_filter{i}") for i in range(len(columns))] for row in rows
        ],
    }
    if len(set(names)) < len(names):
        details["codes"] = [f"HS{row['_student']:04d}" for row in rows]
    return details


def build(plan: p.Plan, resolver=expression, *, remember=False, students=None):
    # Studio truyền resolver để ánh xạ cả trường mới như học phí sang biểu thức SQL.
    q = plan.query
    joins = Joins(plan)

    def resolve(field, subject=None):
        return resolver(joins, field, subject)

    e = db.enrollment
    source = e.join(db.student).join(db.room)
    mandatory = [
        db.room.c.school == plan.school,
        db.room.c.name.in_(plan.rooms),
        e.c.term == plan.term,
    ]
    if "subject" in q.group_by:
        source = source.join(db.subject, true())
        mandatory.append(db.subject.c.code.in_(plan.subjects))
    columns = {k: resolve(k, q.subject).label(k) for k in q.fields + q.group_by}
    if remember:
        columns["_student"] = e.c.student.label("_student")
        columns["_room"] = db.room.c.name.label("_room")
        for i, (field, subject) in enumerate(filter_columns(q)):
            columns[f"_filter{i}"] = resolve(field, subject).label(f"_filter{i}")
    if students is not None:
        mandatory.append(
            e.c.student.in_(bindparam("context_student", students, expanding=True))
        )
    if not q.fields:
        # nullif keeps the metric nullable, so that ClickHouse returns NULL rather
        # than 0 when no student matches. No metric is ever -1.
        value = (
            func.count(distinct(e.c.student))
            if not q.metric
            else {"avg": func.avg, "min": func.min, "max": func.max, "sum": func.sum}[
                q.operation
            ](func.nullif(resolve(q.metric, q.subject), -1))
        )
        columns["value"] = value.label("value")
    # Dựng bộ lọc trước để biết đủ các bảng cần nối.
    filters = [predicate(q.filters, resolve)] if q.filters else []
    # Luôn áp phạm vi của Plan trước. Bộ lọc của AI nối bằng AND, kể cả khi chứa OR.
    stmt = (
        select(*columns.values())
        .select_from(joins.attach(source))
        .where(*mandatory, *filters)
    )
    for k in q.group_by:
        stmt = stmt.group_by(columns[k])
    for order in q.order_by:
        col = columns[order.field]
        stmt = stmt.order_by(
            (col.asc() if order.direction == "asc" else col.desc()).nulls_last()
        )
    if q.fields:
        stmt = stmt.order_by(e.c.student)
    else:
        stmt = stmt.order_by(*(columns[k] for k in q.group_by))
    return stmt.limit(q.limit)


def render(stmt):
    return stmt.compile(
        dialect=dialect(paramstyle="named"), compile_kwargs={"render_postcompile": True}
    )
