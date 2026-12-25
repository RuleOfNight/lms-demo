import os
from dataclasses import dataclass
from typing import Annotated, Literal, Union

from dotenv import load_dotenv
from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    ValidationInfo,
    model_validator,
)

from backend.paths import ROOT
from backend.storage.db import classes, periods, schools, subjects

load_dotenv(ROOT / ".env")
DEPTH, CONDITIONS, ROWS, GROUPS, TIMEOUT = [
    int(os.getenv(k, str(v)))
    for k, v in zip(
        ["MAX_DEPTH", "MAX_CONDITIONS", "MAX_ROWS", "MAX_GROUPS", "TIMEOUT_MS"],
        [3, 20, 200, 3, 2000],
    )
]
P, B, A, F = (
    "student_performance",
    "student_behavior",
    "student_attendance",
    "teacher_feedback",
)
datasets = {
    P: "Kết quả học tập và chỉ số học sinh",
    B: "Điểm văn minh",
    A: "Chuyên cần",
    F: "Số nhận xét của giáo viên",
}
permissions = {d: d.replace("_", ".") + ".read" for d in datasets}
NAME, CLASS, GRADE, BEH, ABS, LATE, FB = (
    "student_name",
    "class_name",
    "subject_average",
    "behavior_score",
    "absence_count",
    "late_count",
    "feedback_count",
)
owners = {NAME: None, CLASS: None, GRADE: P, BEH: B, ABS: A, LATE: A, FB: F}
labels = dict(
    zip(
        owners,
        [
            "Họ tên",
            "Lớp",
            "Điểm trung bình môn",
            "Điểm văn minh",
            "Số buổi nghỉ",
            "Số lần muộn",
            "Số nhận xét",
        ],
    )
)
OVERALL = "overall_average"
owners[OVERALL] = P
labels[OVERALL] = "Điểm trung bình chung các môn đã có điểm trong kỳ"
ops = ["count", "list", "grouped_count", "avg", "min", "max", "sum"]
comparisons = [
    "eq",
    "ne",
    "in",
    "gt",
    "gte",
    "lt",
    "lte",
    "between",
    "is_null",
    "is_not_null",
]
scopes = ["my_homeroom", "my_teaching_classes", "my_school"]


def identity(key, role, index, rooms, school=1):
    return dict(
        id=key,
        role=role,
        school=schools[school - 1],
        school_id=school,
        classes=rooms,
        scopes=[scopes[index], "selected_class"],
        subjects=["math"] if index == 1 else list(subjects),
        periods=periods if index == 2 else periods[-2:],
        operations=ops[:-1] if index == 1 else ops,
        permissions=[permissions[P]] if index == 1 else list(permissions.values()),
    )


users = {
    u["id"]: u
    for u in [
        identity("home1", "GVCN 10A1", 0, classes[:1]),
        identity("home2", "GVCN 10A2", 0, classes[1:2]),
        identity("math", "Giáo viên Toán", 1, classes[:3]),
        identity("school", "Quản trị trường", 2, classes),
        identity("other", "GVCN 10A1 · Trường 2", 0, classes[:1], 2),
        identity("admin", "Admin", 2, classes),
    ]
}


def metadata(u, d):
    if d in u.get("published", {}):
        fields = metadata(u, P)
        for k, label in u["published"][d]["fields"].items():
            fields[k] = dict(
                description=label,
                type="integer",
                operators=comparisons,
                aggregations=u["operations"][3:],
            )
        return fields
    return {
        k: dict(
            description=labels[k],
            type="string"
            if not owner
            else "number"
            if k in (GRADE, OVERALL)
            else "integer",
            operators=comparisons if owner else comparisons[:3],
            aggregations=u["operations"][3:] if owner else [],
        )
        for k, owner in owners.items()
        if not owner
        or (
            (d == P or owner == d)
            and permissions[owner] in u["permissions"]
            and (k != OVERALL or set(u["subjects"]) == set(subjects))
        )
    }


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, str_max_length=100
    )


Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,47}$")]
Subject = Literal[*subjects]
Scalar = int | float | str


class Condition(Strict):
    field: Key
    subject: Subject | None = None
    operator: Literal[*comparisons]
    value: (
        Scalar | Annotated[list[Scalar], Field(min_length=1, max_length=30)] | None
    ) = None


def kind(v):
    return (
        "group"
        if isinstance(v, Group) or isinstance(v, dict) and "logic" in v
        else "leaf"
    )


class Group(Strict):
    logic: Literal["AND", "OR"]
    conditions: list[
        Annotated[
            Union[Annotated[Condition, Tag("leaf")], Annotated["Group", Tag("group")]],
            Discriminator(kind),
        ]
    ] = Field(min_length=1, max_length=CONDITIONS)


class Order(Strict):
    field: Key
    direction: Literal["asc", "desc"] = "asc"


class Query(Strict):
    dataset: Key
    operation: Literal[*ops]
    scope: Literal[*scopes, "selected_class"]
    class_name: str | None = None
    period: Literal["current_semester", *periods]
    fields: list[Key] = Field(default_factory=list, max_length=16)
    metric: Key | None = None
    subject: Subject | None = None
    filters: Group | None = None
    group_by: list[Literal["class_name", "student_name", "subject"]] = Field(
        default_factory=list, max_length=GROUPS
    )
    order_by: list[Order] = Field(default_factory=list, max_length=4)
    limit: int = Field(default=min(200, ROWS), ge=1, le=ROWS)

    @model_validator(mode="after")
    def catalog_keys(self, info: ValidationInfo):
        published = (info.context or {}).get("published", {})
        if self.dataset in published:
            valid = set(metadata(info.context, self.dataset))
            require(
                bool(references(self) & published[self.dataset]["fields"].keys()),
                "Thiếu chỉ số dataset.",
            )
        else:
            require(
                self.dataset in datasets,
                "Dataset chưa công bố hoặc chưa được cấp quyền.",
            )
            valid = set(owners)
        keys = self.fields + [c.field for c in leaves(self.filters)]
        if self.metric is not None:
            keys.append(self.metric)
        require(set(keys) <= valid, "Trường chưa được khai báo.")
        for order in self.order_by:
            require(order.field in valid | {"value", "subject"})
        return self


class Denied(ValueError):
    pass


class Notice(ValueError):
    """An error whose text was written for the person asking."""


def require(ok, msg="Tổ hợp trường và phép tính không hợp lệ."):
    if not ok:
        raise ValueError(msg)


def permit(ok):
    if not ok:
        raise Denied(
            "Không có quyền truy vấn phạm vi, kỳ học, môn hoặc trường dữ liệu này."
        )


def leaves(g, depth=1):
    if not g:
        return
    require(depth <= DEPTH, "Bộ lọc lồng quá sâu.")
    for item in g.conditions:
        if isinstance(item, Group):
            yield from leaves(item, depth + 1)
        else:
            yield item


def references(q):
    return set(
        q.fields
        + q.group_by
        + [o.field for o in q.order_by]
        + [c.field for c in leaves(q.filters)]
        + ([q.metric] if q.metric else [])
    ) - {"subject", "value"}


def semantic(q):
    field_owners = (
        owners
        if q.dataset in datasets
        else {k: None if k in (NAME, CLASS) else q.dataset for k in references(q)}
    )
    conditions = list(leaves(q.filters))
    require(len(conditions) <= CONDITIONS, "Quá nhiều điều kiện.")
    require(
        bool(q.class_name) if q.scope == "selected_class" else q.class_name is None,
        "Cần chỉ rõ một lớp khi dùng selected_class.",
    )
    for items in (q.fields, q.group_by, [o.field for o in q.order_by]):
        require(len(items) == len(set(items)))
    require(
        all(
            q.dataset == P or field_owners[f] in (None, q.dataset)
            for f in references(q)
        ),
        "Trường ngoài tập dữ liệu.",
    )
    require(bool(q.fields) == (q.operation == "list"))
    require(
        (q.metric is not None) == (q.operation in ops[3:])
        and (not q.metric or field_owners[q.metric])
    )
    require(
        not q.group_by
        if q.operation in ("list", "count")
        else bool(q.group_by)
        if q.operation == "grouped_count"
        else True
    )
    require(
        all(
            o.field in (q.fields if q.fields else q.group_by + ["value"])
            for o in q.order_by
        ),
        "Chỉ sắp xếp theo cột đầu ra.",
    )
    grouped = "subject" in q.group_by
    require(not grouped or q.metric == GRADE)
    require(
        bool(q.subject) == ((GRADE in q.fields or q.metric == GRADE) and not grouped),
        "Điểm từng môn cần subject. Để xem điểm trung bình chung, dùng overall_average và bỏ subject.",
    )
    for c in conditions:
        require(
            bool(c.subject)
            if c.field == GRADE
            else "subject" not in c.model_fields_set,
            "Môn học chỉ bắt buộc và hợp lệ với điểm môn.",
        )
        op, v = c.operator, c.value
        require(field_owners[c.field] or op in comparisons[:3])
        if op.startswith("is_"):
            require(v is None)
            continue
        require(v is not None and isinstance(v, list) == (op in ("in", "between")))
        for x in v if isinstance(v, list) else [v]:
            if not field_owners[c.field]:
                require(isinstance(x, str))
            elif c.field in (GRADE, OVERALL):
                require(
                    isinstance(x, (int, float)) and 0 <= x <= 10,
                    "Điểm môn từ 0 đến 10.",
                )
            else:
                require(
                    type(x) == int and x >= 0 and (c.field != BEH or x <= 100),
                    "Số đếm phải nguyên không âm, điểm văn minh từ 0 đến 100.",
                )
        if op == "between":
            require(len(v) == 2 and v[0] <= v[1])
    return dict(fields=sorted(references(q)), conditions=len(conditions))


@dataclass(frozen=True)
class Plan:
    query: Query
    school: int
    rooms: tuple
    term: int
    subjects: tuple


def authorize(q, u):
    permit(
        (
            q.dataset in u.get("published", {})
            or permissions.get(q.dataset) in u["permissions"]
        )
        and q.operation in u["operations"]
        and q.scope in u["scopes"]
    )
    period = periods[-1] if q.period == "current_semester" else q.period
    permit(period in u["periods"] and references(q) <= metadata(u, q.dataset).keys())
    for sub in [q.subject, *[c.subject for c in leaves(q.filters)]]:
        permit(not sub or sub in u["subjects"])
    rooms = [q.class_name] if q.scope == "selected_class" else u["classes"]
    permit(rooms and set(rooms) <= set(u["classes"]) and u["subjects"])
    for c in leaves(q.filters):
        if c.field == CLASS:
            permit(
                set(c.value if isinstance(c.value, list) else [c.value]) <= set(rooms)
            )
    return dict(context=u, classes=rooms, period=period)


def make_plan(q, grant):
    u = grant["context"]
    return Plan(
        q,
        u["school_id"],
        tuple(grant["classes"]),
        periods.index(grant["period"]) + 1,
        tuple(u["subjects"]),
    )
