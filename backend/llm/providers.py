import json
import os
import re
from typing import Protocol

import httpx

from backend import policy as p
from backend.llm.examples import asks_lowest_average, examples


def available(u):
    return [d for d in p.datasets if p.permissions[d] in u["permissions"]] + list(
        u.get("published", {})
    )


def samples(u):
    result = []
    for question, spec in examples:
        q = p.Query.model_validate(spec)
        if (
            q.dataset not in available(u)
            or not p.references(q) <= p.metadata(u, q.dataset).keys()
        ):
            continue
        if any(
            s and s not in u["subjects"]
            for s in [q.subject, *[c.subject for c in p.leaves(q.filters)]]
        ):
            continue
        result.append((question, {**spec, "scope": u["scopes"][0]}))
    for d, item in u.get("published", {}).items():
        for key, label in item["fields"].items():
            base = dict(dataset=d, scope=u["scopes"][0], period="current_semester")
            if "sum" in u["operations"]:
                result.append(
                    (
                        f"Tổng {label.lower()} lớp tôi là bao nhiêu?",
                        dict(base, operation="sum", metric=key),
                    )
                )
            result.append(
                (
                    f"Liệt kê học sinh có {label.lower()} trên 0 lớp tôi",
                    dict(
                        base,
                        operation="list",
                        fields=[p.NAME, key],
                        filters=dict(
                            logic="AND",
                            conditions=[dict(field=key, operator="gt", value=0)],
                        ),
                    ),
                )
            )
    if len(u["classes"]) > 1:
        for i, (question, spec) in enumerate(result):
            if spec["dataset"] in u.get("published", {}):
                result[i] = (
                    question.replace("lớp tôi", "lớp " + u["classes"][0]),
                    dict(spec, scope="selected_class", class_name=u["classes"][0]),
                )
    return result


def registry(u):
    tools = {}
    questions = samples(u)
    for d in available(u):
        # Tạo schema riêng cho từng dataset, giới hạn các lựa chọn theo quyền người hỏi.
        schema = p.Query.model_json_schema()
        fields = p.metadata(u, d)
        props = schema["properties"]
        props["dataset"]["enum"] = [d]
        props["scope"]["enum"] = u["scopes"]
        props["period"]["enum"] = ["current_semester", *u["periods"]]
        props["operation"]["enum"] = u["operations"]
        props["fields"]["items"]["enum"] = list(fields)
        defs = schema["$defs"]
        cond = defs["Condition"]["properties"]
        cond["field"]["enum"] = list(fields)
        defs["Order"]["properties"]["field"]["enum"] = [*fields, "value"] + (
            ["subject"] if p.GRADE in fields else []
        )
        props["metric"]["anyOf"][0]["enum"] = [
            k for k in fields if k not in (p.NAME, p.CLASS)
        ]
        for obj in (cond, props):
            if p.GRADE in fields:
                obj["subject"]["anyOf"][0]["enum"] = u["subjects"]
            else:
                del obj["subject"]
        if p.GRADE not in fields:
            props["group_by"]["items"]["enum"].remove("subject")
        item = u.get("published", {}).get(d)
        tools["query_" + d] = dict(
            description=(
                item["title"]
                + ". "
                + ", ".join(k + "=" + v for k, v in item["fields"].items())
            )
            if item
            else p.datasets[d],
            permission=d + ".read" if item else p.permissions[d],
            examples=[s for s, q in questions if q["dataset"] == d],
            parameters=schema,
        )
    return tools


class Retriever(Protocol):
    def __call__(self, prompt: str, tools: dict) -> dict: ...


def select_all(prompt, tools):
    return dict(retrieved=list(tools), method="Tất cả công cụ được phép")


def mock(prompt, u):
    normalize = lambda s: " ".join(s.lower().split()).rstrip(".?")
    if asks_lowest_average(normalize(prompt)) or normalize(prompt) in (
        "thằng nào có điểm trung bình thấp nhất",
        "ai có điểm trung bình thấp nhất",
    ):
        prompt = "Học sinh nào có điểm trung bình thấp nhất lớp tôi?"
    for question, spec in samples(u):
        if normalize(re.sub(r"10A\d+", "tôi", question, flags=re.I)) == normalize(
            re.sub(r"10A\d+", "tôi", prompt, flags=re.I)
        ):
            room = re.search(r"10A\d+", prompt, re.I)
            if room:
                spec.update(scope="selected_class", class_name=room[0].upper())
            elif len(u["classes"]) > 1 and "từng lớp" not in prompt.lower():
                raise ValueError(
                    "Bạn muốn xem lớp nào? Chọn lớp cụ thể, ví dụ lớp 10A1."
                )
            return "query_" + spec["dataset"], spec, {}
    raise ValueError(
        "Mô phỏng chỉ hỗ trợ câu mẫu được cấp quyền. Hãy chọn một câu trong danh sách."
    )


def remote(prompt, u, tools, provider, usage, compact=False):
    p.require(
        provider == os.getenv("LLM_PROVIDER") and os.getenv("LLM_MODEL"),
        "Chưa cấu hình mô hình trong .env.",
    )
    base = os.getenv("LLM_BASE_URL") or (
        "http://127.0.0.1:11434/v1"
        if provider == "ollama"
        else "https://api.openai.com/v1"
    )
    headers = {}
    if os.getenv("LLM_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["LLM_API_KEY"]
    functions = [
        dict(
            type="function",
            function=dict(
                name=k,
                description=t["description"]
                + " Ví dụ: "
                + " / ".join(t["examples"][:2]),
                parameters=t["parameters"],
            ),
        )
        for k, t in tools.items()
    ]
    instructions = (
        "Chỉ gọi một công cụ bằng JSON. Không tạo SQL. Mặc định current_semester. list cần fields. avg/min/max/sum cần metric. Điểm môn cần subject trong từng điều kiện và ở gốc nếu chọn cột điểm. Điểm từng môn dùng group_by [subject]. Nếu thiếu lớp và có nhiều lớp, yêu cầu làm rõ bằng lời. Lớp: "
        + str(u["classes"])
        + "\nChỉ truyền những khóa cần thiết. class_name chỉ được phép khi scope=selected_class. "
        "Chỉ list mới có fields. Chỉ avg, min, max, sum mới có metric. "
        "count và grouped_count tuyệt đối bỏ fields, metric và subject ở gốc. "
        "Môn trong bộ lọc chỉ nằm trong điều kiện tương ứng. "
        "Chỉ dùng subject ở gốc nếu fields chứa subject_average hoặc metric là subject_average và không nhóm theo môn. "
        "Ví dụ đếm học sinh có điểm Toán dưới 6 trong phạm vi mặc định, dùng đúng cấu trúc này: "
        + json.dumps(
            dict(
                dataset=p.P,
                operation="count",
                scope=u["scopes"][0],
                period="current_semester",
                filters=dict(
                    logic="AND",
                    conditions=[
                        dict(field=p.GRADE, subject="math", operator="lt", value=6)
                    ],
                ),
            )
        )
    )
    if p.OVERALL in p.metadata(u, p.P):
        instructions += (
            " Nếu hỏi điểm trung bình của học sinh mà không nêu môn, dùng overall_average, không có subject. "
            "Ai có điểm trung bình thấp nhất: operation=list, fields=[student_name,overall_average], "
            "order_by=[{field:overall_average,direction:asc}], limit=1, lọc overall_average is_not_null. "
            "Cao nhất dùng desc. Không dùng min/max khi cần tên học sinh."
        )
    if any(t.get("coverage") for t in tools.values()):
        instructions += " Dùng cùng một công cụ dataset mở rộng cho cả chỉ số nghiệp vụ và điều kiện học tập, chuyên cần. Giữ mọi điều kiện. Hỏi số người dùng count."
    if compact:
        from backend.llm.optimized import contract

        functions, instructions = contract(u, tools)
        hint = next((t["repair"] for t in tools.values() if "repair" in t), None)
        if hint:
            instructions += (
                " Lần trước sai cấu trúc hoặc thiếu điều kiện. "
                + hint
                + " Đọc lại câu hỏi và gọi đúng một hàm. Không đổi phạm vi hay phép tính."
            )
    try:
        response = httpx.post(
            base.rstrip("/") + "/chat/completions",
            headers=headers,
            json=dict(
                model=os.environ["LLM_MODEL"],
                tools=functions,
                messages=[
                    dict(role="system", content=instructions),
                    dict(role="user", content=prompt),
                ],
            ),
            timeout=45,
        )
        data = response.raise_for_status().json()
        # A billed response can still fail tool or DSL validation.
        reported = data.get("usage")
        if isinstance(reported, dict):
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if type(reported.get(key)) is int and reported[key] >= 0:
                    usage[key] = reported[key]
            details = reported.get("prompt_tokens_details")
            if isinstance(details, dict) and type(details.get("cached_tokens")) is int:
                usage["cached_tokens"] = details["cached_tokens"]
        calls = data["choices"][0]["message"].get("tool_calls") or []
        if len(calls) != 1:
            raise KeyError()
        call = calls[0]["function"]
        args = json.loads(call["arguments"])
        if (
            not isinstance(args, dict)
            or len(json.dumps(args, allow_nan=False)) > 16000
            or not isinstance(call["name"], str)
        ):
            raise TypeError()
        return call["name"], args, usage
    except Exception:
        raise ValueError(
            "Không nhận được một lời gọi hợp lệ. Kiểm tra cấu hình, khả năng gọi công cụ và nêu rõ lớp."
        ) from None
