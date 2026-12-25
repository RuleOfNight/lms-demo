"""Compact transport for model calls. Expanded queries must pass the normal pipeline."""

import json
import os
import re
import time
from collections import OrderedDict
from functools import lru_cache
from threading import Lock

from backend import policy as p
from backend.llm.examples import asks_lowest_average, grade, lowest_average, spec
from backend.llm.routing import PERF, hybrid

cache = OrderedDict()
lock = Lock()


def cache_key(prompt, u, provider, tools):
    return (
        prompt,
        json.dumps(u, sort_keys=True),
        provider,
        os.getenv("LLM_MODEL"),
        os.getenv("LLM_BASE_URL"),
        tuple(tools),
    )


def lookup(key):
    with lock:
        if key in cache:
            expiry, call = cache[key]
            if expiry > time.monotonic():
                cache.move_to_end(key)
                return json.loads(call)
            del cache[key]


def remember(key, call):
    with lock:
        cache[key] = (time.monotonic() + 600, json.dumps(call))
        cache.move_to_end(key)
        if len(cache) > 256:
            cache.popitem(last=False)


def route(prompt, tools):
    text = re.sub(r"\b(muốn|toàn|vấn|vẫn|vàng|nghĩ|vận|lớp)\b", " ", prompt.lower())
    text = re.sub(r"\b(lý|hóa|địa|sử|sinh học|sĩ số)\b", r"\1 môn", text)
    text = re.sub(
        r"\b(điểm văn minh|số buổi nghỉ|số lần muộn|số nhận xét) trung bình",
        r"\1",
        text,
    )
    text = re.sub(
        r"\b(điểm anh|môn anh|điểm thấp|điểm cao|điểm kém)\b", r"\1 môn", text
    )
    text = re.sub(r"\b(kỷ luật|vi phạm nội quy)\b", r"\1 hạnh kiểm", text)
    text = re.sub(r"\b(góp ý|lời phê)\b", r"\1 nhận xét", text)
    return hybrid(text, tools)


@lru_cache(maxsize=32)
def registry_for(context):
    from backend.llm.providers import registry

    return registry(json.loads(context))


def fast(prompt, u):
    if "my_homeroom" not in u["scopes"]:
        return
    s = prompt.strip().lower().rstrip("?.").strip()
    if asks_lowest_average(s):
        return lowest_average
    if s in (
        "sĩ số lớp tôi",
        "lớp tôi có bao nhiêu học sinh",
        "lớp mình có bao nhiêu học sinh",
    ):
        return spec()
    if re.fullmatch(
        r"(?:cho (?:tôi|mình) xem |xem |liệt kê |in )?(?:danh sách )?(?:các )?(?:học sinh )?(?:của )?lớp (?:tôi|mình)",
        s,
    ) and re.search("danh sách|liệt kê", s):
        return spec(fields=[p.CLASS])
    if s in (
        "điểm toán trung bình lớp tôi",
        "điểm trung bình môn toán của lớp tôi là bao nhiêu",
    ):
        return spec(operation="avg", metric=p.GRADE, subject="math")
    m = re.fullmatch(
        r"lớp tôi (?:học kỳ này )?có bao nhiêu học sinh (?:có )?điểm toán (dưới|trên|từ) ([0-9]|10)(?: (trở lên))?",
        s,
    )
    if m and (m[1] == "từ") == bool(m[3]):
        return spec(
            grade(op={"dưới": "lt", "trên": "gt", "từ": "gte"}[m[1]], v=int(m[2]))
        )
    m = re.fullmatch(
        r"(?:lớp tôi )?có bao nhiêu học sinh nghỉ học trên ([0-9]{1,2}) buổi", s
    )
    if m:
        return spec(dict(field=p.ABS, operator="gt", value=int(m[1])), dataset=p.A)


UNSUPPORTED = dict(
    type="function",
    function=dict(
        name="unsupported",
        description="Chỉ khi yêu cầu không phải tra cứu số liệu học sinh: vẽ hình, sáng tác, viết thư, dịch, giải bài tập, kiến thức chung. Câu hỏi về điểm, chuyên cần, văn minh, nhận xét, học phí hay danh sách học sinh không dùng hàm này.",
        parameters=dict(type="object", properties={}, additionalProperties=False),
    ),
)


def contract(u, tools):
    functions = []
    for k, t in tools.items():
        fields = list(p.metadata(u, k.removeprefix("query_")))
        scope = t.get("coverage")
        if scope:
            # Router đã nhận diện nghiệp vụ trước khi gọi AI. Ví dụ "nghỉ học"
            # khiến required chứa absence_count nếu người hỏi có quyền xem.
            fields = [
                f
                for f in fields
                if f not in p.owners or not p.owners[f] or f in scope["required"]
            ]
        if p.GRADE in fields:
            # Dùng mã môn làm tên trường cho gọn. expand() sẽ tách lại trường và môn.
            fields.remove(p.GRADE)
            fields += scope["subjects"] if scope else u["subjects"]
        props = dict(
            op=dict(enum=u["operations"]),
            room=dict(enum=u["classes"]),
            period=dict(enum=["current_semester", *u["periods"]]),
            fields=dict(type="array", items=dict(enum=fields)),
            metric=dict(enum=fields + (["all_subjects"] if k == PERF else [])),
            where=dict(type="array", items={}),
            group=dict(
                type="array", items=dict(enum=["class_name", "student_name", "subject"])
            ),
            sort=dict(type="array", items=dict(type="string")),
            limit=dict(type="integer", minimum=1, maximum=p.ROWS),
        )
        functions.append(
            dict(
                type="function",
                function=dict(
                    name=k,
                    description=t["description"],
                    parameters=dict(
                        type="object",
                        properties=props,
                        required=["op"],
                        additionalProperties=False,
                    ),
                ),
            )
        )
    functions.append(UNSUPPORTED)
    instruction = (
        "Gọi 1 hàm. Chỉ truyền room,period khi nêu mã lớp,kỳ cụ thể. "
        "list cần fields, chỉ avg/min/max/sum dùng metric. count không fields. grouped_count cần group. "
        "where=[AND/OR,[trường,phép,giá trị],...], lồng nhóm được. Phép "
        + ", ".join(p.comparisons)
        + ". is_null/is_not_null bỏ giá trị. between và in dùng mảng. sort gồm tên cột kết quả, thêm dấu - trước tên nếu giảm dần. Chỉ truyền khóa cần thiết."
    )
    for t in tools.values():
        scope = t.get("coverage")
        if scope:
            instruction += " K=1000, tr/củ=1000000. Đóng đủ: nợ=0. Giữ mọi điều kiện, lồng AND/OR. Dùng đủ: "
            instruction += ", ".join(
                [p.labels[k] + "=" + k for k in scope["required"] if k != p.GRADE]
                + [p.subjects[k] + "=" + k for k in scope["subjects"]]
            )
            if p.FB in scope["required"]:
                instruction += (
                    " Nhận xét tính theo số lượt, kể cả khi viết số bằng chữ."
                )
            if scope["count"]:
                instruction += " Yêu cầu đếm học sinh."
    if PERF in tools:
        instruction += (
            " Điểm môn dùng mã môn làm trường. Ví dụ "
            + json.dumps(["AND", [u["subjects"][0], "lt", 5]])
            + ". Mỗi danh sách chỉ hiện điểm một môn cụ thể. Trung bình từng môn dùng avg, metric all_subjects, group [subject]. Điểm thấp nhất hỏi giá trị dùng min, cao nhất max. "
            + ", ".join(p.subjects[k] + "=" + k for k in u["subjects"])
        )
        if p.OVERALL in p.metadata(u, p.P):
            instruction += " ĐTB chung là overall_average. Ai thấp nhất dùng list, sort tăng dần, limit 1, loại điểm null."
    if any(
        p.BEH in p.metadata(u, k.removeprefix("query_")) and not t.get("coverage")
        for k, t in tools.items()
    ):
        instruction += (
            " Điểm văn minh và hạnh kiểm là behavior_score (0–100), khác môn Văn."
        )
    return functions, instruction


def conditions(group):
    """Every single condition of a nested filter."""
    for c in (group or {}).get("conditions", []):
        if "logic" in c:
            yield from conditions(c)
        else:
            yield c


def expand(name, args, u):
    p.require(
        set(args)
        <= {
            "op",
            "room",
            "period",
            "fields",
            "metric",
            "where",
            "group",
            "sort",
            "limit",
        }
        and "op" in args,
        "Sai khóa DSL rút gọn.",
    )

    def field(x):
        p.require(isinstance(x, str) and x != p.GRADE, "Cần dùng mã môn cụ thể.")
        return p.GRADE if x in p.subjects else x

    def group(items, depth=1):
        p.require(
            depth <= p.DEPTH
            and type(items) == list
            and 2 <= len(items) <= p.CONDITIONS + 1
            and items[0] in ("AND", "OR"),
            "Sai nhóm điều kiện.",
        )
        result = []
        for c in items[1:]:
            p.require(type(c) == list and len(c) >= 2, "Sai điều kiện.")
            if c[0] in ("OR", "AND"):
                result.append(group(c, depth + 1))
                continue
            p.require(len(c) in (2, 3), "Sai số phần tử điều kiện.")
            leaf = dict(field=field(c[0]), operator=c[1])
            if c[0] in p.subjects:
                leaf["subject"] = c[0]
            if len(c) == 3:
                leaf["value"] = c[2]
            result.append(leaf)
        return dict(logic=items[0], conditions=result)

    q = dict(
        dataset=name.removeprefix("query_"),
        operation=args["op"],
        scope=u["scopes"][0],
        period=args.get("period", "current_semester"),
    )
    if "room" in args:
        q.update(scope="selected_class", class_name=args["room"])
    for key in ("limit", "group"):
        if key in args:
            q["group_by" if key == "group" else key] = args[key]
    if "where" in args:
        where = args["where"]
        p.require(
            isinstance(where, list) and where, "Bộ lọc phải là mảng có điều kiện."
        )
        if (
            len(where) == 1
            and isinstance(where[0], list)
            and where[0]
            and where[0][0] in ("AND", "OR")
        ):
            where = where[0]
        elif isinstance(where[0], list):
            where = ["AND", *where]
        elif where[0] not in ("AND", "OR"):
            where = ["AND", where]
        q["filters"] = group(where)
    for k in ("fields", "sort"):
        p.require(
            type(args.get(k, [])) == list
            and all(isinstance(x, str) for x in args.get(k, [])),
            "Cần danh sách cột.",
        )
    cols = args.get("fields", [])
    if cols and args["op"] == "list" and p.NAME not in cols:
        # A list of students is useless without their names.
        cols = [p.NAME, *cols]
    marks = {x for x in cols if x in p.subjects}
    if len(marks) > 1:
        # Only one mark column fits. Marks used as conditions are shown anyway.
        filtered = {
            c["subject"] for c in conditions(q.get("filters")) if "subject" in c
        }
        if marks <= filtered and not args.get("sort"):
            cols = [x for x in cols if x not in marks]
    if cols:
        q["fields"] = [field(c) for c in cols]
    if "metric" in args:
        metric = args["metric"]
        q["metric"] = p.GRADE if metric == "all_subjects" else field(metric)
        cols = cols + [metric]
    for s in args.get("sort", []):
        p.require(isinstance(s, str), "Sai cột sắp xếp.")
        col = s.removeprefix("-")
        p.require(
            col not in p.subjects or col in cols, "Môn sắp xếp phải có trong đầu ra."
        )
        q.setdefault("order_by", []).append(
            dict(field=field(col), direction="desc" if s.startswith("-") else "asc")
        )
    subs = {x for x in cols if x in p.subjects}
    p.require(len(subs) <= 1, "Chỉ hiển thị một cột điểm môn.")
    if subs:
        q["subject"] = next(iter(subs))
    return q
