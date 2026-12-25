"""Render only authorized query results, without another model call."""

from decimal import ROUND_HALF_UP, Decimal

from backend import policy as p
from backend.storage.db import subjects


def number(value, *, score=False):
    if isinstance(value, str):
        return value
    if score:
        rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{rounded:,.2f}".translate(str.maketrans(".,", ",."))
    if isinstance(value, int):
        return f"{value:,}".replace(",", ".")
    rounded = Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    return f"{rounded:,f}".rstrip("0").rstrip(".").translate(str.maketrans(".,", ",."))


def join(items, conjunction="và"):
    return (
        ", ".join(items[:-1]) + f" {conjunction} " + items[-1]
        if len(items) > 1
        else items[0]
    )


def when(period):
    if period == "current_semester":
        return "Học kỳ này"
    year, term = period.split("-")
    return f"Học kỳ {term} năm học {year}–{int(year) + 1}"


def wording(extra):
    """Return functions that name a field, a value and a condition."""
    labels = {**p.labels, p.OVERALL: "điểm trung bình chung", **extra}
    money = {k for k, v in extra.items() if v.lower().endswith(" (đồng)")}

    def label(field, subject=None):
        if field == p.GRADE:
            return "điểm " + subjects[subject] if subject else "điểm"
        text = labels[field].lower()
        return text.removesuffix(" (đồng)")

    def amount(field, value):
        return number(value, score=field in (p.GRADE, p.OVERALL, p.BEH)) + (
            " đồng" if field in money else ""
        )

    def condition(node, parent=None):
        if isinstance(node, p.Group):
            if len(node.conditions) == 1:
                return condition(node.conditions[0], parent)
            first = node.conditions[0]
            if (
                isinstance(first, p.Condition)
                and first.field == p.GRADE
                and all(
                    isinstance(c, p.Condition)
                    and c.field == p.GRADE
                    and c.operator == first.operator
                    and c.value == first.value
                    for c in node.conditions
                )
            ):
                names = join(
                    [subjects[c.subject] for c in node.conditions],
                    "và" if node.logic == "AND" else "hoặc",
                )
                return condition(first).replace(subjects[first.subject], names, 1)
            separator = " và " if node.logic == "AND" else " hoặc "
            text = separator.join(condition(c, node.logic) for c in node.conditions)
            return f"({text})" if parent and parent != node.logic else text
        field, op, value = node.field, node.operator, node.value
        name = label(field, node.subject)
        if op == "is_null":
            return "chưa có " + name
        if op == "is_not_null":
            return "đã có " + name
        if field == p.FB and op == "eq" and value == 0:
            return "chưa có nhận xét"
        if field in (p.CLASS, p.NAME):
            verb = "thuộc lớp" if field == p.CLASS else "tên là"
            if op == "ne":
                verb = "không thuộc lớp" if field == p.CLASS else "không mang tên"
            return f"{verb} {join(value, 'hoặc') if op == 'in' else value}"

        # Keep the requested bounds exact even when displayed scores are rounded.
        def bound(v):
            if field in money:
                return amount(field, v)
            return str(v).replace(".", ",")

        if op == "between":
            comparison = f"từ {bound(value[0])} đến {bound(value[1])}"
        elif op == "in":
            comparison = "là " + join([bound(v) for v in value], "hoặc")
        else:
            word = {
                "eq": "bằng",
                "ne": "khác",
                "lt": "dưới",
                "lte": "không quá",
                "gt": "trên",
                "gte": "ít nhất",
            }[op]
            comparison = f"{word} {bound(value)}"
        if field in (p.ABS, p.LATE) and op != "in":
            return (
                f"nghỉ học {comparison} buổi"
                if field == p.ABS
                else f"đi học muộn {comparison} lần"
            )
        return f"có {name} {comparison}"

    return label, amount, condition


def answer(plan: p.Plan, rows: list[dict], extra: dict, group: int = 0) -> str:
    q = plan.query
    label, amount, condition = wording(extra)
    scope = (
        "lớp " + plan.rooms[0]
        if len(plan.rooms) == 1
        else ("toàn trường" if q.scope == "my_school" else "các lớp bạn dạy")
    )
    if group:
        # The question was only about the students of the previous result.
        scope = f"nhóm {group} học sinh vừa nêu"
    term = when(q.period)
    context = f"{term}, {scope}"
    where = " " + condition(q.filters) if q.filters else ""

    def summary(count, limited=False):
        if not count:
            return f"{context} không có học sinh nào{where}."
        quantity = ("ít nhất " if limited else "") + number(count)
        if where:
            return f"{term}, {quantity} học sinh {scope}{where}."
        if count == group:
            return f"{term}, đây là kết quả của {count} học sinh vừa nêu."
        return f"{context} có {quantity} học sinh."

    if not rows:
        if q.operation == "list" and q.scope == "selected_class" and not q.filters:
            return f"{context} không có dữ liệu phù hợp với yêu cầu này."
        return (
            f"{context} không có học sinh nào{where or ' phù hợp với điều kiện này'}."
        )
    if q.operation == "count":
        return summary(rows[0]["value"])

    if q.operation == "list":
        first = rows[0]
        order = q.order_by[0] if q.order_by else None
        field = order.field if order else None
        ranked = (
            field not in (None, p.NAME, p.CLASS)
            and p.NAME in first
            and all(row[field] is not None for row in rows[:3])
        )
        if ranked:
            filters = list(p.leaves(q.filters))
            if (
                len(filters) == 1
                and filters[0].field == field
                and filters[0].operator == "is_not_null"
                and filters[0].subject == (q.subject if field == p.GRADE else None)
            ):
                where = ""
            extreme = "thấp nhất" if order.direction == "asc" else "cao nhất"
            group = f"trong nhóm học sinh{where} của {scope}" if where else f"ở {scope}"
            ranking = f"{label(field, q.subject)} {extreme} {group}"
        if ranked and len(rows) == 1:
            score = amount(field, first[field])
            if field in (p.GRADE, p.OVERALL, p.BEH):
                score += " điểm"
            score += {p.ABS: " buổi", p.LATE: " lần", p.FB: " nhận xét"}.get(field, "")
            if field == p.OVERALL:
                score += ", tính trên các môn đã có điểm"
            return f"{term}, {first[p.NAME]} có {ranking} với {score}."

        if len(rows) == 1 and p.NAME in first and len(first) == 2 and not where:
            field = next(k for k in first if k != p.NAME)
            name = first[p.NAME]
            value = first[field]
            if value is None:
                return f"{term}, {name} chưa có {label(field, q.subject)}."
            if field == p.GRADE:
                return f"{term}, {name} được {amount(field, value)} điểm môn {subjects[q.subject]}."
            if field == p.OVERALL:
                return f"{term}, điểm trung bình chung của {name} là {amount(field, value)}."
            if field == p.BEH:
                return f"{term}, {name} có {amount(field, value)} điểm văn minh."
            if field == p.ABS:
                return f"{term}, {name} đã nghỉ học {value} buổi."
            if field == p.LATE:
                return f"{term}, {name} đã đi học muộn {value} lần."
            if field == p.FB:
                return f"{term}, {name} có {value} nhận xét của giáo viên."

        def student(row):
            if ranked and set(row) == {p.NAME, field}:
                return f"{row[p.NAME]} ({amount(field, row[field])})"

            def detail(k, value):
                if value is None:
                    return f"{label(k, q.subject)} chưa có dữ liệu"
                if k == p.ABS:
                    return f"nghỉ {value} buổi"
                if k == p.LATE:
                    return f"đi muộn {value} lần"
                if k == p.FB:
                    return f"{value} nhận xét"
                return f"{label(k, q.subject)} {amount(k, value)}"

            details = [
                detail(k, v)
                for k, v in row.items()
                if k != p.NAME
                and not (k == p.CLASS and len(plan.rooms) == 1 and p.NAME in row)
            ]
            if p.NAME not in row:
                return join(details)
            return row[p.NAME] + (f" ({join(details)})" if details else "")

        preview = join([student(row) for row in rows[:3]])
        if ranked:
            intro = f"{term}, {min(3, len(rows))} học sinh có {ranking} là"
        elif len(rows) == 1 and p.NAME in first:
            return (
                f"{term}, {preview} {where.strip() or 'phù hợp với yêu cầu'} ở {scope}."
            )
        else:
            # A full page does not establish the total number of matches.
            intro = summary(len(rows), len(rows) == q.limit) + (
                " Ba kết quả đầu là" if len(rows) > 3 else " Kết quả gồm"
            )
        tail = (
            f" Bạn có thể xem cả {len(rows)} kết quả trong bảng bên dưới."
            if len(rows) > 3
            else ""
        )
        return f"{intro} {preview}.{tail}"

    metric = label(q.metric, q.subject) if q.metric else "số học sinh"
    average = f"{metric} trung bình"
    if q.metric == p.OVERALL:
        average = metric
    elif q.metric == p.GRADE:
        average = "điểm trung bình" + (
            f" môn {subjects[q.subject]}" if q.subject else ""
        )
    title = {
        "avg": average,
        "min": f"{metric} thấp nhất",
        "max": f"{metric} cao nhất",
        "sum": f"tổng {metric}",
        "grouped_count": metric,
    }[q.operation]
    target = f"nhóm học sinh{where} ở {scope}" if where else scope
    if not q.group_by:
        value = rows[0]["value"]
        if value is None:
            return f"{term}, mình chưa có dữ liệu để tính {title} của {target}."
        return f"{term}, {title} của {target} là {amount(q.metric, value)}."

    def group_result(row):
        name = ", ".join(
            subjects[row[k]]
            if k == "subject"
            else "lớp " + row[k]
            if k == p.CLASS
            else row[k]
            for k in q.group_by
        )
        if row["value"] is None:
            return name + " chưa có dữ liệu"
        value = amount(q.metric, row["value"])
        return f"{name} có {value} học sinh" if not q.metric else f"{name} là {value}"

    if q.group_by == [p.CLASS] and not q.metric:
        if len(rows) == 1 and len(plan.rooms) == 1:
            return summary(rows[0]["value"])
        if where:
            return (
                f"{term}, xét những học sinh{where}, "
                + join([group_result(row) for row in rows])
                + "."
            )
        return f"{term}, " + join([group_result(row) for row in rows]) + where + "."
    known = [row for row in rows if row["value"] is not None]
    if (
        q.operation == "avg"
        and len(q.group_by) == 1
        and len(known) > 3
        and len(rows) < q.limit
    ):
        # The table lists every group, so the text only points out the extremes.
        def extreme(pick):
            shown = amount(q.metric, pick(row["value"] for row in known))
            names = [
                group_result(row).removesuffix(" là " + shown)
                for row in known
                if amount(q.metric, row["value"]) == shown
            ]
            return f"{join(names)} ({shown})", shown

        (top, high), (bottom, low) = extreme(max), extreme(min)
        if high != low:
            missing = len(rows) - len(known)
            note = f" Có {missing} nhóm chưa có dữ liệu." if missing else ""
            return f"{term}, {title} của {target} cao nhất là {top}, thấp nhất là {bottom}.{note}"
    by = {"subject": "môn", p.CLASS: "lớp", p.NAME: "học sinh"}
    groups = join([by[k] for k in q.group_by])
    preview = join([group_result(row) for row in rows[:8]])
    tail = " Các nhóm còn lại có trong bảng bên dưới." if len(rows) > 8 else ""
    return f"{term}, {title} của {target} theo từng {groups} như sau. {preview[0].upper() + preview[1:]}.{tail}"
