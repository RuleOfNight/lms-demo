from sqlalchemy import and_, bindparam, distinct, func, or_, select, true
from sqlalchemy.dialects.sqlite import dialect

from backend import policy as p
from backend.storage import db


def expression(field, subject=None):
    e = db.enrollment.c
    if field == p.NAME:
        return db.student.c.name
    if field == p.CLASS:
        return db.room.c.name
    if field == "subject":
        return db.subject.c.code
    if field == p.OVERALL:
        g = db.grade.c
        return (
            select(func.avg(g.score))
            .where(g.enrollment == e.id, g.subject.in_(range(1, len(db.subjects) + 1)))
            .scalar_subquery()
        )
    if field == p.GRADE:
        g = db.grade.c
        code = list(db.subjects).index(subject) + 1 if subject else db.subject.c.id
        return (
            select(g.score)
            .where(g.enrollment == e.id, g.subject == code)
            .correlate(db.enrollment, db.subject)
            .scalar_subquery()
        )
    if field == p.BEH:
        b = db.behavior.c
        return select(b.score).where(b.enrollment == e.id).scalar_subquery()
    t = {p.FB: db.feedback, p.LATE: db.attendance, p.ABS: db.attendance}[field]
    stmt = select(func.count()).select_from(t).where(t.c.enrollment == e.id)
    if field != p.FB:
        stmt = stmt.where(t.c.kind == ("late" if field == p.LATE else "absent"))
    return stmt.scalar_subquery()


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


def build(plan: p.Plan, resolve=expression, *, remember=False, student=None):
    # Studio truyền hàm resolve để ánh xạ cả trường mới như học phí sang biểu thức SQL.
    q = plan.query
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
    if student is not None:
        mandatory.append(e.c.student == bindparam("context_student", student))
    if not q.fields:
        value = (
            func.count(distinct(e.c.student))
            if not q.metric
            else {"avg": func.avg, "min": func.min, "max": func.max, "sum": func.sum}[
                q.operation
            ](resolve(q.metric, q.subject))
        )
        columns["value"] = value.label("value")
    # Luôn áp phạm vi của Plan trước. Bộ lọc của AI nối bằng AND, kể cả khi chứa OR.
    stmt = select(*columns.values()).select_from(source).where(*mandatory)
    if q.filters:
        stmt = stmt.where(predicate(q.filters, resolve))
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
