import json
import os
import re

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
            if "từng lớp" not in question.lower():
                room = u["classes"][0]
                if "lớp tôi" in question.lower():
                    question = question.replace("lớp tôi", "lớp " + room).replace(
                        "Lớp tôi", "Lớp " + room
                    )
                else:
                    question = f"Lớp {room}, " + question[0].lower() + question[1:]
                result[i] = (
                    question,
                    dict(spec, scope="selected_class", class_name=room),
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


def quick():
    """Short wording tasks: thinking made the teacher wait 10 to 15 seconds."""
    if "claude-haiku" in os.getenv("LLM_MODEL", ""):
        return dict(thinking=dict(type="disabled"))


def complete(functions, messages, usage, timeout=45, extra=None):
    """Return the message of one chat completion."""
    base = os.getenv("LLM_BASE_URL") or (
        "http://127.0.0.1:11434/v1"
        if os.getenv("LLM_PROVIDER") == "ollama"
        else "https://api.openai.com/v1"
    )
    headers = {}
    if os.getenv("LLM_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["LLM_API_KEY"]
    response = httpx.post(
        base.rstrip("/") + "/chat/completions",
        headers=headers,
        json=dict(model=os.environ["LLM_MODEL"], tools=functions, messages=messages)
        | (extra or {}),
        # Writing takes seconds, but an unreachable server should fail early.
        timeout=httpx.Timeout(timeout, connect=6),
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
    return data["choices"][0]["message"]


def call_tool(functions, messages, usage, timeout=45, extra=None):
    """Return the single tool call of one chat completion. Raises on anything else."""
    message = complete(functions, messages, usage, timeout, extra)
    calls = message.get("tool_calls") or []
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
    return call["name"], args


def remote(prompt, u, tools, provider, usage):
    p.require(
        provider == os.getenv("LLM_PROVIDER") and os.getenv("LLM_MODEL"),
        "Chưa cấu hình mô hình trong .env.",
    )
    from backend.llm.optimized import contract

    functions, instructions = contract(u, tools)
    hint = next((t["repair"] for t in tools.values() if "repair" in t), None)
    if hint:
        instructions += (
            " Lần trước sai cấu trúc hoặc thiếu điều kiện. "
            + hint
            + " Đọc lại câu hỏi và gọi đúng một hàm. Không đổi phạm vi hay phép tính."
        )
    messages = [
        dict(role="system", content=instructions),
        dict(role="user", content=prompt),
    ]
    try:
        return *call_tool(functions, messages, usage), usage
    except httpx.HTTPError:
        raise p.Notice(
            "Mình chưa kết nối được với AI. Bạn thử lại sau ít phút, hoặc chọn một câu trong Câu mẫu."
        ) from None
    except Exception:
        raise ValueError(
            "Không nhận được một lời gọi hợp lệ. Kiểm tra cấu hình, khả năng gọi công cụ và nêu rõ lớp."
        ) from None
