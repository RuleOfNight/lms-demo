"""Ranking questions with one certain query: subjects of a class, classes of a grade.

The query is written here, not by the model. It passes the usual checks.
"""

import re
from dataclasses import dataclass

from backend import conversation, insight
from backend import policy as p
from backend.llm.routing import normalize
from backend.query.answer import join, number

LOW = "kem nhat|yeu nhat|thap nhat|te nhat|do nhat|dot nhat|thap den cao|thap toi cao|thap len cao"
HIGH = "tot nhat|cao nhat|gioi nhat|manh nhat|kha nhat|cao den thap|cao toi thap|cao xuong thap"
STUDENT = r"ban|em|ai|dua|thang|hoc sinh nao|may hoc sinh|bao nhieu"
CLASS_RANK = (
    r"lop(?: a)? (?:(?:dang|hien|hoc|ky nay|ky truoc) ){0,3}(?:xep|dung) (?:hang |thu )?(?:may|bao nhieu|the nao|ra sao)"
    r"|lop(?: a)? .*so voi (?:cac )?lop (?:khac|cung khoi|trong khoi)"
    r"|xep hang (?:cac |tung )?lop"
)


@dataclass
class Ranking:
    kind: str
    query: dict
    low: bool = False
    asked: tuple = ()
    room: str | None = None

    @property
    def method(self):
        return "Xếp hạng môn học" if self.kind == "subject" else "Xếp hạng các lớp"

    def answer(self, rows, when):
        """Rows arrive sorted, starting from the end that was asked for."""
        known = [
            (r, number(r["value"], score=True)) for r in rows if r["value"] is not None
        ]
        if not known:
            return f"{when}, mình chưa có điểm để xếp hạng."

        def name(row):
            return (
                p.subjects[row["subject"]]
                if self.kind == "subject"
                else "lớp " + row[p.CLASS]
            )

        def best(score):
            return (
                f"{join([name(r) for r, shown in known if shown == score])} ({score})"
            )

        def place(score):
            return 1 + [shown for _, shown in known].index(score)

        first, last = known[0][1], known[-1][1]
        if self.kind == "class":
            if not self.room:
                return f"{when}, cao nhất khối là {best(first)}, thấp nhất là {best(last)}."
            mine = next((x for r, x in known if r[p.CLASS] == self.room), None)
            if not mine:
                return f"{when}, lớp {self.room} chưa có điểm để xếp hạng."
            text = f"{when}, lớp {self.room} đứng thứ {place(mine)} trong {len(known)} lớp của khối, điểm trung bình chung {mine}."
            return text + (f" Cao nhất là {best(first)}." if mine != first else "")
        end, other = ("thấp", "cao") if self.low else ("cao", "thấp")
        parts = []
        for subject in self.asked:
            label = p.subjects[subject]
            mine = next((x for r, x in known if r["subject"] == subject), None)
            if not mine:
                parts.append(f"{label} chưa có điểm.")
            elif mine == first:
                parts.append(f"Đúng, {label} là môn {end} nhất.")
            else:
                parts.append(
                    f"Không, {label} được {mine}, đứng thứ {place(mine)} tính từ {end} {'lên' if self.low else 'xuống'}."
                )
        parts.append(
            f"{when}, môn {end} nhất của lớp {self.room} là {best(first)}, {other} nhất là {best(last)}."
        )
        return " ".join(parts)


# A ranking answers only when every word of the question is understood. “Môn nào có
# số buổi vắng cao nhất” has the same shape but asks for something else.
KNOWN = set(
    "mon hoc nao lop toi tui minh em chung ta cua kem yeu thap te do dot tot cao gioi "
    "manh kha nhat den toi len xuong tu xep hang thu cac nhung tung trong la co phai "
    "chang dung khong ky nay truoc roi hien tai diem trung binh dang vay a nhi nhe di "
    "cho xem hay ve khoi may bao nhieu so voi khac cung ra sao the dtb ca tat".split()
)


def understood(prompt, text, subjects):
    plain = re.sub(
        insight.PERIOD + r"|\b\d{1,2}[A-Za-z]\d+\b|(?i:khối \d+)", " ", prompt
    )
    named = {w for s in subjects for w in normalize(p.subjects[s]).split()}
    named |= {a for a, s in conversation.ALIASES.items() if s in subjects}
    if set(normalize(plain).split()) - KNOWN - named:
        return False
    # “Minh” is a name, “mình” is the teacher.
    if (
        re.search(r"(?<=\S )(?:Minh|Dung|Thu|Tu|Kha)\b", prompt)
        and not prompt.isupper()
    ):
        return False
    return not re.search(
        r"\bkhong (?:phai|kem|thap|cao)\b|\bdiem (?:cao|thap) nhat (?:cua )?(?:tung|cac|moi) mon\b",
        text,
    )


def match(prompt, u, requested):
    text = re.sub(r"\blop (?:em|minh|toi|chung toi)\b", "lop", normalize(prompt))

    def has(pattern):
        return bool(re.search(rf"\b(?:{pattern})\b", text))

    if conversation.refers(prompt) or insight.names_a_student(prompt):
        return None
    if has(insight.CHANGE) or len(set(re.findall(insight.PERIOD, prompt))) > 1:
        return None
    if re.search(
        r"\d",
        re.sub(insight.PERIOD + r"|\b\d{1,2}[A-Za-z]\d+\b|(?i:khối \d+)", " ", prompt),
    ):
        # A threshold or a count asks for something else.
        return None
    if has(CLASS_RANK) and not has("ban|em|hs|hoc sinh|dua|ai"):
        # Only the overall average is ranked here.
        if has("mon") or not understood(prompt, text, []):
            return None
        return rank_classes(prompt, u, requested, has)
    low, high = has(LOW), has(HIGH)
    if low == high or has(STUDENT) or not has("mon"):
        return None
    asked = [k for k, v in p.subjects.items() if has(normalize(v))]
    asked += [
        k
        for alias, k in conversation.ALIASES.items()
        if k not in asked and has(rf"mon {alias}(?! minh)|{alias} (?:co phai|la mon)")
    ]
    if has(r"mon (?:hoc )?nao|(?:cac|nhung|tung) mon|xep hang mon"):
        if asked:
            # “Trong Toán, Lý, Hóa môn nào thấp nhất” is about those three only.
            return None
    elif not (asked and has("co phai|phai chang|la mon|dung la")):
        return None
    if not understood(prompt, text, asked):
        return None
    if not set(requested) <= set(u["classes"]):
        return None
    if len(requested or u["classes"]) != 1:
        raise ValueError("Bạn muốn xem lớp nào? " + ", ".join(u["classes"]))
    if len(u["subjects"]) < 2:
        raise p.Denied(
            f"Bạn chỉ được xem môn {p.subjects[u['subjects'][0]]}, nên mình chưa so được với môn khác."
        )
    room = (requested or u["classes"])[0]
    return Ranking(
        "subject",
        dict(
            dataset=p.P,
            operation="avg",
            metric=p.GRADE,
            group_by=["subject"],
            scope="selected_class",
            class_name=room,
            period=period(prompt, u, has),
            order_by=[dict(field="value", direction="asc" if low else "desc")],
        ),
        low=low,
        asked=tuple(asked),
        room=room,
    )


def rank_classes(prompt, u, requested, has):
    room = requested[0] if len(requested) == 1 else None
    if not room and len(u["classes"]) == 1:
        room = u["classes"][0]
    grade = re.match(r"\d+", room or u["classes"][0])[0]
    peers = {c for c in p.classes if re.match(r"\d+", c)[0] == grade}
    if not peers <= set(u["classes"]) or p.OVERALL not in p.metadata(u, p.P):
        raise p.Denied(
            f"Bạn đang xem được lớp {', '.join(u['classes'])}, nên mình chưa so được thứ hạng với cả khối {grade}. "
            "Câu này cần tài khoản xem được mọi lớp trong khối."
        )
    # Listing every class as a condition would only make the steps longer to read.
    others = {}
    if peers != set(u["classes"]):
        others["filters"] = dict(
            logic="AND",
            conditions=[dict(field=p.CLASS, operator="in", value=sorted(peers))],
        )
    return Ranking(
        "class",
        dict(
            dataset=p.P,
            operation="avg",
            metric=p.OVERALL,
            group_by=[p.CLASS],
            scope=u["scopes"][0],
            period=period(prompt, u, has),
            **others,
            order_by=[dict(field="value", direction="desc")],
        ),
        room=room,
    )


def period(prompt, u, has):
    named = re.findall(insight.PERIOD, prompt)
    if named:
        p.permit(named[0] in u["periods"])
        return named[0]
    if has("ky (?:truoc|roi)"):
        p.permit(p.periods[-2] in u["periods"])
        return p.periods[-2]
    return "current_semester"
