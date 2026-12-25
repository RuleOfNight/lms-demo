"""The working steps shown to the user, written from what the pipeline really did.

Texts never contain SQL, tool names, identifiers or student names from results.
"""

import time

from backend import policy as p
from backend.query.answer import join, number, wording


class Trace:
    """Steps in order. `send(index, step)` receives a copy after each change."""

    def __init__(self, send=None):
        self.steps = []
        self.send = send
        self.started = 0

    def begin(self, icon, text, detail=None):
        self.steps.append(dict(icon=icon, text=text, state="run"))
        self.started = time.perf_counter()
        self._update(detail=detail)

    def done(self, detail=None, *, text=None, timed=True):
        step = self.steps[-1]
        step.pop("state", None)
        if timed:
            step["ms"] = round((time.perf_counter() - self.started) * 1000, 1)
        self._update(text=text, detail=detail)

    def add(self, icon, text, detail=None):
        """Something that happened inside the step before it, so it has no time."""
        self.begin(icon, text)
        self.done(detail, timed=False)

    def stop(self, err):
        denied = isinstance(err, p.Denied)
        running = self.steps and self.steps[-1].get("state") == "run"
        if denied and not (running and self.steps[-1]["icon"] == "access"):
            if running:
                self.done()
            self.begin("access", "Kiểm tra quyền xem")
        elif not running:
            return
        self.steps[-1]["state"] = "stop"
        self._update(
            detail="Ngoài phạm vi bạn được xem"
            if denied
            else "Chưa đủ thông tin để làm tiếp"
            if isinstance(err, ValueError)
            else "Bị gián đoạn"
        )

    def _update(self, **values):
        step = self.steps[-1]
        step.update({k: v for k, v in values.items() if v})
        if self.send:
            self.send(len(self.steps) - 1, dict(step))


def upper(text):
    return text[:1].upper() + text[1:]


UNDERSTOOD = dict(
    model="Hiểu câu hỏi bằng AI",
    cache="Dùng lại cách hiểu đã lưu",
    rule="Nhận ra dạng câu hỏi quen thuộc",
    mock="Nhận ra câu hỏi mẫu",
)


class Lookup:
    """Describes one validated query and its rows."""

    def __init__(self, q, extra, student=False):
        self.q = q
        self.student = student
        self.label, self.amount, condition = wording(extra)
        order = q.order_by[0] if q.operation == "list" and q.order_by else None
        # The figure that a list is sorted by, if any.
        self.order = None if not order or order.field in (p.NAME, p.CLASS) else order
        self.where = " " + condition(q.filters) if q.filters else ""
        only = list(p.leaves(q.filters))
        if (
            self.order
            and len(only) == 1
            and only[0].operator == "is_not_null"
            and only[0].field == order.field
        ):
            # Added by the server so that missing values do not rank first.
            self.where = ""
        # Fewer rows than a full page means that the question asked for a top list.
        self.top = bool(self.order) and q.limit < min(200, p.ROWS)
        found = [(k, q.subject if k == p.GRADE else None) for k in q.fields]
        found += [(c.field, c.subject) for c in p.leaves(q.filters)]
        if q.metric:
            found.append((q.metric, q.subject))
        # Each figure once, in the order in which the question needs it.
        self.figures = [
            self.label(k, s)
            for k, s in dict.fromkeys(found)
            if k not in (p.NAME, p.CLASS)
        ]
        self.names = list(
            dict.fromkeys(p.subjects[s] for k, s in found if k == p.GRADE and s)
        )

    def metric(self):
        q = self.q
        if not q.metric:
            return "số học sinh"
        name = self.label(q.metric, q.subject)
        if q.metric == p.OVERALL and q.operation == "avg":
            return name
        return {
            "avg": f"{name} trung bình",
            "min": f"{name} thấp nhất",
            "max": f"{name} cao nhất",
            "sum": f"tổng {name}",
        }.get(q.operation, name)

    def groups(self):
        by = {"subject": "môn", p.CLASS: "lớp", p.NAME: "học sinh"}
        return join([by[k] for k in self.q.group_by])

    def ranking(self):
        end = "thấp nhất" if self.order.direction == "asc" else "cao nhất"
        return f"{self.label(self.order.field, self.q.subject)} {end}"

    def topic(self, plan, group=0):
        """The question for a later follow-up. Holds no student names."""
        rooms = (
            "toàn trường"
            if self.q.scope == "my_school"
            else "lớp " + ", ".join(plan.rooms)
        )
        term = (
            "học kỳ này"
            if self.q.period == "current_semester"
            else "học kỳ " + self.q.period
        )
        shape = "liệt kê" if self.q.operation == "list" else "tính"
        text = f"{shape}: {self.request()}; {rooms}; {term}"
        return f"trong nhóm {group} học sinh đã chọn: {text}" if group else text

    def request(self):
        """What the question was understood as."""
        q = self.q
        if q.operation != "list":
            text = self.metric()
            if self.where:
                text += (" của học sinh" if q.metric else "") + self.where
            if q.group_by:
                text += f", theo từng {self.groups()}"
        elif self.student:
            text = f"{join(self.figures)} của học sinh vừa nhắc"
        elif self.top:
            text = f"{q.limit} học sinh có {self.ranking()}"
            if self.where:
                text += ", trong nhóm" + self.where
        elif self.where:
            text = "học sinh" + self.where
        else:
            text = join(self.figures) if self.figures else "danh sách học sinh"
        return upper(text)

    def access(self, plan):
        rooms = plan.rooms
        where = (
            "toàn trường"
            if self.q.scope == "my_school"
            else "lớp " + join(list(rooms))
            if len(rooms) <= 4
            else f"{len(rooms)} lớp"
        )
        return f"Được xem {where}" + (f", môn {join(self.names)}" if self.names else "")

    def reading(self):
        if not self.figures:
            return "Đọc danh sách học sinh"
        if self.figures == ["điểm"]:
            return "Đọc điểm từng môn"
        if len(self.figures) > 3:
            return f"Đọc {len(self.figures)} chỉ số"
        return "Đọc " + join(self.figures)

    def found(self, rows):
        q = self.q
        if q.operation != "list":
            return None
        if not rows:
            return "Không có dữ liệu khớp"
        if self.student:
            return None
        if p.NAME not in rows[0]:
            return f"{number(len(rows))} dòng"
        # A full page does not establish the total number of matches.
        least = "Ít nhất " if len(rows) == q.limit and not self.top else ""
        return f"{least}{number(len(rows))} học sinh" + (
            " khớp điều kiện" if self.where else ""
        )

    def result(self, rows):
        """The sorting or calculation done with the rows, as (icon, text, detail)."""
        q = self.q
        if not rows:
            return None
        if q.operation == "list":
            order = self.order
            if not order or self.student:
                return None
            values = [r[order.field] for r in rows if r.get(order.field) is not None]
            ends = [self.amount(order.field, v) for v in values[:1] + values[-1:]]
            detail = f"Từ {ends[0]} đến {ends[1]}" if len(set(ends)) == 2 else None
            if len(rows) == 1:
                return "sort", "Tìm " + self.ranking(), upper("".join(ends[:1]))
            way = "từ thấp đến cao" if order.direction == "asc" else "từ cao xuống thấp"
            return "sort", f"Xếp {self.label(order.field, q.subject)} {way}", detail
        if q.group_by:
            return (
                "calc",
                (f"Tính {self.metric()}" if q.metric else "Đếm học sinh")
                + f" theo từng {self.groups()}",
                f"{number(len(rows))} "
                + (self.groups() if len(q.group_by) == 1 else "nhóm")
                + (
                    ""
                    if not q.order_by
                    else ", xếp từ thấp đến cao"
                    if q.order_by[0].direction == "asc"
                    else ", xếp từ cao xuống thấp"
                ),
            )
        value = rows[0]["value"]
        if q.operation == "count":
            return "calc", "Đếm học sinh", f"{number(value)} học sinh"
        shown = "Chưa có dữ liệu" if value is None else self.amount(q.metric, value)
        return "calc", f"Tính {self.metric()}", upper(shown)
