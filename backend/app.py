import asyncio
import json
import math
import os
import re
import time
import unicodedata
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from backend import agent, comments, conversation, insight, names, ranking, studio
from backend import followup as linking
from backend import policy as p
from backend.llm import cross, optimized
from backend.llm import providers as model
from backend.llm.examples import examples as catalog_examples
from backend.llm.pricing import estimate
from backend.llm.routing import normalize
from backend.paths import DIST
from backend.query import compiler, executor
from backend.query.answer import answer, when
from backend.storage.bootstrap import ensure_demo
from backend.trace import UNDERSTOOD, Lookup, Trace


def invalid_number(s):
    raise ValueError("Số không hợp lệ.")


def finite(s):
    value = float(s)
    if not math.isfinite(value):
        invalid_number(s)
    return value


@asynccontextmanager
async def lifespan(app: FastAPI):
    await run_in_threadpool(ensure_demo, executor.DB)
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(studio.router)
app.include_router(comments.router)


def identity(user):
    if user not in p.users:
        raise HTTPException(403, "Danh tính không hợp lệ.")
    try:
        return studio.context(executor.context(p.users[user]))
    except p.Denied as error:
        raise HTTPException(403, str(error))
    except (RuntimeError, SQLAlchemyError):
        raise HTTPException(503, "Chưa đọc được quyền từ database.")


@app.get("/api/health")
def health():
    return {
        "ready": executor.ready(),
        "database": executor.database(),
        "provider": os.getenv("LLM_PROVIDER", "mock"),
    }


@app.get("/api/demo/users")
def users():
    return [
        {k: v for k, v in identity(user).items() if k != "published"}
        for user in p.users
    ]


@app.get("/api/tools", dependencies=[Depends(studio.admin)])
def tools(user: str):
    return model.registry(identity(user))


@app.get("/api/catalog")
def catalog(user: str):
    u = identity(user)
    return {d: p.metadata(u, d) for d in model.available(u)}


@app.get("/api/examples")
def examples(user: str):
    u = identity(user)
    items = model.samples(u)
    if user != "admin":
        items = [(question, {"dataset": spec["dataset"]}) for question, spec in items]
    return [(q, {"insight": kind}) for q, kind in insight.questions(u)] + items


# Sample questions summarized on the chat start screen.
headlines = [
    (catalog_examples[5][1]["filters"], "em có điểm Toán hoặc Ngữ văn dưới 5"),
    (catalog_examples[13][1]["filters"], "em đi học muộn từ 2 lần trở lên"),
    (
        catalog_examples[14][1]["filters"],
        "em vừa có điểm văn minh dưới 70, vừa dưới 5 môn Toán hoặc Văn",
    ),
]


@app.get("/api/overview")
def overview(user: str):
    u = identity(user)
    available = model.samples(u)
    wanted = headlines
    if not any(spec.get("filters") == headlines[0][0] for _, spec in available):
        # Single-subject teachers cannot read the combined Toán/Văn condition.
        wanted = [(catalog_examples[0][1]["filters"], "em có điểm Toán dưới 5")]
    items = []
    for filters, label in wanted:
        found = next((x for x in available if x[1].get("filters") == filters), None)
        if not found:
            continue
        question, spec = found
        count = {
            k: spec[k]
            for k in ("dataset", "scope", "class_name", "period", "filters")
            if k in spec
        }
        # Same validation and access rules as a typed question.
        q = p.Query.model_validate({**count, "operation": "count"}, context=u)
        plan = p.make_plan(q, p.authorize(q, u))
        stmt = compiler.build(plan, studio.resolver(q.dataset, u))
        rows = executor.execute(stmt, u["id"])
        items.append(dict(count=rows[0]["value"], label=label, question=question))
    return {"room": u["classes"][0], "items": items}


@app.delete("/api/conversations/{thread}/context", status_code=204)
def forget_context(user: str, thread: str):
    conversation.forget(identity(user), thread)


CONFUSED = "Mình chưa hiểu chắc câu này. Bạn thử nói rõ muốn xem gì, ví dụ điểm môn nào, số buổi nghỉ hay điểm trung bình, và của lớp nào."


def free_answers():
    """Whether the model writes the answers. Set AI_ANSWERS=off for fixed wording."""
    return os.getenv("AI_ANSWERS", "on").lower() not in ("off", "0", "false")


def pipeline(action, u, body, start, *, send=None):
    stages = [dict(status="skip") for _ in range(12)]
    result = dict(stages=stages, provider="manual")
    paid = False
    key = None
    followup = None
    analysis = None
    ranked = None
    named = None
    # Why the model could not answer, if it was asked and failed.
    offline = None
    # Student names in the question, by the code that the model sees instead.
    hidden = {}
    # Students of the previous result, when the question is only about them.
    members = ()
    trace = Trace(send)

    def step(n, fn):
        nonlocal index
        index = n - 1
        stamp = time.perf_counter()
        try:
            out = fn()
            stages[index].update(status="ok", output=out)
            return out
        finally:
            stages[n - 1]["ms"] = round((time.perf_counter() - stamp) * 1000, 3)

    def finish(code):
        if offline and result.get("answer"):
            # Otherwise a fixed answer looks as if the AI were working.
            result["answer"] += (
                "\n\nLưu ý: AI đang không dùng được, đây là câu trả lời theo mẫu có sẵn."
            )
        result["cost"] = estimate(
            result["provider"] if paid else "manual",
            result.get("usage", {}),
        )
        result["ms"] = round((time.perf_counter() - start) * 1000, 3)
        if trace.steps:
            result["trace"] = trace.steps
        return JSONResponse(
            jsonable_encoder(result, exclude_unset=True), status_code=code
        )

    index = 0
    code = 200
    try:
        if action == "natural":
            trace.begin("ask", "Đọc câu hỏi")
        raw = step(
            1,
            lambda: json.loads(body, parse_constant=invalid_number, parse_float=finite),
        )
        p.require(isinstance(raw, dict), "Cần đối tượng JSON.")
        if action == "natural":
            thread = raw.pop("thread", None)
            p.require(
                thread is None
                or isinstance(thread, str)
                and re.fullmatch("[a-f0-9]{32}", thread),
                "Mã hội thoại không hợp lệ.",
            )
            token = raw.pop("context", None)
            p.require(
                token is None or (isinstance(token, str) and len(token) == 32),
                "Mã ngữ cảnh không hợp lệ.",
            )
            history = linking.read_history(raw.pop("history", []))
            provider = raw.get("provider", os.getenv("LLM_PROVIDER", "mock"))
            prompt = raw.get("prompt")
            mode = raw.get("mode", "optimized")
            p.require(
                set(raw) <= {"provider", "prompt", "mode"}
                and mode == "optimized"
                and provider in ("mock", "openai", "ollama")
                and isinstance(prompt, str)
                and 0 < len(prompt.strip()) <= 1500,
                "Kiểm tra câu hỏi và nhà cung cấp.",
            )
            # Offline mode must stay offline, whatever the page asks for.
            p.require(
                provider in ("mock", os.getenv("LLM_PROVIDER")),
                "Máy chủ chưa bật AI này. Chọn nguồn trả lời khác trong Cài đặt.",
            )
            result["provider"] = provider
            result["mode"] = mode
            route = result["routing"] = dict(
                authorized=[], retrieved=[], selected=None, executed=None
            )

            def allowed():
                nonlocal registry
                registry = optimized.registry_for(json.dumps(u, sort_keys=True))
                return list(registry)

            registry = {}
            route["authorized"] = step(2, allowed)
            prompt = unicodedata.normalize("NFC", prompt)
            # “10 a2” is class 10A2.
            prompt = re.sub(
                r"\b(1[0-2])\s?([A-Za-z])\s?(\d{1,2})\b",
                lambda m: m[1] + m[2].upper() + m[3],
                prompt,
            )
            requested = re.findall(r"\b\d{1,2}[A-Z]\d+\b", prompt.upper())

            constraints = {}
            result["usage"] = {}

            def masked():
                """The question as it may leave the server."""
                text, found = names.mask(prompt, u)
                hidden.clear()
                hidden.update(found)
                return text

            def settled():
                """Whether a rule reads the question without the earlier messages."""
                try:
                    kind, sure = insight.match(prompt)
                    return kind and sure or ranking.match(prompt, u, requested)
                except ValueError:
                    return True

            def connect():
                """Complete a follow-up that the fixed rules cannot answer."""
                nonlocal paid
                if optimized.fast(prompt, u) or (
                    not linking.continues(prompt, u, requested)
                    and (not history or settled())
                ):
                    return None
                try:
                    context = conversation.recall(token, u, thread)
                except ValueError:
                    # The messages are enough when the stored result is gone.
                    context = conversation.Context(
                        conversation.owner(u), "current_semester"
                    )
                if not context.topic and not history:
                    return None
                try:
                    if conversation.resolve(
                        prompt,
                        u,
                        token,
                        cross.preflight(prompt, u),
                        requested,
                        {},
                        thread,
                    ):
                        return None
                except p.Denied:
                    raise
                except ValueError:
                    pass
                if linking.one_student(prompt) and (context.students or not history):
                    # The rule asks which student of the list is meant.
                    return None
                known = names.everyone(u) if history else None
                hidden.clear()
                said = [
                    tuple(names.mask(x, u, hidden, known)[0] for x in pair)
                    for pair in history
                ]
                question = names.mask(prompt, u, hidden, known)[0]
                paid = True
                return linking.link(
                    question, u, context, provider, result["usage"], said
                )

            def select_tools():
                nonlocal followup, analysis, ranked, named, paid, prompt, members
                linked = None
                named = names.match(prompt, u, requested)
                if (token or history) and provider != "mock" and not named:
                    linked = connect()
                if linked:
                    prompt = names.unmask(linked.question, hidden)
                    members = linked.students
                    route["rewritten"] = prompt
                    requested[:] = re.findall(r"\b\d{1,2}[A-Z]\d+\b", prompt.upper())
                    trace.done(prompt, text="Nối với câu hỏi trước")
                    trace.begin("ask", "Đọc câu hỏi đầy đủ")
                    if not members:
                        # “bạn ấy” may have become a name from an earlier message.
                        named = names.match(prompt, u, requested)
                # Early feedback only. The complete DSL is independently authorized below.
                if not set(requested) <= set(u["classes"]):
                    raise p.Denied(
                        "Bạn không có quyền xem lớp này. Lớp được phép: "
                        + ", ".join(u["classes"])
                    )
                if "literature" not in u["subjects"] and re.search(
                    r"\b(?:ngữ văn|môn văn|điểm văn|văn(?=\s+(?:dưới|trên|từ|[<>=])))\b(?!\s+minh)",
                    prompt,
                    re.I,
                ):
                    raise p.Denied("Bạn không có quyền xem điểm Ngữ văn.")
                if not members:
                    ranked = named or ranking.match(prompt, u, requested)
                if ranked:
                    # A name such as Văn Minh is not a figure.
                    constraints.update(
                        cross.preflight(named.rest if named else prompt, u)
                    )
                    # This query is written by the server, so there is nothing to compare.
                    constraints.update(operation=None, required=[], subjects=[])
                    if ranked.kind == "class":
                        requested.clear()
                    tool = "query_" + ranked.query["dataset"]
                    p.permit(tool in registry)
                    route.update(retrieved=[tool], method=ranked.method)
                    return {"retrieved": [tool]}
                kind, sure = (None, False) if members else insight.match(prompt)
                if (kind or sure) and studio.route(prompt, u, registry, lambda *_: 0):
                    # Published datasets such as tuition have no class analysis.
                    kind, sure = None, False
                if kind and sure:
                    # “Tình hình của Minh” is about one student, not the class.
                    p.require(not names.mask(prompt, u)[1], insight.ONE_STUDENT)
                    # A comparison may name two terms. insight.plan checks them.
                    constraints.update(
                        cross.preflight(re.sub(insight.PERIOD, " ", prompt), u)
                    )
                else:
                    constraints.update(cross.preflight(prompt, u))
                    if not linked:
                        try:
                            followup = conversation.resolve(
                                prompt, u, token, constraints, requested, result, thread
                            )
                        except p.Denied:
                            raise
                        except ValueError:
                            if offline:
                                raise p.Notice(offline) from None
                            raise
                        if offline and followup and len(prompt.split()) > 8:
                            # A long request asks for more than one stored figure.
                            raise p.Notice(offline)
                    if followup and followup[0] is None:
                        members = conversation.recall(token, u, thread).members
                    unsure = (kind or sure) and not followup and provider != "mock"
                    kind = None
                    if unsure:
                        paid = True
                        kind = insight.classify(masked(), u, provider, result["usage"])
                        route["classified"] = kind or "lookup"
                if kind:
                    p.require(
                        not constraints["schoolwide"],
                        "Mỗi lần mình phân tích được một lớp. Bạn muốn xem lớp nào?",
                    )
                    analysis = insight.plan(
                        kind, prompt, u, requested, constraints["subjects"]
                    )
                    route["method"] = insight.KINDS[kind]
                    return {"retrieved": [], "analysis": kind}
                if followup:
                    student, query = followup
                    if query.get("class_name"):
                        requested[:] = [query["class_name"]]
                    tool = "query_" + query["dataset"]
                    p.permit(tool in registry)
                    route.update(
                        retrieved=[tool],
                        method="Hỏi tiếp về học sinh"
                        if student
                        else "Hỏi tiếp về thống kê",
                        contextual=True,
                    )
                    return {"retrieved": [tool]}
                if (
                    len(u["classes"]) > 1
                    and not requested
                    and not constraints["schoolwide"]
                    and not re.search(
                        r"\b(?:tung lop|cac lop|tat ca lop)\b", normalize(prompt)
                    )
                ):
                    raise ValueError("Bạn muốn xem lớp nào? " + ", ".join(u["classes"]))
                decision = studio.route(prompt, u, registry, optimized.route)
                p.permit(
                    decision["retrieved"]
                    and set(decision["retrieved"]) <= registry.keys()
                )
                route.update(decision)
                return decision

            def reorder():
                try:
                    return conversation.sort_sheet(
                        prompt, conversation.recall(token, u, thread)
                    )
                except p.Denied:
                    raise
                except conversation.Missing:
                    return None
                except ValueError:
                    if provider != "mock" and free_answers():
                        return None
                    raise

            if token and (sorted_sheet := reorder()):
                text, context = sorted_sheet
                trace.done(text="Sắp xếp lại bảng vừa xem")
                route["source"] = "rule"
                result.update(
                    answer=text,
                    table=context.sheet,
                    operation="Sắp xếp lại bảng",
                    context=conversation.remember(context, thread, token),
                )
                return finish(200)
            if provider != "mock" and free_answers():
                sheet = None
                if token:
                    try:
                        sheet = conversation.recall(token, u, thread).sheet
                    except conversation.Missing:
                        token = None
                paid = True
                try:
                    found = step(
                        4,
                        lambda: agent.answer(
                            prompt, u, registry, history, sheet, result["usage"], trace
                        ),
                    )
                except agent.Unavailable as err:
                    # The fixed rules still answer the usual questions.
                    offline = str(err)
                    trace.done("Chưa dùng được, chuyển sang cách trả lời có sẵn")
                    trace.begin("ask", "Đọc câu hỏi theo quy tắc có sẵn")
                    provider = "mock"
                else:
                    stages[3]["output"] = found.calls
                    if found.sql:
                        stages[8] = dict(status="ok", output=";\n\n".join(found.sql))
                    route.update(source="model", method="AI tự tra cứu và trả lời")
                    result.update(answer=found.text, operation="AI trả lời")
                    if found.table:
                        result["table"] = found.table
                        result["context"] = conversation.remember(
                            conversation.Context(
                                conversation.owner(u),
                                found.period,
                                found.students,
                                sheet=found.table,
                            ),
                            thread,
                            token,
                        )
                    elif token:
                        result["context"] = token
                    return finish(200)
            selected = step(3, select_tools)["retrieved"]
            if analysis:
                step(4, lambda: vars(analysis))
                trace.done(
                    insight.goal(analysis),
                    text=UNDERSTOOD["model" if "classified" in route else "rule"],
                )
                paid = paid or provider != "mock"
                found = insight.run(
                    step,
                    analysis,
                    prompt if provider == "mock" else masked(),
                    u,
                    provider,
                    result["usage"],
                    trace,
                )
                students = found.pop("students")
                route["source"] = "model" if provider != "mock" else "rule"
                if found["written_by"] == "model" or found["rejected"]:
                    route["attempts"] = len(found["rejected"]) + (
                        found["written_by"] == "model"
                    )
                if students or found["table"] or provider != "mock":
                    result["context"] = conversation.remember(
                        conversation.Context(
                            conversation.owner(u),
                            "current_semester"
                            if analysis.period == p.periods[-1]
                            else analysis.period,
                            tuple(students or ()),
                            topic=insight.topic(analysis),
                            sheet=found["table"],
                        ),
                        thread,
                        token,
                    )
                elif thread and not token:
                    conversation.forget(u, thread)
                result.update(
                    answer=found["answer"],
                    table=found["table"],
                    operation=insight.KINDS[analysis.kind],
                    suggestion=insight.suggest(analysis, u, students),
                )
                return finish(200)

            def generate():
                nonlocal key, paid
                if followup:
                    route.update(source="rule", selected=selected[0])
                    return {"tool": selected[0], "arguments": followup[1]}
                if ranked:
                    route["source"] = "rule"
                    return {"tool": selected[0], "arguments": ranked.query}
                if offline:
                    local = optimized.fast(prompt, u)
                    if not local:
                        raise p.Notice(offline)
                    route["source"] = "rule"
                    return dict(tool="query_" + local["dataset"], arguments=local)
                if provider != "mock":
                    question = masked()
                    key = optimized.cache_key(question, u, provider, selected)
                    cached = optimized.lookup(key)
                    if cached:
                        route["source"] = "cache"
                        return cached
                    local = optimized.fast(prompt, u)
                    if local:
                        route["source"] = "rule"
                        return dict(tool="query_" + local["dataset"], arguments=local)
                route["source"] = "mock" if provider == "mock" else "model"
                paid = provider != "mock"
                if provider == "mock":
                    name, args, _ = model.mock(prompt, u)
                    return dict(tool=name, arguments=args)
                tools = {
                    k: dict(
                        registry[k],
                        coverage=route.get("coverage")
                        if k in route.get("matched", [])
                        else None,
                    )
                    for k in selected
                }
                for attempt in range(2):
                    usage = {}
                    route["attempts"] = attempt + 1
                    try:
                        name, args, usage = model.remote(
                            question, u, tools, provider, usage
                        )
                        if name == "unsupported":
                            return dict(tool=name, arguments={})
                        if not attempt and usage and name in selected:
                            # Only retry a billed model response. Revalidate the result in the normal pipeline.
                            draft = optimized.expand(name, args, u)
                            candidate = p.Query.model_validate(draft, context=u)
                            cross.validate(candidate, u, route.get("coverage"))
                            p.authorize(candidate, u)
                            cross.check_request(candidate, constraints)
                        return dict(tool=name, arguments=args)
                    except p.Denied:
                        raise
                    except ValueError:
                        if attempt or not usage:
                            raise
                        # Only server-derived identifiers go into the repair prompt.
                        scope = route.get("coverage") or constraints
                        fields = [*scope["required"], *scope["subjects"]]
                        hint = "Chỉ số cần dùng: " + ", ".join(
                            x for x in fields if x != p.GRADE
                        )
                        if constraints["operation"]:
                            hint += ". Phép tính: " + constraints["operation"]
                        for tool in tools.values():
                            tool["repair"] = hint
                        route["retry_reason"] = "JSON hoặc điều kiện chưa hợp lệ."
                    finally:
                        for k, v in usage.items():
                            result["usage"][k] = result["usage"].get(k, 0) + v

            call = step(4, generate)
            if route["source"] in ("model", "mock"):
                route["selected"] = call["tool"]
            if call["tool"] == "unsupported":
                trace.done(
                    "Không phải câu hỏi về số liệu lớp học", text=UNDERSTOOD["model"]
                )
                result.update(
                    answer="Mình chỉ tra cứu và phân tích số liệu của lớp nên chưa làm được yêu cầu này. "
                    "Bạn có thể hỏi về điểm, chuyên cần, điểm văn minh hoặc nhận xét.",
                    operation="Ngoài phạm vi hỗ trợ",
                    suggestion=insight.questions(u)[0][0],
                )
                if token:
                    # The previous result can still be asked about.
                    result["context"] = token
                return finish(200)
            p.permit(call["tool"] in selected)
            raw = names.unmask(call["arguments"], hidden)
            if route["source"] in ("model", "cache"):
                raw = optimized.expand(call["tool"], raw, u)
            p.permit(
                call["tool"] in selected
                and call["tool"] == "query_" + str(raw.get("dataset"))
            )
            if requested:
                p.permit(set(requested) <= set(u["classes"]))
                p.require(
                    raw.get("scope") == "selected_class"
                    and requested == [raw.get("class_name")],
                    "Hãy xác nhận đúng một lớp cụ thể.",
                )
            elif len(u["classes"]) > 1:
                if raw.get("scope") == "selected_class":
                    raise p.Notice("Bạn muốn xem lớp nào? " + ", ".join(u["classes"]))

        def validate_input():
            query = p.Query.model_validate(raw, context=u)
            if action == "natural" and route["source"] in ("model", "cache"):
                corrections = cross.bind_grade_bounds(prompt, query)
                if corrections:
                    route["bounds"] = corrections
            return query

        q = step(5, validate_input)

        def semantic():
            report = cross.validate(
                q, u, route.get("coverage") if action == "natural" else None
            )
            if action == "natural":
                cross.check_request(q, constraints)
            return report

        step(6, semantic)
        extra = u.get("published", {}).get(q.dataset, {}).get("fields", {})
        if action == "natural":
            told = Lookup(q, extra, bool(followup and followup[0]))
            trace.done(
                named.goal if named else told.request(),
                text="Nối với câu hỏi trước"
                if followup
                else UNDERSTOOD[route["source"]],
            )
            trace.begin("access", "Kiểm tra quyền xem")

        grant = step(7, lambda: p.authorize(q, u))
        plan = step(8, lambda: p.make_plan(q, grant))
        if action == "natural":
            trace.done(told.access(plan))
            trace.begin("read", told.reading())
        if action != "validate":
            remember = action == "natural" and p.NAME in q.fields
            only = [s for s, _ in members] or None
            if followup and followup[0] is not None:
                only = [followup[0]]

            def compile_query():
                nonlocal stmt, compiled
                stmt = compiler.build(
                    plan,
                    studio.resolver(q.dataset, u),
                    remember=remember,
                    students=only,
                )
                compiled = compiler.render(stmt)
                return str(compiled)

            stmt = compiled = None
            step(9, compile_query)
            step(
                10,
                lambda: (
                    {
                        k: v
                        for k, v in compiled.params.items()
                        if not k.startswith("context_student")
                    }
                    | {"context_student": "[ngữ cảnh]"}
                    if only
                    else compiled.params
                ),
            )
            if action != "compile":
                rows = step(11, lambda: executor.execute(stmt, u["id"]))
                if action == "natural":
                    trace.done(told.found(rows))
                    if outcome := told.result(rows):
                        trace.add(*outcome)
                if remember and rows:
                    result["details"] = compiler.take_details(q, rows)
                    if named:
                        named.codes = result["details"].get("codes")
                if action == "natural":
                    among = ()
                    if followup and followup[0] is not None:
                        # Keep the list, so “bạn thứ 2” still works after “bạn thứ 1”.
                        before = conversation.recall(token, u, thread)
                        among = before.among or before.students
                    context = conversation.capture(
                        u,
                        q,
                        rows,
                        thread,
                        token,
                        topic=told.topic(plan, len(members))
                        if provider != "mock"
                        else None,
                        members=members,
                        among=among,
                    )
                    if context:
                        result["context"] = context
                        if rows:
                            result["suggestion"] = conversation.suggest(u, q)
                    route["executed"] = "query_" + q.dataset
                    if key and route["source"] == "model":
                        optimized.remember(key, call)
                result["rows"] = rows
                result["answer"] = step(
                    12,
                    lambda: {
                        "operation": q.operation,
                        "rows": rows,
                        "answer": ranked.answer(rows, when(q.period))
                        if ranked
                        else answer(plan, rows, extra, len(members)),
                    },
                )["answer"]
    except Exception as err:
        code = 403 if isinstance(err, p.Denied) else 422
        if isinstance(err, ValidationError):
            msg = "JSON không hợp lệ tại " + ", ".join(
                ".".join(map(str, x["loc"])) for x in err.errors()[:3]
            )
        elif isinstance(err, (json.JSONDecodeError, UnicodeError, RecursionError)):
            msg = "Không đọc được JSON."
        elif isinstance(err, ValueError):
            msg = str(err)
        else:
            msg = "Có lỗi khi xử lý câu hỏi. Bạn thử lại sau ít phút nhé."
            code = 500
        stages[index].update(status="error", error=msg)
        trace.stop(err)
        if (
            isinstance(err, ValueError)
            and not isinstance(err, (p.Denied, p.Notice))
            and result.get("routing", {}).get("source") in ("model", "cache")
        ):
            # The query proposed by the model was not usable. Its technical fault
            # stays in the trace for Admin.
            msg = CONFUSED
        result["error"] = msg
        if "context" in result:
            # The question was clear except for which student in the list.
            result["suggestion"] = "Bạn thứ 1"
    return finish(code)


def client_result(response, user):
    if user["id"] == "admin":
        return response
    data = json.loads(response.body)
    public = {
        k: data[k]
        for k in (
            "rows",
            "details",
            "context",
            "suggestion",
            "answer",
            "operation",
            "table",
            "trace",
            "error",
            "ms",
        )
        if k in data
    }
    if "rows" in data:
        query = data["stages"][4]["output"]
        public["display"] = {
            k: query[k]
            for k in (
                "operation",
                "dataset",
                "period",
                "scope",
                "class_name",
                "subject",
                "metric",
                "group_by",
                "order_by",
            )
            if k in query
        }
        public["display"]["filters"] = bool(query.get("filters"))
        public["contextual"] = data["routing"].get("contextual", False)
    return JSONResponse(public, status_code=response.status_code)


async def stream_chat(user, body, start):
    # Work in progress is only described by trace.py, in words meant for the user.
    # The final event uses the same sanitized result and status as the
    # non-streaming endpoint.
    loop = asyncio.get_running_loop()
    events = asyncio.Queue()

    def send(at, step):
        loop.call_soon_threadsafe(events.put_nowait, {"at": at, "step": step})

    async def run():
        try:
            response = await run_in_threadpool(
                pipeline, "natural", user, body, start, send=send
            )
            response = client_result(response, user)
            events.put_nowait(
                {"status": response.status_code, "result": json.loads(response.body)}
            )
        finally:
            events.put_nowait(None)

    task = asyncio.create_task(run())
    try:
        while (event := await events.get()) is not None:
            yield json.dumps(event, ensure_ascii=False) + "\n"
        await task
    finally:
        if not task.done():
            task.cancel()


@app.post("/api/query/{action}")
async def query(action: str, user: str, request: Request, stream: bool = False):
    start = time.perf_counter()
    u = await run_in_threadpool(identity, user)
    if action not in ("natural", "validate", "compile", "execute"):
        raise HTTPException(404)
    if action != "natural":
        studio.admin(user)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 32768:
            raise HTTPException(413, "Yêu cầu quá dài.")
        body.extend(chunk)
    if stream and action == "natural":
        return StreamingResponse(
            stream_chat(u, body, start),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
    response = await run_in_threadpool(pipeline, action, u, body, start)
    return client_result(response, u)


class Pages(StaticFiles):
    """Built files. Pages must be checked each time, or browsers keep an old version."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Files in assets/ carry a hash in their name, so they never change.
        fixed = path.replace("\\", "/").startswith("assets/")
        if response.status_code in (200, 304):
            response.headers["Cache-Control"] = (
                "public, max-age=31536000, immutable" if fixed else "no-cache"
            )
        return response


if DIST.is_dir():
    app.mount("/", Pages(directory=DIST, html=True))
