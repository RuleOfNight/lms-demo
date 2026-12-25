"""References to authorized results, kept locally and never sent to a model."""

import json
import re
import secrets
import sqlite3
import time
import unicodedata
from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass, replace
from threading import Lock

from backend import policy as p
from backend.llm.routing import normalize
from backend.paths import DATA


@dataclass(frozen=True)
class Context:
    owner: tuple[str, int]
    period: str
    students: tuple[tuple[int, str], ...] = ()
    metric: tuple[str, str | None] | None = None
    aggregate: p.Query | None = None
    # The query behind a list of students, to show it again in another order.
    listing: p.Query | None = None
    # What was asked, in the server's own words. The only part a model may see.
    topic: str | None = None
    # The students that the previous question was limited to, if any.
    members: tuple[tuple[int, str], ...] = ()
    # The list that the current student was picked from, for “bạn thứ 2” next.
    among: tuple[tuple[int, str], ...] = ()
    # The table of an analysis as shown, to put it in another order.
    sheet: dict | None = None


_turns = OrderedDict()
_lock = Lock()
STORE = DATA / "conversation.db"


def owner(user):
    return user["id"], user["school_id"]


def connect():
    db = sqlite3.connect(STORE)
    db.execute("""CREATE TABLE IF NOT EXISTS thread_context (
        owner TEXT, school INTEGER, thread TEXT, token TEXT, payload TEXT,
        PRIMARY KEY (owner, school, thread, token)
    )""")
    return db


def forget(user, thread):
    with closing(connect()) as db, db:
        db.execute(
            "DELETE FROM thread_context WHERE owner=? AND school=? AND thread=?",
            (*owner(user), thread),
        )


def remember(context, thread=None, previous=None):
    token = secrets.token_urlsafe(24)
    if thread:
        # Retain the last client-confirmed token too. A cancelled response may
        # have already reached SQLite without reaching the browser.
        payload = json.dumps(
            {
                "period": context.period,
                "students": context.students,
                "metric": context.metric,
                "topic": context.topic,
                "members": context.members,
                "among": context.among,
                "sheet": context.sheet,
                **{
                    k: q.model_dump(exclude_unset=True) if q else None
                    for k, q in (
                        ("aggregate", context.aggregate),
                        ("listing", context.listing),
                    )
                },
            }
        )
        with closing(connect()) as db, db:
            db.execute(
                "DELETE FROM thread_context WHERE owner=? AND school=? AND thread=? AND token IS NOT ?",
                (*context.owner, thread, previous),
            )
            db.execute(
                "INSERT INTO thread_context VALUES (?,?,?,?,?)",
                (*context.owner, thread, token, payload),
            )
        return token
    now = time.monotonic()
    with _lock:
        while _turns and (len(_turns) >= 512 or next(iter(_turns.values()))[0] <= now):
            _turns.popitem(last=False)
        _turns[token] = (now + 1800, context)
    return token


class Missing(ValueError):
    """The stored result is gone, for example after a restart."""


def recall(token, user, thread=None):
    if thread and token:
        with closing(connect()) as db:
            row = db.execute(
                "SELECT payload FROM thread_context WHERE owner=? AND school=? AND thread=? AND token=?",
                (*owner(user), thread, token),
            ).fetchone()
        if not row:
            raise Missing(
                "Ngữ cảnh đã thay đổi hoặc không còn. Hãy mở lại cuộc trò chuyện hoặc hỏi lại câu trước."
            )
        data = json.loads(row[0])
        for k in ("aggregate", "listing"):
            if data.get(k):
                data[k] = p.Query.model_validate(data[k], context=user)
        return Context(owner(user), **data)
    with _lock:
        entry = _turns.get(token)
    if not entry or entry[0] <= time.monotonic():
        raise Missing(
            "Mình chưa xác định được học sinh. Bạn hỏi lại câu tìm học sinh trước nhé."
        )
    context = entry[1]
    p.permit(context.owner == owner(user))
    return context


def capture(
    user, query, rows, thread=None, previous=None, *, topic=None, members=(), among=()
):
    if any(c.field == p.NAME for c in p.leaves(query.filters)):
        # Student names typed in a question are not kept.
        topic = None
    about = dict(topic=topic, members=members, among=among)
    # Strip internal columns before rows reach the API or the execution trace.
    if p.NAME in query.fields and rows:
        students = tuple((row.pop("_student"), row.pop("_room")) for row in rows)
        metrics = [field for field in query.fields if p.owners.get(field)]
        metric = (metrics[0], query.subject) if len(metrics) == 1 else None
        return remember(
            Context(
                owner(user),
                query.period,
                students,
                metric,
                # Student names typed in a question are not kept.
                listing=None
                if any(c.field == p.NAME for c in p.leaves(query.filters))
                else query,
                **about,
            ),
            thread,
            previous,
        )
    if (
        query.operation != "list"
        and query.dataset in p.datasets
        and p.NAME not in p.references(query)
    ):
        return remember(
            Context(owner(user), query.period, aggregate=query, **about),
            thread,
            previous,
        )
    if topic:
        return remember(Context(owner(user), query.period, **about), thread, previous)
    if thread and not previous:
        forget(user, thread)


def suggest(user, query):
    """The next question to offer. Each one is answered by resolve() below."""
    if query.dataset not in p.datasets:
        return None
    past = query.period != "current_semester"
    earlier = None if past or len(user["periods"]) < 2 else "Còn học kỳ trước?"
    seen = {c.subject or c.field for c in p.leaves(query.filters)}
    if query.subject:
        seen.add(query.subject)
    grades = [s for s in ("math", "literature", "english") if s in user["subjects"]]

    def following(choices):
        last = max((i for i, x in enumerate(choices) if x in seen), default=-1)
        return choices[last + 1] if last + 1 < len(choices) else None

    if query.operation != "list":
        subjects = seen & p.subjects.keys()
        if len(subjects) == 1 and (subject := following(grades)):
            return f"Còn môn {p.subjects[subject]}?"
        return earlier
    if p.NAME not in query.fields:
        return None
    seen.update(query.fields)
    available = p.metadata(user, p.P)
    target = following(grades + [x for x in (p.BEH, p.ABS) if x in available])
    who = "bạn ấy" if query.limit == 1 else "bạn thứ 1"
    if target == p.ABS:
        return f"{who[0].upper() + who[1:]} nghỉ mấy buổi?"
    if target:
        name = "văn minh" if target == p.BEH else p.subjects[target]
        return f"Điểm {name} của {who}?"
    if query.limit == 1:
        return earlier
    if grades and not past and earlier:
        return f"Điểm {p.subjects[grades[0]]} học kỳ trước của {who}?"
    return None


# “Thu” and “Thư” are names, “thứ 2” is a position. Accents decide when typed, and
# a position needs its number. Otherwise a name would show another student's marks.
REFERENCE = re.compile(
    r"\b(?:bạn|em|học sinh|hs|người) (?:ấy|đó|này|vừa rồi|vừa nêu|đầu tiên"
    r"|(?:thứ|số) *(?:\d+|nhất|nhì|hai|ba|tư|bốn|năm))\b"
)
BARE_REFERENCE = re.compile(
    r"\b(?:ban|em|hoc sinh|hs|nguoi) (?:ay|do|nay|vua roi|vua neu|dau tien"
    r"|(?:thu|so) *(?:\d+|nhat|nhi|hai|ba|tu|bon|nam))\b"
)


def refers(prompt):
    """Whether one student of the previous result is meant."""
    text = " ".join(unicodedata.normalize("NFC", prompt).lower().split())
    pattern = BARE_REFERENCE if text.isascii() else REFERENCE
    return bool(pattern.search(text))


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


SORT = re.compile(
    r"(?:(?:hay|vay|the|roi|gio|bay gio|ban|giup toi|giup minh) )*(?:sap )?xep (?:(?:hang|lai|thu tu|theo|danh sach|bang|ket qua|chung|no|giup toi|giup minh|cho toi) )*"
    r"(?:tu )?(thap|be|nho|it|kem|cao|lon|nhieu|gioi) (?:nhat )?(?:den|toi|len|xuong|ve|sang)(?: den| toi)? (?:thap|be|nho|it|kem|cao|lon|nhieu|gioi)(?: nhat)?"
    r"(?: (?:di|nhe|nha|voi|a|giup toi|giup minh|cho toi|duoc khong|xem))*"
    r"|(?:sap )?xep (?:(?:lai|theo|thu tu) )*(tang|giam) dan(?: (?:di|nhe|nha|voi|a|cho toi))*"
)


def sort_order(text):
    """True for lowest first, False for highest first, None for anything else."""
    # “giảm dần” and “từ cao đến thấp” are enough on their own.
    order = SORT.fullmatch(text) or SORT.fullmatch("xep " + text)
    if not order:
        return None
    return (order[1] or order[2]) in ("thap", "be", "nho", "it", "kem", "tang")


def figure(cell):
    try:
        return float(cell["text"].replace("\u2212", "-").replace(",", "."))
    except ValueError:
        return None


def sort_sheet(prompt, context):
    """Put the table of an analysis in another order: (answer, new context) or None."""
    if not context.sheet:
        return None
    table = context.sheet
    names = [c["name"] for c in table["columns"]]
    text = normalize(prompt)
    for said, column in (("diem trung binh", "dtb"), ("so buoi nghi", "nghi")):
        text = text.replace(said, column)
    chosen = None
    for i, name in sorted(enumerate(names), key=lambda x: -len(x[1])):
        plain = normalize(name).removesuffix(" chung")
        if i and re.search(rf"\b{plain}\b", text):
            chosen = i
            text = re.sub(rf"\b(?:cot )?{plain}(?: chung)?\b", " ", text)
            break
    low = sort_order(" ".join(text.split()))
    if low is None:
        return None
    # Marks of the subjects are compared with each other, not with absences.
    marks = [i for i, c in enumerate(table["rows"][0]) if "percent" in c]
    if chosen is None:
        numeric = [i for i, c in enumerate(table["columns"]) if c["numeric"]]
        if not numeric:
            return None
        chosen = marks[0] if marks else numeric[0]
    order = list(range(len(table["rows"])))
    first, last = [], []
    if marks:
        first = [
            i
            for i in order
            if normalize(table["rows"][i][0]["text"]).startswith("diem trung binh")
        ]
        last = [
            i
            for i in order
            if i not in first and "percent" not in table["rows"][i][marks[0]]
        ]
    values = {i: figure(table["rows"][i][chosen]) for i in order}
    moved = [i for i in order if i not in first and i not in last]
    last = [i for i in moved if values[i] is None] + last
    moved = [i for i in moved if values[i] is not None]
    p.require(len(moved) > 1, "Bảng vừa rồi không có gì để xếp theo cột này.")
    moved.sort(key=values.get, reverse=not low)
    order = first + moved + last
    rows = [table["rows"][i] for i in order]
    students = context.students
    if len(students) == len(rows):
        students = tuple(students[i] for i in order)
    top, end = (table["rows"][i] for i in (moved[0], moved[-1]))
    what = f"{len(moved)} " + (
        "môn" if marks else "học sinh" if names[0] == "Họ và tên" else "dòng"
    )
    said = [f"{row[0]['text']} ({row[chosen]['text']})" for row in (top, end)]
    answer = (
        f"Mình đã xếp {what} theo cột “{names[chosen]}” "
        f"{'từ thấp đến cao' if low else 'từ cao đến thấp'}. "
        f"Đứng đầu là {said[0]}, cuối là {said[1]}."
    )
    return answer, replace(context, sheet=dict(table, rows=rows), students=students)


def sort_again(context, low):
    direction = "asc" if low else "desc"
    if context.aggregate:
        query = context.aggregate.model_copy(deep=True)
        p.require(
            query.group_by,
            "Kết quả vừa rồi chỉ có một con số nên không có gì để xếp.",
        )
        field = "value"
    else:
        p.require(
            context.listing,
            "Mình chưa xếp lại được bảng vừa rồi. Bạn nói rõ chỉ số giúp mình, ví dụ “Xếp học sinh theo điểm Toán từ thấp đến cao”.",
        )
        query = context.listing.model_copy(deep=True)
        figures = [k for k in query.fields if k not in (p.NAME, p.CLASS)]
        ordered = [o.field for o in query.order_by if o.field in figures]
        p.require(
            ordered or len(figures) == 1,
            "Bạn muốn xếp theo chỉ số nào? Ví dụ “Xếp học sinh theo điểm Toán từ thấp đến cao”.",
        )
        field = (ordered or figures)[0]
        if query.order_by and query.order_by[0].direction != direction:
            # The other end of a top list needs the whole list again.
            query.limit = p.Query.model_fields["limit"].default
    query.order_by = [p.Order(field=field, direction=direction)]
    return None, query.model_dump(exclude_unset=True)


def resolve(prompt, user, token, request, requested, result, thread=None):
    """Use the previous result only for explicit references or short follow-ups."""
    text = normalize(prompt)
    low = sort_order(text)
    if low is not None:
        p.require(
            token,
            "Bạn muốn xếp gì? Ví dụ “Xếp hạng các môn của lớp tôi từ thấp đến cao”.",
        )
        return sort_again(recall(token, user, thread), low)
    short = re.fullmatch(
        r"(?:(?:the|vay|con|the con|vay con) )?(?:diem )?(?:mon )?(.+?)(?: thi sao| la bao nhieu| bao nhieu| sao)?",
        text,
    )
    subject = SUBJECTS.get(short[1]) if short and not re.search(r"\d", prompt) else None
    explicit = refers(prompt)
    term = re.fullmatch(
        r"(?:(?:the|vay|con|the con) )?(?:hoc )?ky (?:truoc|nay)(?: thi sao)?", text
    )
    short_metric = re.fullmatch(
        r"(?:(?:the|vay|con|the con) )?(?:diem van minh|diem trung binh(?: chung)?|so buoi nghi|so lan di muon|so nhan xet)(?: thi sao)?",
        text,
    )
    if not explicit and not (token and (subject or term or short_metric)):
        return None
    context = recall(token, user, thread)
    period = period_for(context, request, text)
    if context.aggregate:
        p.require(
            not explicit and not short_metric,
            "Kết quả trước là thống kê. Bạn cần chọn một học sinh trước.",
        )
        return repeat_aggregate(context.aggregate, subject, period)
    p.require(
        context.students,
        "Kết quả trước không có học sinh nào để hỏi tiếp.",
    )
    index = position(prompt, text)
    if index is not None and context.among:
        context = replace(context, students=context.among, among=())
    p.require(
        not re.search(r"\btuan (?:nay|truoc|sau)\b|\bhom (?:nay|qua)\b", text),
        "Dữ liệu hiện chỉ có tổng theo học kỳ, chưa có theo từng ngày hay từng tuần.",
    )
    p.require(
        len(
            set(
                re.findall(
                    r"\b(?:thứ|thu) *(\d+|nhất|nhì|hai|ba|tư|bốn|năm)\b", prompt.lower()
                )
            )
        )
        < 2,
        "Mỗi lần mình tra được một học sinh. Bạn hỏi từng bạn giúp mình nhé.",
    )
    if index is not None and re.search(r"\btu (?:duoi|cuoi) (?:len|danh sach)\b", text):
        index = len(context.students) + 1 - index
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
            replace(context, metric=(field, subject), period=period), thread, token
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
