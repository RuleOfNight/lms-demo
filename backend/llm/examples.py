import re

from backend.policy import ABS, BEH, CLASS, FB, GRADE, LATE, NAME, OVERALL, A, B, F, P


def asks_lowest_average(text):
    return re.fullmatch(
        r"(?:ai|học sinh nào|bạn nào|em nào) (?:có )?điểm (?:trung bình (?:chung )?)?thấp nhất (?:trong )?lớp(?: tôi| mình)?",
        text,
    )

questions = [
    "Lớp tôi học kỳ này có bao nhiêu học sinh điểm Toán dưới 5?",
    "Liệt kê 10 học sinh có điểm Toán thấp nhất lớp tôi.",
    "Điểm trung bình môn Tiếng Anh của lớp tôi là bao nhiêu?",
    "Có bao nhiêu học sinh có điểm văn minh dưới 70?",
    "Liệt kê học sinh vừa có điểm Toán dưới 5 vừa có điểm văn minh dưới 70.",
    "Những học sinh nào có điểm Toán hoặc Ngữ văn dưới 5?",
    "Liệt kê học sinh có điểm Toán trên 8 nhưng điểm Tiếng Anh dưới 5.",
    "Có bao nhiêu học sinh nghỉ học trên 3 buổi?",
    "Liệt kê học sinh có điểm văn minh thấp nhất.",
    "Thống kê số học sinh có điểm Toán dưới 5 theo từng lớp.",
    "Có bao nhiêu học sinh chưa có điểm môn Toán?",
    "Liệt kê học sinh có cả ba môn Toán, Văn, Anh trên 8.",
    "Điểm trung bình từng môn của lớp tôi là bao nhiêu?",
    "Những học sinh nào có từ 2 lần đi học muộn trở lên?",
    "Liệt kê học sinh có điểm văn minh dưới 70 và có ít nhất một trong hai môn Toán hoặc Văn dưới 5.",
    "Lớp tôi học kỳ này có bao nhiêu học sinh có điểm trung bình môn Toán dưới 5 và điểm văn minh dưới 70?",
    "Liệt kê những học sinh có điểm văn minh dưới 70 và có ít nhất một trong hai môn Toán hoặc Văn dưới 5.",
    "Có bao nhiêu học sinh chưa có nhận xét?",
    "Học sinh nào có điểm trung bình thấp nhất lớp tôi?",
]


def condition(field, operator, value=None, subject=None):
    c = dict(field=field, operator=operator)
    if value is not None:
        c["value"] = value
    if subject:
        c["subject"] = subject
    return c


def grade(sub="math", op="lt", v=5):
    return condition(GRADE, op, v, sub)


def group(*items, logic="AND"):
    return dict(logic=logic, conditions=list(items))


def spec(*items, dataset=P, operation="count", fields=None, sort=None, **kw):
    q = dict(
        dataset=dataset,
        operation="list" if fields else operation,
        scope="my_homeroom",
        period="current_semester",
        **kw,
    )
    if fields:
        q["fields"] = [NAME, *fields]
    if sort:
        q["order_by"] = [dict(field=sort)]
    if items:
        q["filters"] = group(*items)
    return q


low = condition(BEH, "lt", 70)
either = group(grade(), grade("literature"), logic="OR")
complex_query = spec(low, either, fields=[BEH])
lowest_average = spec(
    condition(OVERALL, "is_not_null"), fields=[OVERALL], sort=OVERALL, limit=1
)
examples = list(
    zip(
        questions,
        [
            spec(grade()),
            spec(
                grade(op="is_not_null", v=None),
                fields=[GRADE],
                subject="math",
                sort=GRADE,
                limit=10,
            ),
            spec(operation="avg", metric=GRADE, subject="english"),
            spec(low, dataset=B),
            spec(grade(), low, fields=[BEH, GRADE], subject="math"),
            spec(either, fields=[CLASS]),
            spec(grade(op="gt", v=8), grade("english"), fields=[GRADE], subject="math"),
            spec(condition(ABS, "gt", 3), dataset=A),
            spec(dataset=B, fields=[BEH], sort=BEH, limit=1),
            spec(grade(), operation="grouped_count", group_by=[CLASS]),
            spec(grade(op="is_null", v=None)),
            spec(
                *(grade(s, "gt", 8) for s in ["math", "literature", "english"]),
                fields=[CLASS],
            ),
            spec(operation="avg", metric=GRADE, group_by=["subject"]),
            spec(condition(LATE, "gte", 2), dataset=A, fields=[LATE]),
            complex_query,
            spec(grade(), low),
            complex_query,
            spec(condition(FB, "eq", 0), dataset=F),
            lowest_average,
        ],
        strict=True,
    )
)
