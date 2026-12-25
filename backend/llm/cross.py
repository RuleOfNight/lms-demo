"""V5: compose a published dataset with authorized enrollment-level LMS metrics."""

import re

from backend import policy as p
from backend.llm.routing import normalize


# Words that look like a subject or a metric once their accents are removed.
LOOKALIKES = re.compile(
    r"\b(?:toàn|vẫn|muốn|nghĩ|vâng|vàng|nghị|nghi|nghỉ hè|tính toán|hoàn toàn|an toàn|phát sinh)\b"
    r"|\bphản hồi (?=giúp|nhanh)|\blịch sử (?=nghỉ|đi|đóng|điểm|vắng|chuyên cần)"
)


def intent(prompt, user, dataset):
    # A student may be called Văn Minh, which is not the conduct score.
    prompt = re.sub(r"\b[A-ZĐ]\w* Văn Minh\b", " ", prompt)
    text = normalize(LOOKALIKES.sub(" ", prompt.lower()))
    text = re.sub(r"\b(?:hoan toan|tinh toan|toan (?=bo|lop|truong))\b", " ", text)

    text = re.sub(r"\b(thanh|quyet|ke) toan\b", " ", text)

    def matches(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", text)

    # “học sinh học kém” is about students, not about the subject Sinh học.
    text = re.sub(r"\bhoc sinh hoc sinh hoc\b", "em hoc mon sinh hoc", text)
    text = re.sub(r"\bhoc sinh (?=hoc\b)", "em ", text)
    text = re.sub(r"\b(anh van|mon anh|diem anh)\b", "tieng anh", text)
    subjects = [k for k, v in p.subjects.items() if matches(normalize(v))]
    for alias, key in [
        ("ly", "physics"),
        ("hoa", "chemistry"),
        ("sinh", "biology"),
        ("su", "history"),
        ("dia", "geography"),
    ]:
        if key not in subjects and matches(f"(?:mon|diem) {alias}"):
            subjects.append(key)
    if matches("mon van|diem van(?! minh)") and "literature" not in subjects:
        subjects.append("literature")
    required = []
    for key, pattern in [
        (p.ABS, "nghi|vang|cup tiet|tron hoc|so buoi nghi"),
        (p.LATE, "di tre|den tre|di muon|den muon|vao tre"),
        (p.BEH, "van minh|hanh kiem|ren luyen"),
        (p.FB, "nhan xet|phan hoi|loi phe"),
        (p.OVERALL, "dtb chung|diem trung binh chung"),
    ]:
        if matches(pattern):
            required.append(key)
    if subjects:
        required.append(p.GRADE)
    elif matches("tung mon|moi mon|cac mon") and not matches(
        "trung binh chung|dtb chung"
    ):
        required.append(p.GRADE)
    elif matches("diem trung binh|dtb") and p.OVERALL not in required:
        required.append(p.OVERALL)
    available = p.metadata(user, dataset)
    p.permit(
        set(required) <= available.keys() and set(subjects) <= set(user["subjects"])
    )
    sources = [dataset, *dict.fromkeys(p.owners[k] for k in required)]
    return dict(
        dataset=dataset,
        sources=sources,
        required=required,
        subjects=subjects,
        disjunction=bool(matches("hoac|hay la")),
        count=bool(
            matches(
                # “trong số học sinh đó” and “mấy em nào” ask who, not how many.
                "may (?:ban|dua|em)(?! (?:nao|nay|do|ay|kia))"
                "|bao nhieu (ban|hs|hoc sinh|em|dua)"
                "|(?<!trong )so (?:ban|hoc sinh)"
            )
        )
        and not matches("binh quan|trung binh|tong tien|tong cong|liet ke|danh sach"),
    )


def has_or(group):
    return bool(
        group
        and (
            (group.logic == "OR" and len(group.conditions) > 1)
            or any(has_or(x) for x in group.conditions if isinstance(x, p.Group))
        )
    )


def validate(q, user, scope):
    result = p.semantic(q)
    if not scope:
        return result
    p.require(q.dataset == scope["dataset"], "Thiếu dataset đã yêu cầu.")
    conditions = list(p.leaves(q.filters))
    refs = p.references(q)
    p.require(
        bool(refs & user["published"][q.dataset]["fields"].keys()),
        "Chưa dùng chỉ số của dataset được hỏi.",
    )
    wanted = set(scope["required"])
    observed = {c.field for c in conditions}
    subjects = {c.subject for c in conditions}
    if q.operation == "list":
        observed.update(q.fields)
    if q.metric:
        observed.add(q.metric)
    subjects.add(q.subject)
    p.require(
        wanted <= observed and set(scope["subjects"]) <= subjects,
        "Thiếu trường hoặc môn học trong yêu cầu. Đã dừng trước khi chạy SQL.",
    )
    if scope["disjunction"] and len(wanted) >= 2:
        p.require(has_or(q.filters), "Thiếu nhóm điều kiện HOẶC.")
    if scope["count"]:
        p.require(
            q.operation in ("count", "grouped_count"), "Cần đếm học sinh theo câu hỏi."
        )
    result["sources"] = scope["sources"]
    return result


def preflight(prompt, user):
    """Detect explicit requests before any model call. DSL authorization remains independent."""
    text = normalize(prompt)

    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", text)

    for school in p.schools:
        name = normalize(school).removeprefix("thpt ")
        if school != user["school"] and has(
            r"(?:truong (?:thpt )?|thpt )" + re.escape(name)
        ):
            raise p.Denied("Không có quyền xem trường khác.")
    schoolwide = bool(
        has("(?:toan truong|ca truong|tat ca (?:hoc sinh )?(?:trong )?truong)(?! hop)")
    )
    if schoolwide:
        p.permit("my_school" in user["scopes"])
    periods = set(re.findall(r"\b20\d\d-[12]\b", prompt))
    p.permit(periods <= set(user["periods"]))
    p.require(len(periods) <= 1, "Chỉ truy vấn một kỳ mỗi lần.")
    scope = intent(prompt, user, p.P)
    if has("chuyen can|diem danh|di hoc muon"):
        p.permit(p.permissions[p.A] in user["permissions"])
    op = None
    if has(
        "tong diem|tong so buoi|tong so lan|tong so nhan xet|tong no|tong hoc phi|tong tien|tong cong bao nhieu tien|cong het diem|cong don|cong tien hoc|cong ho hoc phi|tong so tien"
    ):
        if not has("dung cong|khong cong|khong tinh tong"):
            op = "sum"
    elif has("liet ke|danh sach"):
        op = "list"
    elif scope["count"] and not has(
        "thap nhat|cao nhat|nhieu nhat|it nhat la bao nhieu"
    ):
        op = "count"
    # The operation is certain only when no other word points elsewhere.
    unclear = dict(
        sum="ai|(?:em|ban|hs|hoc sinh|dua) nao|(?<!khong lay )(?<!khong tinh )trung binh|bao nhieu (?:em|ban|hs|hoc sinh)|(?:cao|thap|nhieu|it) nhat",
        list="bao nhieu|may (?:em|ban|dua)|so (?:em|hs|hoc sinh)|trung binh",
        count="(?:em|ban|dua|hs|hoc sinh) nao|ai|ten|cho xem|nhung",
    )
    if op and has(unclear[op]):
        op = None
    if op:
        p.permit(op in user["operations"])
    return dict(
        operation=op,
        schoolwide=schoolwide,
        period=next(iter(periods), None),
        required=scope["required"],
        subjects=scope["subjects"],
    )


def check_request(q, request):
    op = request["operation"]
    if op:
        p.require(
            q.operation == op or (op == "count" and q.operation == "grouped_count"),
            "Phép tính không khớp yêu cầu: " + op,
        )
    if request["schoolwide"]:
        p.require(q.scope == "my_school", "Sai phạm vi trường.")
    if request["period"]:
        period = p.periods[-1] if q.period == "current_semester" else q.period
        p.require(period == request["period"], "Sai học kỳ.")
    observed = p.references(q)
    subjects = {q.subject, *(c.subject for c in p.leaves(q.filters))}
    if "subject" in q.group_by:
        # Every subject is in the result.
        subjects |= p.subjects.keys()
    missing = set(request["required"]) - observed
    missing_subjects = set(request["subjects"]) - subjects
    if missing or missing_subjects:
        raise ValueError(
            "Thiếu chỉ số hoặc môn học: "
            + ", ".join(sorted(missing | missing_subjects))
        )


def bind_grade_bounds(prompt, q):
    """For explicit positive grade comparisons, reconcile inclusive vs strict ties only."""
    text = prompt.casefold()
    if not q.filters or not re.search(r"\d", text):
        return []
    negation = r"\b(không|chưa|chẳng|đừng|loại|bỏ|hổng|ngoại trừ|trừ|khong|chua)\b"
    bounds = {
        "qua": "gt",
        "trên": "gt",
        "lớn hơn": "gt",
        "dưới": "lt",
        "nhỏ hơn": "lt",
        "ít nhất": "gte",
        "tối thiểu": "gte",
        "tối đa": "lte",
        "nhiều nhất": "lte",
    }
    corrections = []
    for key, label in p.subjects.items():
        if text.count(label.lower()) != 1:
            continue
        match = re.search(
            r"\b"
            + re.escape(label.lower())
            + r"\s+("
            + "|".join(bounds)
            + r")\s+(\d+(?:[.,]\d+)?)\b",
            text,
        )
        if not match or re.search(negation, text[: match.start()]):
            continue
        terms = [
            c for c in p.leaves(q.filters) if c.field == p.GRADE and c.subject == key
        ]
        if len(terms) != 1:
            continue
        c = terms[0]
        expected = bounds[match[1]]
        if c.value == float(match[2].replace(",", ".")) and {c.operator, expected} in (
            {"gt", "gte"},
            {"lt", "lte"},
        ):
            corrections.append(
                dict(subject=key, before=c.operator, after=expected, value=c.value)
            )
            c.operator = expected
    return corrections
