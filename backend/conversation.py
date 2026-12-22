"""Short-lived references to authorized results. Never pass these to a model."""

import re
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, replace
from threading import Lock

from backend import policy as p
from backend.llm.routing import normalize


@dataclass(frozen=True)
class Context:
    owner: tuple[str, int]
    period: str
    students: tuple[tuple[int, str], ...] = ()
    metric: tuple[str, str | None] | None = None
    aggregate: p.Query | None = None


_turns = OrderedDict()
_lock = Lock()


def owner(user):
    return user["id"], user["school_id"]


def remember(context):
    token = secrets.token_urlsafe(24)
    now = time.monotonic()
    with _lock:
        while _turns and (len(_turns) >= 512 or next(iter(_turns.values()))[0] <= now):
            _turns.popitem(last=False)
        _turns[token] = (now + 1800, context)
    return token


def recall(token, user):
    with _lock:
        entry = _turns.get(token)
    p.require(
        entry and entry[0] > time.monotonic(),
        "Mình chưa xác định được học sinh. Bạn hỏi lại câu tìm học sinh trước nhé.",
    )
    context = entry[1]
    p.permit(context.owner == owner(user))
    return context


def capture(user, query, rows):
    # Strip internal columns before rows reach the API or the execution trace.
    if p.NAME in query.fields and rows:
        students = tuple((row.pop("_student"), row.pop("_room")) for row in rows)
        metrics = [field for field in query.fields if p.owners.get(field)]
        metric = (metrics[0], query.subject) if len(metrics) == 1 else None
        return remember(Context(owner(user), query.period, students, metric))
    if (
        query.operation != "list"
        and query.dataset in p.datasets
        and p.NAME not in p.references(query)
    ):
        return remember(Context(owner(user), query.period, aggregate=query))


REFERENCE = re.compile(
    r"\b(?:ban|em|hoc sinh|hs|nguoi) (?:ay|do|nay|vua roi|vua neu|dau tien|thu|so)\b"
)
ORDINALS = {"dau tien": 1, "nhat": 1, "hai": 2, "ba": 3, "tu": 4, "bon": 4, "nam": 5}
ALIASES = {
    "van": "literature",
    "anh": "english",
    "ly": "physics",
    "hoa": "chemistry",
    "su": "history",
    "dia": "geography",
    "sinh": "biology",
}
SUBJECTS = {**ALIASES, **{normalize(v): k for k, v in p.subjects.items()}}


def position(prompt, text):
    match = re.search(r"\b(?:thứ|thu|số|so|#)\s*(\d{1,4})\b", prompt.lower())
    if match:
        return int(match[1])
    match = re.search(r"\bthu (nhat|hai|ba|tu|bon|nam)\b", text)
    return ORDINALS[match[1]] if match else 1 if "dau tien" in text else None


def period_for(context, request, text):
    if request["period"]:
        return request["period"]
    if re.search(r"\b(?:hoc )?ky truoc\b", text):
        current = (
            p.periods[-1] if context.period == "current_semester" else context.period
        )
        i = p.periods.index(current)
        p.require(i > 0, "Không có dữ liệu học kỳ trước.")
        return p.periods[i - 1]
    return "current_semester" if "ky nay" in text else context.period


def repeat_aggregate(previous, subject, period):
    # Work on a copy so two concurrent follow-ups cannot change each other's filters.
    query = previous.model_copy(deep=True)
    query.period = period
    if subject:
        grades = [c for c in p.leaves(query.filters) if c.field == p.GRADE]
        old = {c.subject for c in grades}
        if query.subject:
            old.add(query.subject)
        p.require(len(old) == 1, "Bạn muốn tính chỉ số nào cho môn này?")
        if query.subject:
            query.subject = subject
        for condition in grades:
            condition.subject = subject
    return None, query.model_dump(exclude_unset=True)


def resolve(prompt, user, token, request, requested, result):
    """Use the previous result only for explicit references or short follow-ups."""
    text = normalize(prompt)
    short = re.fullmatch(
        r"(?:(?:the|vay|con|the con|vay con) )?(?:diem )?(?:mon )?(.+?)(?: thi sao| la bao nhieu| bao nhieu| sao)?",
        text,
    )
    subject = SUBJECTS.get(short[1]) if short and not re.search(r"\d", prompt) else None
    explicit = REFERENCE.search(text)
    term = re.fullmatch(
        r"(?:(?:the|vay|con|the con) )?(?:hoc )?ky (?:truoc|nay)(?: thi sao)?", text
    )
    short_metric = re.fullmatch(
        r"(?:(?:the|vay|con|the con) )?(?:diem van minh|diem trung binh(?: chung)?|so buoi nghi|so lan di muon|so nhan xet)(?: thi sao)?",
        text,
    )
    if not explicit and not (token and (subject or term or short_metric)):
        return None
    context = recall(token, user)
    period = period_for(context, request, text)
    if context.aggregate:
        p.require(
            not explicit and not short_metric,
            "Kết quả trước là thống kê. Bạn cần chọn một học sinh trước.",
        )
        return repeat_aggregate(context.aggregate, subject, period)
    index = position(prompt, text)
    subjects = request["subjects"]
    fields = request["required"].copy()
    if not subjects:
        for alias, key in ALIASES.items():
            if re.search(r"\b(?:diem|mon) " + alias + r"\b(?! minh)", text):
                subject = key
                break
        if subject:
            subjects = [subject]
            fields.append(p.GRADE)
    if re.search(r"\bdi hoc (?:muon|tre)\b", text) and p.LATE not in fields:
        fields.append(p.LATE)
    if not fields and (index is not None or term) and context.metric:
        field, subject = context.metric
    else:
        p.require(
            len(fields) == 1
            and len(subjects) <= 1
            and (fields[0] != p.GRADE or subjects),
            "Bạn muốn xem chỉ số nào của học sinh này? Hãy hỏi một môn hoặc một chỉ số mỗi lần.",
        )
        field = fields[0]
        subject = subjects[0] if subjects else None
    p.permit(
        field in p.metadata(user, p.P) and (not subject or subject in user["subjects"])
    )
    if index is None and len(context.students) > 1:
        result["context"] = remember(
            replace(context, metric=(field, subject), period=period)
        )
        raise ValueError(
            f"Danh sách có {len(context.students)} học sinh. Bạn muốn hỏi bạn thứ mấy? Ví dụ “bạn thứ 2”."
        )
    index = 1 if index is None else index
    p.require(
        1 <= index <= len(context.students),
        "Không có học sinh ở vị trí đó. Bạn kiểm tra lại số thứ tự nhé.",
    )
    student, room = context.students[index - 1]
    p.require(
        not requested or requested == [room],
        "Lớp bạn hỏi khác lớp của học sinh vừa chọn.",
    )
    query = {
        "dataset": p.owners[field],
        "operation": "list",
        "scope": "selected_class",
        "class_name": room,
        "period": period,
        "fields": [p.NAME, field],
        "limit": 1,
    }
    if subject:
        query["subject"] = subject
    return student, query
